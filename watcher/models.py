from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class Variant(BaseModel):
    """A single purchasable variant (SKU) of a product."""

    id: str | None = None
    title: str | None = None
    sku: str | None = None
    price: float | None = None
    compare_at_price: float | None = None
    available: bool | None = None
    options: dict[str, str] = Field(default_factory=dict)


class Product(BaseModel):
    """A normalized watch product entry from any supported platform."""

    store: str
    platform: str
    source_url: str
    product_id: str | None = None
    handle: str | None = None
    title: str = ""
    maker: str | None = None
    model: str | None = None
    product_type: str | None = None
    tags: list[str] = Field(default_factory=list)
    price: float | None = None
    compare_at_price: float | None = None
    currency: str | None = None
    available: bool | None = None
    url: str | None = None
    image: str | None = None
    description: str | None = None
    features: dict[str, Any] = Field(default_factory=dict)
    variants: list[Variant] = Field(default_factory=list)
