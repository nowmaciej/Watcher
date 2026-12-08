from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlencode

import httpx

from .config import StoreConfig, load_config
from .export import export_catalog
from .http import (
    RequestGovernor,
    fetch_json,
    fetch_json_curl,
    make_client,
    save_raw,
)
from .models import Product
from .platforms import get_adapter


@dataclass
class StoreResult:
    name: str
    status: str
    products: list[Product] = field(default_factory=list)
    pages: int = 0
    last_error: str | None = None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="watcher",
        description="Scrape watch-store catalogs into a normalized dataset.",
    )
    parser.add_argument(
        "--config", type=Path, default=Path("stores.yaml"), help="path to stores.yaml"
    )
    parser.add_argument(
        "--out", type=Path, default=Path("data"), help="output directory"
    )
    parser.add_argument(
        "--store",
        action="append",
        metavar="NAME",
        help="only scrape the named store(s); repeatable",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=1,
        help="number of stores fetched in parallel (default: 1)",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=0,
        help="cap pages per store (0 = no limit)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=5.0,
        help="seconds to wait between page requests of the same store",
    )
    parser.add_argument(
        "--min-interval",
        type=float,
        default=4.0,
        help="minimum seconds between any requests (shared rate limit)",
    )
    parser.add_argument(
        "--jitter",
        type=float,
        default=1.5,
        help="random extra seconds added to request spacing",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=4,
        help="max retries per request on transport errors / 429 / 5xx",
    )
    parser.add_argument(
        "--base-backoff",
        type=float,
        default=5.0,
        help="base seconds for exponential backoff",
    )
    parser.add_argument(
        "--max-backoff",
        type=float,
        default=30.0,
        help="max seconds for a single backoff wait",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="reuse existing raw pages as cache and continue from the first missing page",
    )
    parser.add_argument(
        "--reparse",
        action="store_true",
        help="rebuild the catalog from existing raw pages without any network requests",
    )
    return parser


def _page_url(store: StoreConfig, adapter, page: int) -> str:
    return f"{store.products_url}?{urlencode(adapter.page_params(store, page))}"


async def scrape_store(
    client: httpx.AsyncClient,
    store: StoreConfig,
    raw_dir: Path,
    max_pages: int,
    delay: float,
    governor: RequestGovernor,
    retries: int,
    base_backoff: float,
    max_backoff: float,
    resume: bool,
) -> StoreResult:
    adapter = get_adapter(store.platform)
    page_size = store.page_size or 250
    page = 1
    products: list[Product] = []
    seen: set[str] = set()
    pages = 0
    last_error: str | None = None

    while True:
        path = raw_dir / store.name / f"page_{page:04d}.json"
        payload = None
        from_cache = False

        if resume and path.exists():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                from_cache = True
            except (OSError, ValueError):
                payload = None

        if payload is None:
            params = adapter.page_params(store, page)
            try:
                if store.fetcher == "curl":
                    payload = await fetch_json_curl(
                        store.products_url,
                        params=params,
                        headers=store.headers or None,
                        governor=governor,
                        max_retries=retries,
                        base_backoff=base_backoff,
                        max_backoff=max_backoff,
                    )
                else:
                    payload = await fetch_json(
                        client,
                        store.products_url,
                        params=params,
                        headers=store.headers or None,
                        governor=governor,
                        max_retries=retries,
                        base_backoff=base_backoff,
                        max_backoff=max_backoff,
                    )
            except Exception as error:  # noqa: BLE001
                last_error = f"page {page}: {error}"
                print(f"[{store.name}] ERROR {last_error}", flush=True)
                break
            save_raw(raw_dir, store.name, page, payload)

        page_products = adapter.parse(payload, store, _page_url(store, adapter, page))
        new = 0
        for product in page_products:
            key = str(product.product_id or product.url or product.title)
            if key in seen:
                continue
            seen.add(key)
            products.append(product)
            new += 1
        pages += 1

        source = " (cached)" if from_cache else ""
        print(
            f"[{store.name}] page {page}: +{new} new ({len(products)} total){source}",
            flush=True,
        )

        if new == 0:
            break
        if not adapter.has_next(len(page_products), page_size):
            break
        if max_pages and pages >= max_pages:
            print(f"[{store.name}] stopped at --max-pages={max_pages}", flush=True)
            break

        page += 1
        if delay and not from_cache:
            await asyncio.sleep(delay)

    status = "ok"
    if last_error:
        status = "partial" if products else "failed"

    return StoreResult(store.name, status, products, pages, last_error)


def reparse_store(store: StoreConfig, raw_dir: Path) -> StoreResult:
    adapter = get_adapter(store.platform)
    store_dir = raw_dir / store.name
    if not store_dir.exists():
        return StoreResult(store.name, "failed", [], 0, "no raw pages")

    products: list[Product] = []
    seen: set[str] = set()
    pages = 0
    last_error: str | None = None

    for path in sorted(store_dir.glob("page_*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            last_error = f"{path.name}: {error}"
            continue

        try:
            page = int(path.stem.rsplit("_", 1)[-1])
        except ValueError:
            page = pages + 1

        page_products = adapter.parse(payload, store, _page_url(store, adapter, page))
        for product in page_products:
            key = str(product.product_id or product.url or product.title)
            if key in seen:
                continue
            seen.add(key)
            products.append(product)
        pages += 1

    status = "ok"
    if last_error:
        status = "partial" if products else "failed"

    return StoreResult(store.name, status, products, pages, last_error)


def collect_from_raw(
    stores: list[StoreConfig], raw_dir: Path
) -> tuple[list[StoreResult], list[Product]]:
    """Rebuild every store that has raw pages on disk (the catalog source of truth)."""

    results: list[StoreResult] = []
    products: list[Product] = []
    for store in stores:
        if not (raw_dir / store.name).exists():
            continue
        result = reparse_store(store, raw_dir)
        results.append(result)
        products.extend(result.products)
    return results, products


def write_run_report(results: list[StoreResult], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "run_report.json"
    payload = [
        {
            "store": result.name,
            "status": result.status,
            "pages": result.pages,
            "products": len(result.products),
            "last_error": result.last_error,
        }
        for result in results
    ]
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


async def run(args: argparse.Namespace) -> None:
    config = load_config(args.config)
    stores = config.stores

    if args.store:
        wanted = set(args.store)
        stores = [store for store in stores if store.name in wanted]
        missing = wanted - {store.name for store in stores}
        if missing:
            raise SystemExit(f"unknown store(s): {', '.join(sorted(missing))}")
    else:
        disabled = [store.name for store in stores if not store.enabled]
        if disabled:
            print(
                f"[config] skipped disabled store(s): {', '.join(disabled)}",
                flush=True,
            )
        stores = [store for store in stores if store.enabled]

    if not stores:
        raise SystemExit("no stores to scrape")

    raw_dir = args.out / "raw"

    if args.reparse:
        print(f"[reparse] rebuilding catalog from {raw_dir}", flush=True)
        results, catalog_products = collect_from_raw(config.stores, raw_dir)
    else:
        governor = RequestGovernor(args.min_interval, args.jitter)
        semaphore = asyncio.Semaphore(max(1, args.concurrency))

        async with make_client() as client:

            async def worker(store: StoreConfig) -> StoreResult:
                async with semaphore:
                    try:
                        return await scrape_store(
                            client,
                            store,
                            raw_dir,
                            args.max_pages,
                            args.delay,
                            governor,
                            args.retries,
                            args.base_backoff,
                            args.max_backoff,
                            args.resume,
                        )
                    except Exception as error:  # noqa: BLE001
                        print(f"[{store.name}] ERROR: {error}", flush=True)
                        return StoreResult(store.name, "failed", [], 0, str(error))

            results = await asyncio.gather(*(worker(store) for store in stores))

        # Always rebuild the catalog from every store's raw pages on disk so a
        # partial or --store run never drops previously collected data.
        _, catalog_products = collect_from_raw(config.stores, raw_dir)

    written = export_catalog(catalog_products, args.out)
    report_path = write_run_report(results, args.out)

    print("\n=== Summary ===")
    print(f"{'store':22} {'status':9} {'pages':>5} {'products':>9}")
    for result in results:
        print(
            f"{result.name:22} {result.status:9} "
            f"{result.pages:>5} {len(result.products):>9}"
        )
        if result.last_error:
            print(f"  last error: {result.last_error}")

    print(
        f"\nCatalog now contains {len(catalog_products)} products "
        f"from {len(config.stores)} configured store(s)."
    )
    for kind, path in written.items():
        print(f"  {kind}: {path}")
    print(f"  report: {report_path}")


def main() -> None:
    args = build_parser().parse_args()
    asyncio.run(run(args))
