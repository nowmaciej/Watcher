# Watcher

Scrape watch-store catalogs into a normalized dataset of makers, products, prices, and specs, then filter them in a local **Streamlit** app with prices normalized to **EUR**.

Supports **Shopify / Shopify Plus** (`/products.json`) and **WooCommerce** (public Store API `/wp-json/wc/store/v1/products`) stores. Designed for a one-off research dump of a watch catalog (makers, references, prices, and features) plus a filter-only GUI.

## Requirements

- Python 3.10+
- Dependencies: `httpx`, `pydantic`, `PyYAML`, `pandas`, `pyarrow`, `duckdb`, `streamlit`

## Install

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# or, as an installable package (adds a `watcher` command):
.\.venv\Scripts\python.exe -m pip install -e .
```

## Usage

Run from the project root so `stores.yaml` and the `watcher` package are found:

```powershell
# Scrape every store in stores.yaml into ./data
.\.venv\Scripts\python.exe -m watcher --config stores.yaml --out data

# Scrape a single store, capped at one page (useful as a smoke test)
.\.venv\Scripts\python.exe -m watcher --store timex --max-pages 1

# Multiple stores
.\.venv\Scripts\python.exe -m watcher --store timex --store topwatch

# Rebuild the catalog from already-downloaded raw pages (no network requests)
.\.venv\Scripts\python.exe -m watcher --reparse

# Resume a run, reusing cached pages and continuing from the first missing page
.\.venv\Scripts\python.exe -m watcher --resume
```

Fetch only the first page of every store:

```powershell
.\.venv\Scripts\python.exe first_page.py
```

If installed with `pip install -e .`, you can use the `watcher` command directly:

```powershell
watcher --config stores.yaml --out data
```

### Options

| Flag | Default | Description |
|------|---------|-------------|
| `--config` | `stores.yaml` | Path to the store configuration |
| `--out` | `data` | Output directory |
| `--store NAME` | all | Only scrape the named store; repeatable (also includes disabled stores) |
| `--concurrency` | `1` | Number of stores fetched in parallel |
| `--max-pages` | `0` | Cap pages per store (`0` = no limit) |
| `--delay` | `5.0` | Seconds between page requests of the same store |
| `--min-interval` | `4.0` | Minimum seconds between any requests (shared limiter) |
| `--jitter` | `1.5` | Random extra seconds added to request spacing |
| `--retries` | `4` | Max retries per request on transport errors / 429 / 5xx |
| `--base-backoff` | `5.0` | Base seconds for exponential backoff |
| `--max-backoff` | `30.0` | Max seconds for a single backoff wait |
| `--resume` | off | Reuse existing raw pages as cache and continue from the first missing page |
| `--reparse` | off | Rebuild the catalog from existing raw pages without any network requests |

The defaults are intentionally conservative because Shopify rate-limits by IP
across **all** Shopify stores, so fast bursts trigger `429 Too Many Requests`.

## Filter GUI (Streamlit + DuckDB)

The GUI is read-only: it filters the scraped catalog and never triggers a scrape.
It works on `data/catalog.parquet`, an enriched copy of `catalog.json` with a
`product_kind` (watch/strap/bracelet/...), canonical specs, and **prices
converted to EUR**.

```powershell
# 1. Build the enriched catalog (detects currencies, fetches EUR FX rates)
.\.venv\Scripts\python.exe -m catalog.prepare

# 2. Launch the local web app (opens in the browser)
.\.venv\Scripts\streamlit.exe run app.py
```

- `catalog.prepare` writes `data/catalog.parquet` and caches `data/currencies.json`
  and `data/fx_rates.json` (EUR rates from frankfurter.app).
- Re-run it after a scrape or `--reparse`. Use `--no-network` to use caches only,
  or `--force-fx` to refresh rates.
- Sidebar filters: search text, product kind, in stock, maker, movement, case
  material, crystal, dial colour, case size, water resistance, EUR price.
- Results can be sorted, viewed as a table or cards, and downloaded as CSV.
- Spec coverage is partial in the scraped data; enable **Include unknown specs**
  to keep products where the selected spec is missing.

## Static web app (Cloudflare Pages)

The same filters also run as a dependency-free static site under `site/`. There
is no Python server at runtime: `app.js` fetches the exported JSON snapshot and
filters it in the browser.

```powershell
# 1. Rebuild the parquet and export the committed web snapshot
.\.venv\Scripts\python.exe -m catalog.prepare --web-dir site

# 2. Preview locally (serve the folder, do not open index.html as file://)
.\.venv\Scripts\python.exe -m http.server 8000 --directory site
# http://localhost:8000/
```

`site/data/catalog.json` (~4.4 MB) and `site/data/facets.json` are committed, so
Cloudflare Pages can deploy the branch directly with **no build command**:

- Framework preset: **None**
- Build command: *(empty)*
- Build output directory: `site`
- Root directory: *(repository root)*

`wrangler.toml` records the same output directory for Wrangler CLI deploys:
`npx wrangler pages deploy site --project-name watcher`.

Refresh the snapshot after a new scrape with
`python -m catalog.prepare --web-dir site` and commit the changed JSON files;
Pages then publishes them on the next deployment.

## Configuration (`stores.yaml`)

```yaml
defaults:
  shopify:
    limit: 250          # ?limit=250&page=N
  woocommerce:
    per_page: 100       # ?per_page=100&page=N

stores:
  - name: timex
    platform: shopify
    products_url: https://timex.com/products.json

  - name: topwatch
    platform: woocommerce
    products_url: https://topwatch.com/wp-json/wc/store/v1/products
    fetcher: curl
    headers:
      User-Agent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ..."
      Accept: "application/json, text/plain, */*"
      Referer: "https://topwatch.com/"
```

- `platform` accepts `shopify`, `shopify_plus`, or `woocommerce`.
- `shopify` and `shopify_plus` share the same `/products.json` endpoint; the `plus` label is informational.
- Each store can override the default page size with a `page_size` field.
- Optional `currency` fills `currency` when the platform omits it (e.g. Shopify).
- Optional `enabled: false` skips a store unless it is named explicitly with `--store`.
- Optional `fetcher: curl` uses the system `curl` binary instead of `httpx`. Use it for sites that return `429`/`403` to Python's TLS fingerprint but serve a normal client (common on Shopify/Cloudflare).
- Optional `headers` overrides the request `User-Agent`/`Accept`/`Referer` for that store (useful for WAF-blocked sites).
- The loader warns if a URL looks like one platform but the declared `platform` is another.

To add a store, append an entry under `stores:`.

## Output

Written to the `--out` directory:

| File | Contents |
|------|----------|
| `catalog.json` | Full structured records (nested features/variants) |
| `catalog.csv` | Spreadsheet-friendly; `features` and `variants` JSON-encoded, `tags` joined |
| `catalog.parquet` | Scraper output; overwritten by `catalog.prepare` with the enriched, EUR-normalized GUI catalog |
| `currencies.json` | Detected settlement currency per store (written by `catalog.prepare`) |
| `fx_rates.json` | Cached EUR-based exchange rates from frankfurter.app |
| `run_report.json` | Per-store status (`ok`/`partial`/`failed`), pages, product count, last error |
| `raw/<store>/page_0001.json` | Raw JSON per fetched page (kept for re-parsing) |

### Product fields

`store`, `platform`, `source_url`, `product_id`, `handle`, `title`, `maker`, `model`, `product_type`, `tags`, `price`, `compare_at_price`, `currency`, `available`, `url`, `image`, `description`, `features`, `variants`.

`features` holds best-effort specs extracted from the title/description/tags and structured attributes: `movement`, `case_material`, `crystal`, `case_size_mm`, `case_thickness_mm`, `lug_width_mm`, `water_resistance_m`, `dial_color`, `strap_material`, `strap_style`, `gender`, `case_color`, `complication`, plus the raw `attributes`/`options`/`tags`. Values come from structured `key:value` tags, WooCommerce attributes and Shopify options first, then regex fallbacks.

The enriched parquet adds `product_kind` and `price_eur` alongside these spec columns.

## How it works

1. Load and validate `stores.yaml` (skip stores with `enabled: false` unless named via `--store`).
2. For each store (concurrently, bounded by `--concurrency`), fetch pages sequentially:
   - **Shopify:** `?limit=<page_size>&page=N`
   - **WooCommerce:** `?per_page=<page_size>&page=N`
3. With `--resume`, existing `raw/<store>/page_*.json` pages are parsed from disk and skipped; only missing pages are fetched.
4. Save each fetched raw page under `raw/<store>/`.
5. Parse the platform payload into normalized `Product`/`Variant` models.
6. Stop when a page returns no new products, then dedupe and export.
7. `catalog.prepare` enriches `catalog.json` (product kind, specs, store currency,
   EUR price) and writes `catalog.parquet`.
8. `app.py` queries the parquet with DuckDB and renders the Streamlit filters.

Requests pass through a shared rate limiter (`--min-interval` + `--jitter`). On
`429` the retry wait honors `Retry-After` (seconds or HTTP-date) and triggers a
shared cooldown so every worker pauses; transport errors and `5xx` use
exponential backoff with jitter.

A failure on any page is caught per store: already-collected products are kept
(`partial`), and the run continues. `--reparse` rebuilds the catalog from raw
pages with no network requests, which is useful after a rate-limited run.

## Project layout

| Path | Purpose |
|------|---------|
| `watcher/` | Scraper: config, HTTP, platform adapters, feature extraction, export |
| `catalog/` | GUI data layer: `schema`, `fx`, `prepare`, `query` (DuckDB) |
| `app.py` | Streamlit filter UI |
| `stores.yaml` | Store list and per-store options |
| `data/` | Catalog outputs, caches and raw pages |
| `site/` | Static Cloudflare Pages app (`index.html`, `styles.css`, `app.js`, committed JSON snapshot in `site/data/`) |
| `wrangler.toml` | Pages output directory for Wrangler CLI deploys |
| `first_page.py` | Fetch only the first page of every store (smoke test) |

## `catalog.prepare` options

| Flag | Default | Description |
|------|---------|-------------|
| `--data-dir` | `data` | Directory containing `catalog.json` |
| `--web-dir` | *(none)* | Also export the static-site snapshot (`catalog.json` + `facets.json`) to this directory (e.g. `site`) |
| `--no-network` | off | Skip currency detection and FX fetch (use cache/fallback) |
| `--force-fx` | off | Ignore the cached FX file and refetch rates |

## Notes and limitations

- Shopify's `/products.json` does not include `currency`; `catalog.prepare` detects each storefront's currency via its `/cart.js` endpoint (WooCommerce products carry their own code, e.g. `ZAR` for topwatch), then converts every price to EUR using cached daily rates. Currencies/rates are cached so `--no-network` works offline.
- Some stores rate-limit or block by client fingerprint: Shopify returned `429` and Cloudflare returned `403` to `httpx` even with browser-like headers, while the system `curl` got `200`. Those stores use `fetcher: curl`. If a store still fails it is recorded as `partial`/`failed` in `run_report.json`; a failure never discards other stores' (or earlier pages') data.
- `topwatch`: `topwatch.co.za` redirects to `topwatch.com`; the Store API lives at `https://topwatch.com/wp-json/wc/store/v1/products` (no `/ZA` prefix). Cloudflare blocks `httpx` via TLS fingerprint, so it uses `fetcher: curl`. If it still fails, set `enabled: false` for that store.
- Feature extraction is heuristic; `description` is retained in `catalog.json` for re-parsing or manual review. Spec coverage is partial (e.g. ~49% movement, ~68% case material, ~67% case size, ~34% water resistance over the current 8k-product catalog); the GUI can optionally keep products with unknown specs.
- Non-watch listings (straps, bracelets, jewellery, accessories) are classified into `product_kind` from product type/tags/title. The GUI defaults to `watch` but can show the other kinds.
- Be considerate: keep `--delay`/`--min-interval` conservative and respect each site's terms of service.
