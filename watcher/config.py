from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator

DEFAULT_SHOPIFY_PAGE_SIZE = 250
DEFAULT_WOOCOMMERCE_PAGE_SIZE = 100

SUPPORTED_PLATFORMS = {"shopify", "shopify_plus", "woocommerce"}


class StoreConfig(BaseModel):
    name: str
    platform: str
    products_url: str
    page_size: int | None = None
    currency: str | None = None
    enabled: bool = True
    fetcher: str = "httpx"
    headers: dict[str, str] = Field(default_factory=dict)
    note: str | None = None

    @field_validator("platform")
    @classmethod
    def _normalize_platform(cls, value: str) -> str:
        normalized = value.strip().lower().replace(" ", "_")
        if normalized not in SUPPORTED_PLATFORMS:
            raise ValueError(f"unsupported platform: {value!r}")
        return normalized

    @field_validator("fetcher")
    @classmethod
    def _normalize_fetcher(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"httpx", "curl"}:
            raise ValueError(f"unsupported fetcher: {value!r}")
        return normalized

    @property
    def is_shopify(self) -> bool:
        return self.platform.startswith("shopify")

    @property
    def is_woocommerce(self) -> bool:
        return self.platform.startswith("woocommerce")


class Config(BaseModel):
    stores: list[StoreConfig] = Field(default_factory=list)


def _resolve_page_size(platform: str, defaults: dict[str, Any]) -> int:
    if platform.startswith("woocommerce"):
        section = defaults.get("woocommerce") or {}
        return int(section.get("per_page", DEFAULT_WOOCOMMERCE_PAGE_SIZE))
    section = defaults.get("shopify") or {}
    return int(section.get("limit", DEFAULT_SHOPIFY_PAGE_SIZE))


def _infer_platform(url: str) -> str | None:
    lower = url.lower()
    if "/products.json" in lower:
        return "shopify"
    if "wc/store" in lower or "/wp-json/" in lower:
        return "woocommerce"
    return None


def load_config(path: Path) -> Config:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    defaults = data.get("defaults") or {}
    entries = data.get("stores") or []

    stores: list[StoreConfig] = []
    for entry in entries:
        store = StoreConfig(**entry)
        if store.page_size is None:
            store.page_size = _resolve_page_size(store.platform, defaults)

        inferred = _infer_platform(store.products_url)
        if inferred and not store.platform.startswith(inferred):
            print(
                f"[config] warning: {store.name} declares platform "
                f"{store.platform!r} but its URL looks like {inferred!r}"
            )
        stores.append(store)

    return Config(stores=stores)
