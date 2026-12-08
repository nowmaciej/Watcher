from __future__ import annotations

import html
import re
from typing import Any, Iterable

_WHITESPACE = re.compile(r"\s+")
_TAG = re.compile(r"<[^>]+>")


def strip_html(value: str | None) -> str | None:
    if not value:
        return None
    text = _TAG.sub(" ", value)
    text = html.unescape(text)
    text = _WHITESPACE.sub(" ", text).strip()
    return text or None


def to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def scale_price(value: Any, minor_unit: int) -> float | None:
    number = to_float(value)
    if number is None:
        return None
    return round(number / (10 ** minor_unit), 2)


def as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, Iterable):
        return [str(part).strip() for part in value if str(part).strip()]
    return []


def first_match(text: str | None, needles: list[str]) -> str | None:
    if not text:
        return None
    lowered = text.lower()
    for needle in needles:
        if needle in lowered:
            return needle
    return None
