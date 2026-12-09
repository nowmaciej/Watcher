"""Build the enriched, EUR-normalized ``data/catalog.parquet`` for the GUI."""

from __future__ import annotations

import argparse
import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from watcher.features import classify_product_kind

from .fx import fetch_fx_rates, resolve_currencies, to_eur
from .schema import (
    CASE_MATERIALS,
    CATALOG_COLUMNS,
    CRYSTALS,
    DIAL_COLORS,
    MOVEMENTS,
    NUMERIC_COLUMNS,
    PRODUCT_KINDS,
)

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


WEB_COLUMNS = (
    "store",
    "product_id",
    "title",
    "maker",
    "product_kind",
    "url",
    "image",
    "price_eur",
    "currency",
    "available",
    "movement",
    "case_material",
    "crystal",
    "case_size_mm",
    "water_resistance_m",
    "dial_color",
)


def _web_value(value: Any) -> Any:
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


def build_facets(frame: pd.DataFrame) -> dict[str, Any]:
    def distinct(column: str) -> list[str]:
        return sorted(
            {str(v) for v in frame[column].dropna().tolist() if str(v)},
            key=str.lower,
        )

    def ordered(canonical: tuple[str, ...], present: set[str]) -> list[str]:
        return [v for v in canonical if v in present]

    movement_present = set(distinct("movement"))
    material_present = set(distinct("case_material"))
    crystal_present = set(distinct("crystal"))
    dial_present = set(distinct("dial_color"))
    kind_present = set(distinct("product_kind"))

    price_min = frame["price_eur"].min()
    price_max = frame["price_eur"].max()
    size_min = frame["case_size_mm"].min()
    size_max = frame["case_size_mm"].max()
    water_max = frame["water_resistance_m"].max()
    by_kind = frame["product_kind"].value_counts().to_dict()

    return {
        "makers": distinct("maker"),
        "movements": ordered(MOVEMENTS, movement_present),
        "case_materials": ordered(CASE_MATERIALS, material_present),
        "crystals": ordered(CRYSTALS, crystal_present),
        "dial_colors": ordered(DIAL_COLORS, dial_present),
        "product_kinds": [k for k in PRODUCT_KINDS if k in kind_present],
        "price_min": _web_value(price_min),
        "price_max": _web_value(price_max),
        "case_size_min": _web_value(size_min),
        "case_size_max": _web_value(size_max),
        "water_resistance_max": _web_value(water_max),
        "total": int(len(frame)),
        "stores": int(frame["store"].nunique()),
        "by_kind": {str(k): int(v) for k, v in by_kind.items()},
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def write_web(frame: pd.DataFrame, site_dir: Path) -> dict[str, Path]:
    out = site_dir / "data"
    out.mkdir(parents=True, exist_ok=True)

    web = frame[[column for column in WEB_COLUMNS if column in frame.columns]].copy()
    for column in ("price_eur", "case_size_mm"):
        if column in web:
            web[column] = web[column].round(2)
    for column in ("water_resistance_m",):
        if column in web:
            web[column] = web[column].astype("Int64")
    web = web.where(pd.notna(web), None)

    records = []
    for row in web.to_dict(orient="records"):
        clean = {}
        for key, value in row.items():
            if isinstance(value, (pd.Timestamp,)):
                clean[key] = str(value)
            elif pd.api.types.is_scalar(value) and pd.isna(value):
                clean[key] = None
            elif hasattr(value, "item") and not isinstance(value, (str, bytes)):
                clean[key] = value.item()
            else:
                clean[key] = value
        records.append(clean)

    catalog_path = out / "catalog.json"
    facets_path = out / "facets.json"
    catalog_path.write_text(
        json.dumps(records, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    facets_path.write_text(
        json.dumps(build_facets(frame), ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return {"catalog_json": catalog_path, "facets_json": facets_path}


def prepare(
    data_dir: Path = Path("data"),
    allow_network: bool = True,
    force_fx: bool = False,
    web_dir: Path | None = None,
) -> dict[str, Any]:
    records = _load_catalog(data_dir)
    currencies = resolve_currencies(records, data_dir, allow_network=allow_network)
    fx = fetch_fx_rates(data_dir, allow_network=allow_network, force=force_fx)
    rows = build_rows(records, currencies, fx)
    frame = write_parquet(rows, data_dir / "catalog.parquet")

    web_paths: dict[str, Path] = {}
    if web_dir is not None:
        web_paths = write_web(frame, web_dir)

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
        "web_paths": web_paths,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="catalog.prepare",
        description="Build data/catalog.parquet (and optional web JSON) from data/catalog.json.",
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
    parser.add_argument(
        "--web-dir",
        type=Path,
        default=None,
        help="also write static web data (catalog.json + facets.json) to this directory",
    )
    args = parser.parse_args()

    stats = prepare(
        data_dir=args.data_dir,
        allow_network=not args.no_network,
        force_fx=args.force_fx,
        web_dir=args.web_dir,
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
    for name, path in (stats.get("web_paths") or {}).items():
        print(f"  {name}: {path}")


if __name__ == "__main__":
    main()
