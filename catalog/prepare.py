"""Build the enriched, EUR-normalized ``data/catalog.parquet`` for the GUI."""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
from typing import Any

import pandas as pd

from watcher.features import classify_product_kind

from .fx import fetch_fx_rates, resolve_currencies, to_eur
from .schema import CATALOG_COLUMNS, NUMERIC_COLUMNS, PRODUCT_KINDS

STRING_FEATURE_COLUMNS = (
    "movement",
    "case_material",
    "crystal",
    "dial_color",
    "strap_material",
    "strap_style",
    "gender",
    "case_color",
    "complication",
)

NUMERIC_FEATURE_COLUMNS = (
    "case_size_mm",
    "case_thickness_mm",
    "lug_width_mm",
    "water_resistance_m",
)


def _load_catalog(data_dir: Path) -> list[dict[str, Any]]:
    path = data_dir / "catalog.json"
    if not path.exists():
        raise SystemExit(
            f"{path} not found - run `python -m watcher --reparse` (or a scrape) first"
        )
    return json.loads(path.read_text(encoding="utf-8"))


def _number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _text(value: Any) -> str:
    return " ".join(html.unescape(str(value or "")).split())


def build_rows(
    records: list[dict[str, Any]],
    currencies: dict[str, str],
    fx: dict[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for record in records:
        features = record.get("features") or {}
        store = str(record.get("store") or "")
        currency = record.get("currency") or currencies.get(store)
        currency = str(currency).upper() if currency else None
        price = _number(record.get("price"))
        if price is not None and price <= 0:
            price = None
        title = _text(record.get("title"))

        row: dict[str, Any] = {
            "store": store,
            "platform": record.get("platform"),
            "product_id": record.get("product_id"),
            "handle": record.get("handle"),
            "title": title,
            "maker": record.get("maker"),
            "model": record.get("model"),
            "product_type": record.get("product_type"),
            "product_kind": classify_product_kind(
                title, record.get("product_type"), record.get("tags")
            ),
            "url": record.get("url"),
            "image": record.get("image"),
            "description": record.get("description"),
            "tags": list(record.get("tags") or []),
            "price": price,
            "currency": currency,
            "price_eur": to_eur(price, currency, fx),
            "available": record.get("available"),
        }

        for column in STRING_FEATURE_COLUMNS:
            value = features.get(column)
            row[column] = str(value) if value not in (None, "") else None

        for column in NUMERIC_FEATURE_COLUMNS:
            row[column] = _number(features.get(column))

        rows.append(row)

    return rows


def write_parquet(rows: list[dict[str, Any]], path: Path) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=list(CATALOG_COLUMNS))
    for column in NUMERIC_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["available"] = frame["available"].astype("boolean")
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path, index=False)
    return frame


def prepare(
    data_dir: Path = Path("data"),
    allow_network: bool = True,
    force_fx: bool = False,
) -> dict[str, Any]:
    records = _load_catalog(data_dir)
    currencies = resolve_currencies(records, data_dir, allow_network=allow_network)
    fx = fetch_fx_rates(data_dir, allow_network=allow_network, force=force_fx)
    rows = build_rows(records, currencies, fx)
    frame = write_parquet(rows, data_dir / "catalog.parquet")

    by_kind = frame["product_kind"].value_counts().to_dict()
    priced = int(frame["price_eur"].notna().sum())
    return {
        "path": data_dir / "catalog.parquet",
        "rows": len(frame),
        "currencies": currencies,
        "fx_source": fx.get("source"),
        "fx_date": fx.get("date"),
        "by_kind": {kind: int(by_kind.get(kind, 0)) for kind in PRODUCT_KINDS},
        "priced_eur": priced,
        "missing_price_eur": len(frame) - priced,
        "price_eur_min": _number(frame["price_eur"].min()),
        "price_eur_max": _number(frame["price_eur"].max()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="catalog.prepare",
        description="Build data/catalog.parquet from data/catalog.json.",
    )
    parser.add_argument(
        "--data-dir", type=Path, default=Path("data"), help="directory with catalog.json"
    )
    parser.add_argument(
        "--no-network",
        action="store_true",
        help="do not detect currencies or fetch FX (use cache/fallback only)",
    )
    parser.add_argument(
        "--force-fx",
        action="store_true",
        help="ignore the cached FX file and refetch rates",
    )
    args = parser.parse_args()

    stats = prepare(
        data_dir=args.data_dir,
        allow_network=not args.no_network,
        force_fx=args.force_fx,
    )

    print(f"Wrote {stats['path']} ({stats['rows']} rows)")
    print(f"FX: {stats['fx_source']} ({stats['fx_date'] or 'no date'})")
    print("Currencies:", ", ".join(f"{k}={v}" for k, v in stats["currencies"].items()))
    print("Product kinds:", ", ".join(f"{k}={v}" for k, v in stats["by_kind"].items()))
    print(
        f"Priced in EUR: {stats['priced_eur']} "
        f"(missing {stats['missing_price_eur']}); "
        f"range {stats['price_eur_min']} - {stats['price_eur_max']}"
    )


if __name__ == "__main__":
    main()
