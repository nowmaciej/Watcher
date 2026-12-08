from __future__ import annotations

from typing import Any

import pandas as pd

from .models import Product


def products_to_records(products: list[Product]) -> list[dict[str, Any]]:
    return [product.model_dump() for product in products]


def dedupe(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not records:
        return []

    seen: set[tuple[str, str]] = set()
    unique: list[dict[str, Any]] = []
    for record in records:
        key = (
            str(record.get("store")),
            str(record.get("product_id") or record.get("url") or record.get("title")),
        )
        if key in seen:
            continue
        seen.add(key)
        record["maker"] = _clean_text(record.get("maker"))
        unique.append(record)
    return unique


def _clean_text(value: Any) -> str | None:
    if not value:
        return None
    text = " ".join(str(value).split())
    return text or None


def to_frame(records: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(records)
