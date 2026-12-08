from __future__ import annotations

from typing import Any

from ..config import StoreConfig
from ..features import extract_features
from ..models import Product, Variant
from ..utils import as_list, strip_html, to_float
from .base import PlatformAdapter


class ShopifyAdapter(PlatformAdapter):
    """Shopify / Shopify Plus ``/products.json`` catalog."""

    name = "shopify"

    def page_params(self, store: StoreConfig, page: int) -> dict[str, Any]:
        return {"limit": store.page_size or 250, "page": page}

    def parse(self, payload: Any, store: StoreConfig, page_url: str) -> list[Product]:
        items = payload.get("products", []) if isinstance(payload, dict) else []
        return [self._parse_product(item, store, page_url) for item in items]

    def has_next(self, count: int, page_size: int) -> bool:
        return count > 0

    def _parse_product(
        self, item: dict[str, Any], store: StoreConfig, page_url: str
    ) -> Product:
        options = item.get("options") or []
        option_names = [str(option.get("name")) for option in options]

        variants: list[Variant] = []
        prices: list[float] = []
        compare_prices: list[float] = []

        for raw in item.get("variants") or []:
            price = to_float(raw.get("price"))
            compare = to_float(raw.get("compare_at_price"))
            if price is not None:
                prices.append(price)
            if compare is not None:
                compare_prices.append(compare)

            variant_options: dict[str, str] = {}
            for index in range(1, 4):
                value = raw.get(f"option{index}")
                if value:
                    key = (
                        option_names[index - 1]
                        if index - 1 < len(option_names)
                        else f"option{index}"
                    )
                    variant_options[key] = str(value)

            variants.append(
                Variant(
                    id=str(raw.get("id")) if raw.get("id") is not None else None,
                    title=raw.get("title"),
                    sku=raw.get("sku"),
                    price=price,
                    compare_at_price=compare,
                    available=raw.get("available"),
                    options=variant_options,
                )
            )

        tags = as_list(item.get("tags"))
        title = str(item.get("title") or "").strip()
        description = strip_html(item.get("body_html"))
        feature_text = " ".join(part for part in (title, description) if part)
        images = item.get("images") or []
        image = images[0].get("src") if images and isinstance(images[0], dict) else None
        handle = item.get("handle")

        base_url = store.products_url.rsplit("/products.json", 1)[0]
        url = f"{base_url}/products/{handle}" if handle else None

        available = None
        if variants:
            flags = [v.available for v in variants if v.available is not None]
            available = any(flags) if flags else None

        return Product(
            store=store.name,
            platform=store.platform,
            source_url=page_url,
            product_id=str(item.get("id")) if item.get("id") is not None else None,
            handle=handle,
            title=title,
            maker=item.get("vendor"),
            model=item.get("product_type"),
            product_type=item.get("product_type"),
            tags=tags,
            price=min(prices) if prices else None,
            compare_at_price=max(compare_prices) if compare_prices else None,
            currency=store.currency,
            available=available,
            url=url,
            image=image,
            description=description,
            features=extract_features(feature_text, tags, options),
            variants=variants,
        )
