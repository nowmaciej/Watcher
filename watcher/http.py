from __future__ import annotations

import asyncio
import json
import random
import shutil
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

USER_AGENT = (
    "WatcherCatalogBot/0.1 (watch catalog research; contact: research@example.local)"
)

RETRY_STATUS = {500, 502, 503, 504}


class RequestGovernor:
    """Coordinates request pacing and cooldowns across all concurrent workers.

    ``min_interval`` is the minimum spacing between request starts; ``jitter``
    adds a random extra pause. ``penalize`` pushes a shared cooldown so a 429 on
    one request also pauses every other worker.
    """

    def __init__(self, min_interval: float = 0.0, jitter: float = 0.0) -> None:
        self.min_interval = max(0.0, min_interval)
        self.jitter = max(0.0, jitter)
        self._lock = asyncio.Lock()
        self._next_allowed = 0.0
        self._blocked_until = 0.0

    async def wait(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                ready_at = max(self._next_allowed, self._blocked_until)
                if now >= ready_at:
                    extra = random.uniform(0, self.jitter) if self.jitter else 0.0
                    self._next_allowed = now + self.min_interval + extra
                    jitter_delay = extra
                    break
                sleep_for = ready_at - now
            await asyncio.sleep(sleep_for)

        if jitter_delay:
            await asyncio.sleep(jitter_delay)

    async def penalize(self, seconds: float) -> None:
        async with self._lock:
            until = time.monotonic() + max(0.0, seconds)
            self._blocked_until = max(self._blocked_until, until)


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


def _backoff(attempt: int, base: float, cap: float) -> float:
    delay = min(cap, base * (2 ** attempt))
    return delay * random.uniform(0.7, 1.3)


def make_client(timeout: float = 30.0) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
        },
        timeout=httpx.Timeout(timeout),
        follow_redirects=True,
    )


async def fetch_json(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    governor: RequestGovernor | None = None,
    max_retries: int = 6,
    base_backoff: float = 5.0,
    max_backoff: float = 60.0,
) -> Any:
    last_error: Exception | None = None

    for attempt in range(max_retries + 1):
        if governor is not None:
            await governor.wait()

        try:
            response = await client.get(url, params=params, headers=headers)
        except httpx.TransportError as error:
            last_error = error
            if attempt >= max_retries:
                raise
            await asyncio.sleep(_backoff(attempt, base_backoff, max_backoff))
            continue

        if response.status_code == 429:
            wait = _parse_retry_after(response.headers.get("Retry-After"))
            if wait is None:
                wait = _backoff(attempt, base_backoff, max_backoff)
            if governor is not None:
                await governor.penalize(wait)
            last_error = httpx.HTTPStatusError(
                f"rate limited (429), retry after {wait:.1f}s",
                request=response.request,
                response=response,
            )
            if attempt >= max_retries:
                raise last_error
            await asyncio.sleep(wait)
            continue

        if response.status_code in RETRY_STATUS:
            wait = _backoff(attempt, base_backoff, max_backoff)
            last_error = httpx.HTTPStatusError(
                f"retryable status {response.status_code}",
                request=response.request,
                response=response,
            )
            if attempt >= max_retries:
                raise last_error
            await asyncio.sleep(wait)
            continue

        response.raise_for_status()

        try:
            return response.json()
        except ValueError as error:
            raise RuntimeError(
                f"non-JSON response from {response.url} (status {response.status_code})"
            ) from error

    raise last_error  # pragma: no cover


async def _run_curl(args: list[str], timeout: float) -> tuple[int, bytes, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.communicate()
        raise TimeoutError("curl request timed out") from None
    return proc.returncode or 0, out, err


def _split_status(text: str) -> tuple[str, int | None]:
    marker = "\n__HTTP_CODE__:"
    if marker not in text:
        return text, None
    body, _, status_part = text.rpartition(marker)
    status_line = status_part.strip().splitlines()[0] if status_part.strip() else ""
    try:
        status = int(status_line)
    except ValueError:
        status = None
    return body, status


async def fetch_json_curl(
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    governor: RequestGovernor | None = None,
    max_retries: int = 6,
    base_backoff: float = 5.0,
    max_backoff: float = 60.0,
    timeout: float = 40.0,
) -> Any:
    """Fetch JSON via the system ``curl`` binary.

    Used for sites behind WAFs that block Python's TLS fingerprint but allow a
    stock curl client. Selected per store with ``fetcher: curl``.
    """

    curl_path = shutil.which("curl") or shutil.which("curl.exe")
    if not curl_path:
        raise RuntimeError("curl executable not found on PATH")

    full_url = f"{url}?{urlencode(params)}" if params else url
    request_headers = dict(headers or {})
    if not any(key.lower() == "user-agent" for key in request_headers):
        request_headers["User-Agent"] = USER_AGENT

    args = [
        curl_path,
        "-sS",
        "-L",
        "--compressed",
        "--max-time",
        str(int(timeout)),
        "-w",
        "\n__HTTP_CODE__:%{http_code}",
    ]
    for key, value in request_headers.items():
        args.extend(["-H", f"{key}: {value}"])
    args.append(full_url)

    last_error: Exception | None = None

    for attempt in range(max_retries + 1):
        if governor is not None:
            await governor.wait()

        try:
            returncode, out, err = await _run_curl(args, timeout + 15)
        except Exception as error:  # noqa: BLE001
            last_error = error
            if attempt >= max_retries:
                raise
            await asyncio.sleep(_backoff(attempt, base_backoff, max_backoff))
            continue

        body, status = _split_status(out.decode("utf-8", "replace"))

        if returncode != 0:
            last_error = RuntimeError(
                f"curl exited {returncode}: "
                f"{err.decode('utf-8', 'replace').strip()[:200]}"
            )
            if attempt >= max_retries:
                raise last_error
            await asyncio.sleep(_backoff(attempt, base_backoff, max_backoff))
            continue

        if status == 429:
            wait = _backoff(attempt, base_backoff, max_backoff)
            if governor is not None:
                await governor.penalize(wait)
            last_error = RuntimeError(f"rate limited (429) for {full_url}")
            if attempt >= max_retries:
                raise last_error
            await asyncio.sleep(wait)
            continue

        if status is None or status in RETRY_STATUS:
            last_error = RuntimeError(f"retryable HTTP {status} for {full_url}")
            if attempt >= max_retries:
                raise last_error
            await asyncio.sleep(_backoff(attempt, base_backoff, max_backoff))
            continue

        if status >= 400:
            raise RuntimeError(
                f"HTTP {status} for {full_url}: {body.strip()[:200]!r}"
            )

        try:
            return json.loads(body)
        except ValueError as error:
            raise RuntimeError(
                f"non-JSON response from {full_url} (status {status})"
            ) from error

    raise last_error  # pragma: no cover


def save_raw(out_dir: Path, store: str, page: int, payload: Any) -> None:
    store_dir = out_dir / store
    store_dir.mkdir(parents=True, exist_ok=True)
    path = store_dir / f"page_{page:04d}.json"
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
