"""Currency detection and EUR exchange-rate helpers for the catalog."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

BASE_CURRENCY = "EUR"
FRANKFURTER_URL = f"https://api.frankfurter.app/latest?from={BASE_CURRENCY}"

CURRENCIES_FILE = "currencies.json"
FX_FILE = "fx_rates.json"

# Last-resort rates (1 EUR = N units) if the API and cache are both unavailable.
FALLBACK_RATES: dict[str, float] = {
    "USD": 1.08,
    "GBP": 0.84,
    "ZAR": 19.0,
    "AUD": 1.65,
    "CAD": 1.54,
    "CHF": 0.93,
    "JPY": 174.0,
    "DKK": 7.47,
    "SEK": 11.21,
    "NOK": 10.74,
    "PLN": 4.43,
    "HKD": 8.51,
    "SGD": 1.41,
    "NZD": 2.01,
    "CNY": 7.24,
}

_USER_AGENT = "WatcherCatalogBot/0.1 (watch catalog research)"


def _http_get_text(url: str, timeout: float = 20.0) -> str:
    """Fetch a URL using system curl first, then httpx as a fallback."""

    curl = shutil.which("curl")
    if curl:
        try:
            proc = subprocess.run(
                [
                    curl,
                    "-sS",
                    "-L",
                    "--compressed",
                    "--max-time",
                    str(int(timeout)),
                    url,
                ],
                capture_output=True,
                text=True,
                timeout=timeout + 10,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
        except (OSError, subprocess.SubprocessError):
            pass

    import httpx

    response = httpx.get(
        url,
        timeout=timeout,
        follow_redirects=True,
        headers={"User-Agent": _USER_AGENT, "Accept": "application/json, text/plain, */*"},
    )
    response.raise_for_status()
    return response.text


def _get_json(url: str, timeout: float = 20.0) -> Any:
    return json.loads(_http_get_text(url, timeout=timeout))


def _base_url(url: str | None) -> str | None:
    if not url:
        return None
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Store currencies.
# ---------------------------------------------------------------------------


def load_currencies(out_dir: Path) -> dict[str, str]:
    data = _read_json(out_dir / CURRENCIES_FILE)
    if not isinstance(data, dict):
        return {}
    return {
        str(store): str(currency).upper()
        for store, currency in data.items()
        if currency
    }


def save_currencies(out_dir: Path, mapping: dict[str, str]) -> None:
    _write_json(out_dir / CURRENCIES_FILE, dict(sorted(mapping.items())))


def detect_store_currency(base_url: str, timeout: float = 20.0) -> str | None:
    """Ask a Shopify storefront for its settlement currency via ``/cart.js``."""

    try:
        data = _get_json(f"{base_url.rstrip('/')}/cart.js", timeout=timeout)
    except Exception:  # noqa: BLE001 - best-effort detection
        return None
    currency = data.get("currency") if isinstance(data, dict) else None
    return str(currency).upper() if currency else None


def resolve_currencies(
    records: list[dict[str, Any]],
    out_dir: Path,
    allow_network: bool = True,
) -> dict[str, str]:
    """Resolve a currency code per store from products, cache, then the web."""

    cached = load_currencies(out_dir)
    resolved: dict[str, str] = dict(cached)

    seen: defaultdict[str, Counter[str]] = defaultdict(Counter)
    bases: dict[str, str] = {}
    for record in records:
        store = str(record.get("store") or "")
        if not store:
            continue
        currency = record.get("currency")
        if currency:
            seen[store][str(currency).upper()] += 1
        if store not in bases:
            base = _base_url(record.get("source_url") or record.get("url"))
            if base:
                bases[store] = base

    # Product-level currency (e.g. WooCommerce) is the strongest signal.
    for store, counter in seen.items():
        resolved[store] = counter.most_common(1)[0][0]

    changed = False
    for store, base in bases.items():
        if resolved.get(store):
            continue
        if not allow_network:
            continue
        currency = detect_store_currency(base)
        if currency:
            resolved[store] = currency
            changed = True

    if changed or resolved != cached:
        save_currencies(out_dir, resolved)
    return resolved


# ---------------------------------------------------------------------------
# FX rates.
# ---------------------------------------------------------------------------


def load_fx_rates(out_dir: Path) -> dict[str, Any] | None:
    data = _read_json(out_dir / FX_FILE)
    if not isinstance(data, dict) or not isinstance(data.get("rates"), dict):
        return None
    return data


def fetch_fx_rates(
    out_dir: Path,
    allow_network: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    """Return EUR-based rates, cached in ``data/fx_rates.json``."""

    cached = load_fx_rates(out_dir)
    if cached and not force:
        return cached

    if allow_network:
        try:
            payload = _get_json(FRANKFURTER_URL)
            rates = {
                str(code).upper(): float(value)
                for code, value in (payload.get("rates") or {}).items()
            }
            rates[BASE_CURRENCY] = 1.0
            result = {
                "base": BASE_CURRENCY,
                "date": payload.get("date"),
                "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "source": "frankfurter",
                "rates": rates,
            }
            _write_json(out_dir / FX_FILE, result)
            return result
        except Exception:  # noqa: BLE001 - fall back to cache/static rates
            pass

    if cached:
        return cached

    result = {
        "base": BASE_CURRENCY,
        "date": None,
        "fetched_at": None,
        "source": "fallback",
        "rates": {BASE_CURRENCY: 1.0, **FALLBACK_RATES},
    }
    _write_json(out_dir / FX_FILE, result)
    return result


def to_eur(
    amount: float | None,
    currency: str | None,
    rates: dict[str, Any],
) -> float | None:
    """Convert ``amount`` in ``currency`` to EUR using EUR-based rates."""

    if amount is None:
        return None
    code = (currency or "").upper()
    if not code:
        return None
    if code == BASE_CURRENCY:
        return round(float(amount), 2)
    rate_table = rates.get("rates") if isinstance(rates, dict) else None
    rate = (rate_table or {}).get(code)
    if not rate:
        return None
    try:
        return round(float(amount) / float(rate), 2)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
