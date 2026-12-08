from __future__ import annotations

from .base import PlatformAdapter
from .shopify import ShopifyAdapter
from .woocommerce import WooCommerceAdapter

_ADAPTERS: tuple[PlatformAdapter, ...] = (ShopifyAdapter(), WooCommerceAdapter())


def get_adapter(platform: str) -> PlatformAdapter:
    normalized = platform.strip().lower()
    for adapter in _ADAPTERS:
        if adapter.matches(normalized):
            return adapter
    raise ValueError(f"no adapter for platform: {platform!r}")
