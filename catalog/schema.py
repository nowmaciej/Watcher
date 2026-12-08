"""Canonical vocabularies and the filter object shared by the catalog GUI."""

from __future__ import annotations

from dataclasses import dataclass, field

# Canonical spec values (must match what ``watcher.features`` emits).
MOVEMENTS: tuple[str, ...] = (
    "automatic",
    "hand-wound",
    "quartz",
    "meca-quartz",
    "mechanical",
    "solar",
    "kinetic",
    "spring drive",
    "digital",
)

CASE_MATERIALS: tuple[str, ...] = (
    "stainless steel",
    "titanium",
    "ceramic",
    "bronze",
    "carbon",
    "forged carbon",
    "aluminium",
    "resin",
    "brass",
    "gold",
    "pvd",
    "dlc",
)

CRYSTALS: tuple[str, ...] = (
    "sapphire",
    "mineral",
    "hesalite",
    "acrylic",
    "hardlex",
)

DIAL_COLORS: tuple[str, ...] = (
    "black",
    "white",
    "blue",
    "green",
    "red",
    "pink",
    "purple",
    "yellow",
    "orange",
    "brown",
    "grey",
    "silver",
    "gold",
    "rose gold",
    "champagne",
    "mother of pearl",
    "skeleton",
    "multi",
)

PRODUCT_KINDS: tuple[str, ...] = (
    "watch",
    "strap",
    "bracelet",
    "ring",
    "necklace",
    "earrings",
    "charm",
    "pendant",
    "bag",
    "accessory",
    "other",
)

# Column layout of ``data/catalog.parquet`` (order matters for the writer).
CATALOG_COLUMNS: tuple[str, ...] = (
    "store",
    "platform",
    "product_id",
    "handle",
    "title",
    "maker",
    "model",
    "product_type",
    "product_kind",
    "url",
    "image",
    "description",
    "tags",
    "price",
    "currency",
    "price_eur",
    "available",
    "movement",
    "case_material",
    "crystal",
    "case_size_mm",
    "case_thickness_mm",
    "lug_width_mm",
    "water_resistance_m",
    "dial_color",
    "strap_material",
    "strap_style",
    "gender",
    "case_color",
    "complication",
)

NUMERIC_COLUMNS: tuple[str, ...] = (
    "price",
    "price_eur",
    "case_size_mm",
    "case_thickness_mm",
    "lug_width_mm",
    "water_resistance_m",
)

# Sort labels exposed in the GUI -> underlying parquet column.
SORT_OPTIONS: dict[str, str] = {
    "Price (EUR)": "price_eur",
    "Case size (mm)": "case_size_mm",
    "Water resistance (m)": "water_resistance_m",
    "Case thickness (mm)": "case_thickness_mm",
}


@dataclass(slots=True)
class WatchFilter:
    """User-selected filters for a catalog query.

    Multi-value fields are OR-ed within the field and AND-ed across fields.
    Empty lists mean "no restriction". ``include_unknown_specs`` controls
    whether products missing a requested spec are kept or dropped.
    """

    makers: list[str] = field(default_factory=list)
    movements: list[str] = field(default_factory=list)
    case_materials: list[str] = field(default_factory=list)
    crystals: list[str] = field(default_factory=list)
    dial_colors: list[str] = field(default_factory=list)
    case_size_min: float | None = None
    case_size_max: float | None = None
    water_resistance_min: int | None = None
    price_min: float | None = None
    price_max: float | None = None
    in_stock: bool = True
    product_kinds: list[str] = field(default_factory=lambda: ["watch"])
    include_unknown_specs: bool = False
    query: str | None = None
    sort_by: str = "price_eur"
    descending: bool = False
    limit: int | None = None

    def has_spec_filters(self) -> bool:
        """True when at least one optional spec filter is active."""
        return bool(
            self.movements
            or self.case_materials
            or self.crystals
            or self.dial_colors
            or self.case_size_min is not None
            or self.case_size_max is not None
            or self.water_resistance_min is not None
        )
