from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..config import StoreConfig
from ..models import Product


class PlatformAdapter(ABC):
    """Turns a platform's raw JSON page into normalized products."""

    name: str = ""

    def matches(self, platform: str) -> bool:
        return platform.startswith(self.name)

    @abstractmethod
    def page_params(self, store: StoreConfig, page: int) -> dict[str, Any]:
        """Query parameters for the requested page number."""

    @abstractmethod
    def parse(self, payload: Any, store: StoreConfig, page_url: str) -> list[Product]:
        """Convert a raw page payload into a list of products."""

    @abstractmethod
    def has_next(self, count: int, page_size: int) -> bool:
        """Whether another page should be requested after this one."""
