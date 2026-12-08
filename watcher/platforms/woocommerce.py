from __future__ import annotations

from typing import Any

from ..config import StoreConfig
from ..features import extract_features
from ..models import Product, Variant
from ..utils import as_list, scale_price, strip_html
from .base import PlatformAdapter


class WooCommerceAdapter(PlatformAdapter):
    """WooCommerce Store API (``/wp-json/wc/store/v1/products``) catalog."""

    name = "woocommerce"

    def page_params(self, store: StoreConfig, page: int) -> dict[str, Any]:
        return {"per_page": store.page_size or 100, "page": page}

    def parse(self, payload: Any, store: StoreConfig, page_url: str) -> list[Product]:
        items = payload if isinstance(payload, list) else (payload.get("products") or [])
        return [self._parse_product(item, store, page_url) for item in items]

    def has_next(self, count: int, page_size: int) -> bool:
        return count > 0

    def _parse_product(
        self, item: dict[str, Any], store: StoreConfig, page_url: str
    ) -> Product:
        prices = item.get("prices") or {}
        minor = int(prices.get("currency_minor_unit") or 2)
        currency = prices.get("currency_code")

        price = scale_price(prices.get("price"), minor)
        regular = scale_price(prices.get("regular_price"), minor)
        sale = scale_price(prices.get("sale_price"), minor)
        compare_at_price = regular if regular and price and regular > price else None

        brands = item.get("brands") or []
        maker = None
        if brands and isinstance(brands[0], dict):
            maker = brands[0].get("name")

        tags = as_list(
            [tag.get("name") for tag in item.get("tags") or [] if isinstance(tag, dict)]
        )
        categories = as_list(
            [
                category.get("name")
                for category in item.get("categories") or []
                if isinstance(category, dict)
            ]
        )

        attributes: dict[str, Any] = {}
        for attr in item.get("attributes") or []:
            if not isinstance(attr, dict) or not attr.get("name"):
                continue
            terms = as_list(
                [
                    term.get("name")
                    for term in attr.get("terms") or []
                    if isinstance(term, dict)
                ]
            )
            attributes[str(attr["name"])] = terms[0] if len(terms) == 1 else terms

        images = item.get("images") or []
        image = images[0].get("src") if images and isinstance(images[0], dict) else None

        description = strip_html(item.get("description")) or strip_html(
            item.get("short_description")
        )
        title = str(item.get("name") or "").strip()
        feature_text = " ".join(part for part in (title, description) if part)

        variant = Variant(
            id=str(item.get("id")) if item.get("id") is not None else None,
            title=item.get("name"),
            sku=item.get("sku") or None,
            price=price,
            compare_at_price=compare_at_price,
            available=item.get("is_in_stock"),
            options=attributes,
        )

        all_tags = tags + [category for category in categories if category not in tags]

        return Product(
            store=store.name,
            platform=store.platform,
            source_url=page_url,
            product_id=str(item.get("id")) if item.get("id") is not None else None,
            handle=item.get("slug"),
            title=title,
            maker=maker,
            model=categories[0] if categories else None,
            product_type=categories[0] if categories else None,
            tags=all_tags,
            price=price,
            compare_at_price=compare_at_price,
            currency=currency or store.currency,
            available=item.get("is_in_stock"),
            url=item.get("permalink"),
            image=image,
            description=description,
            features=extract_features(feature_text, tags, None, attributes),
            variants=[variant],
        )
