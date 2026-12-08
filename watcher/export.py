from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import Product
from .normalize import dedupe, products_to_records, to_frame


def export_catalog(products: list[Product], out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    records = dedupe(products_to_records(products))

    json_path = out_dir / "catalog.json"
    json_path.write_text(
        json.dumps(records, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    csv_records = [_flatten_for_csv(record) for record in records]
    frame = to_frame(csv_records)
    csv_path = out_dir / "catalog.csv"
    frame.to_csv(csv_path, index=False, encoding="utf-8-sig")

    written: dict[str, Path] = {"json": json_path, "csv": csv_path}

    parquet_path = out_dir / "catalog.parquet"
    try:
        frame.to_parquet(parquet_path, index=False)
        written["parquet"] = parquet_path
    except Exception:
        pass

    return written


def _flatten_for_csv(record: dict[str, Any]) -> dict[str, Any]:
    row = dict(record)
    row["tags"] = "; ".join(row.get("tags") or [])
    row["features"] = json.dumps(row.get("features") or {}, ensure_ascii=False)
    row["variants"] = json.dumps(row.get("variants") or [], ensure_ascii=False)
    return row
