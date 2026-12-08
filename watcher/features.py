from __future__ import annotations

import re
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# Canonical spec vocabularies and key aliases.
# ---------------------------------------------------------------------------

_KEY_ALIASES: dict[str, set[str]] = {
    "case_size": {
        "case-width",
        "case width",
        "case size",
        "case-size",
        "case diameter",
        "case-diameter",
        "diameter",
        "size",
    },
    "case_thickness": {
        "case thickness",
        "case-thickness",
        "case height",
        "case-height",
        "thickness",
        "height",
    },
    "lug_width": {
        "strap width",
        "strap-width",
        "lug width",
        "lug-width",
        "band width",
        "band-width",
    },
    "lug_to_lug": {"lug to lug", "lug-to-lug"},
    "case_material": {"case material", "case-material", "material"},
    "crystal": {"crystal type", "crystal-type", "crystal", "glass"},
    "movement": {"movement", "movement type", "movement-type"},
    "water_resistance": {
        "water resistance",
        "water-resistance",
        "water resistant",
        "waterproof",
        "water resistance (m)",
        "water resistance (atm)",
    },
    "dial_color": {"dial_color", "dial color", "dial-color", "dial colour"},
    "dial_style": {"dial", "dial style", "dial-style"},
    "strap_material": {
        "strap_material",
        "strap material",
        "strap-material",
        "strap/bracelet material",
        "band material",
        "band_type",
        "band type",
        "bracelet material",
    },
    "strap_style": {"strap_style", "strap style", "band style", "band_style"},
    "gender": {"gender", "department"},
    "case_color": {"case-color", "case color", "case colour"},
    "complication": {"complication", "complications", "function", "functions"},
    "color": {"color", "colour"},
}

_KEY_LOOKUP: dict[str, str] = {}
for _canonical, _aliases in _KEY_ALIASES.items():
    for _alias in _aliases:
        _KEY_LOOKUP[_alias] = _canonical

_MOVEMENT_TOKENS = [
    "spring drive",
    "eco-drive",
    "meca-quartz",
    "mecha-quartz",
    "mechanical quartz",
    "solar",
    "kinetic",
    "self-winding",
    "self winding",
    "automatic",
    "manual wind",
    "hand-wound",
    "hand wound",
    "hand wind",
    "quartz",
    "mechanical",
    "digital",
]

_CASE_MATERIAL_TOKENS = [
    "forged carbon",
    "stainless steel",
    "titanium",
    "ceramic",
    "bronze",
    "carbon",
    "aluminium",
    "aluminum",
    "resin",
    "brass",
    "gold",
    "pvd",
    "dlc",
]

_CRYSTAL_TOKENS = ["sapphire", "mineral", "hesalite", "acrylic", "hardlex"]

_DIAL_COLOR_TOKENS = [
    "mother of pearl",
    "rose gold",
    "champagne",
    "skeleton",
    "multi",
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
    "gray",
    "silver",
    "gold",
]

_COMPLICATION_TOKENS = [
    "chronograph",
    "moonphase",
    "day-date",
    "day date",
    "gmt",
    "date",
    "diver",
    "world time",
    "alarm",
    "skeleton",
    "tourbillon",
    "perpetual calendar",
]

_CASE_SIZE_RE = re.compile(r"(\d{2}(?:\.\d)?)\s*mm\b", re.IGNORECASE)
_CASE_ANCHORED_RE = re.compile(
    r"(?:case|diameter)[^\d]{0,15}(\d{1,2}(?:\.\d)?)\s*mm", re.IGNORECASE
)
_NUMBER_MM_RE = re.compile(r"(\d{1,3}(?:\.\d)?)\s*(?:mm|millimet(?:er|re)s?)\b", re.IGNORECASE)
_THICKNESS_RE = re.compile(
    r"(?:thickness|thick|height)[^\d]{0,10}(\d{1,2}(?:\.\d)?)\s*mm", re.IGNORECASE
)
_LUG_WIDTH_RE = re.compile(
    r"(?:lug|strap|band)\s*(?:width)?[^\d]{0,6}(\d{1,2}(?:\.\d)?)\s*mm", re.IGNORECASE
)
_WATER_M_RE = re.compile(r"(\d{1,4})\s*(?:m|meters?|metres?)\b", re.IGNORECASE)
_WATER_ATM_RE = re.compile(r"(\d{1,2})\s*atm\b", re.IGNORECASE)
_WATER_BAR_RE = re.compile(r"(\d{1,2}(?:\.\d)?)\s*bar\b", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Text helpers.
# ---------------------------------------------------------------------------


def _normalize(value: str) -> str:
    value = value.strip().lower().replace("_", " ").replace("-", " ")
    return re.sub(r"\s+", " ", value).strip()


def _canonical_key(key: str) -> str | None:
    normalized = _normalize(key)
    if normalized in _KEY_LOOKUP:
        return _KEY_LOOKUP[normalized]
    without_unit = re.sub(r"\s*\((?:mm|cm|m|in|inch|atm)\)\s*$", "", normalized)
    return _KEY_LOOKUP.get(without_unit)


def _iter_values(value: Any) -> Iterable[str]:
    if value is None:
        return
    if isinstance(value, (list, tuple, set)):
        for item in value:
            for text in _iter_values(item):
                yield text
        return
    text = str(value).strip()
    if text:
        yield text


def _add_pair(pairs: dict[str, list[str]], key: str, value: Any) -> None:
    canonical = _canonical_key(key)
    if not canonical:
        return
    bucket = pairs.setdefault(canonical, [])
    for text in _iter_values(value):
        bucket.append(text)


def _collect_pairs(
    tags: list[str] | None,
    options: list[dict[str, Any]] | None,
    attributes: dict[str, Any] | None,
) -> dict[str, list[str]]:
    """Build canonical-key -> raw values, preferring structured sources."""

    pairs: dict[str, list[str]] = {}

    if attributes:
        for key, value in attributes.items():
            _add_pair(pairs, str(key), value)

    for tag in tags or []:
        if ":" in tag:
            key, value = tag.split(":", 1)
            _add_pair(pairs, key, value)

    for option in options or []:
        if not isinstance(option, dict) or not option.get("name"):
            continue
        name = str(option["name"])
        values = option.get("values")
        if values is None:
            values = option.get("value")
        _add_pair(pairs, name, values)

    return pairs


def _first(pairs: dict[str, list[str]], key: str) -> str | None:
    values = pairs.get(key)
    if not values:
        return None
    return values[0]


def _combine(text: str, tags: list[str] | None) -> str:
    parts = [text]
    if tags:
        parts.extend(tags)
    return " ".join(part for part in parts if part)


# ---------------------------------------------------------------------------
# Value canonicalization.
# ---------------------------------------------------------------------------


def _canon_movement(value: str) -> str | None:
    text = _normalize(value)
    if "spring drive" in text:
        return "spring drive"
    if "eco drive" in text or "eco-drive" in text or "solar" in text:
        return "solar"
    if "kinetic" in text:
        return "kinetic"
    if "meca" in text or "mecha" in text or "mechanical quartz" in text:
        return "meca-quartz"
    if "automatic" in text or "auto" in text or "self wind" in text:
        return "automatic"
    if "manual" in text or "hand wind" in text:
        return "hand-wound"
    if "quartz" in text:
        return "quartz"
    if "mechanical" in text:
        return "mechanical"
    if "digital" in text:
        return "digital"
    return None


def _canon_case_material(value: str) -> str | None:
    text = _normalize(value)
    if "forged carbon" in text:
        return "forged carbon"
    if "stainless" in text or "steel" in text:
        return "stainless steel"
    if "titanium" in text:
        return "titanium"
    if "ceramic" in text:
        return "ceramic"
    if "bronze" in text:
        return "bronze"
    if "carbon" in text:
        return "carbon"
    if "aluminium" in text or "aluminum" in text:
        return "aluminium"
    if "resin" in text:
        return "resin"
    if "brass" in text:
        return "brass"
    if "gold" in text:
        return "gold"
    if "pvd" in text:
        return "pvd"
    if "dlc" in text:
        return "dlc"
    return None


def _canon_crystal(value: str) -> str | None:
    text = _normalize(value)
    for crystal in ("sapphire", "mineral", "hesalite", "acrylic", "hardlex"):
        if crystal in text:
            return crystal
    return None


def _canon_dial_color(value: str) -> str | None:
    text = _normalize(value)
    if "mother of pearl" in text:
        return "mother of pearl"
    if "rose gold" in text:
        return "rose gold"
    for color in _DIAL_COLOR_TOKENS:
        if color in text:
            return "grey" if color == "gray" else color
    return None


def _canon_strap_material(value: str) -> str | None:
    text = _normalize(value)
    if "leather" in text:
        return "leather"
    if "silicone" in text:
        return "silicone"
    if "rubber" in text:
        return "rubber"
    if "nylon" in text or "fabric" in text or "canvas" in text or "nato" in text:
        return "nylon"
    if "mesh" in text:
        return "mesh"
    if "resin" in text:
        return "resin"
    if "steel" in text or "metal" in text or "link" in text:
        return "stainless steel"
    return None


def _canon_gender(value: str) -> str | None:
    text = _normalize(value)
    if "unisex" in text:
        return "unisex"
    if "women" in text or "woman" in text or "ladies" in text or "female" in text:
        return "women"
    if "men" in text or "man" in text or "male" in text or "gents" in text:
        return "men"
    if "kid" in text or "child" in text or "boy" in text or "girl" in text:
        return "kids"
    return None


def _canon_complication(value: str) -> str | None:
    text = _normalize(value)
    for token in _COMPLICATION_TOKENS:
        if token in text:
            return token.replace(" ", "-") if token in {"day date", "world time"} else token
    return None


def _parse_mm(value: str) -> float | None:
    match = _NUMBER_MM_RE.search(value)
    if match:
        return float(match.group(1))
    match = re.search(r"(\d{1,3}(?:\.\d)?)", value)
    if match:
        number = float(match.group(1))
        if 1 <= number <= 70:
            return number
    return None


def _parse_water(value: str) -> int | None:
    text = _normalize(value)
    atm = _WATER_ATM_RE.search(text)
    if atm:
        return int(atm.group(1)) * 10
    bar = _WATER_BAR_RE.search(text)
    if bar:
        return int(round(float(bar.group(1)) * 10))
    match = _WATER_M_RE.search(text)
    if match:
        return int(match.group(1))
    match = re.search(r"(\d{2,4})", text)
    if match:
        number = int(match.group(1))
        if 10 <= number <= 3000:
            return number
    return None


def _clamp(value: float | int | None, low: float, high: float) -> float | int | None:
    if value is None:
        return None
    return value if low <= value <= high else None


def _first_token(text: str, tokens: list[str]) -> str | None:
    lowered = text.lower()
    for token in tokens:
        if token in lowered:
            return token
    return None


# ---------------------------------------------------------------------------
# Product-kind classification.
# ---------------------------------------------------------------------------

_WATCH_TYPES = {"watch", "watches", "core watch", "iwc watches", "tribute"}
_NONWATCH_TYPES = {
    "strap": "strap",
    "straps": "strap",
    "smartwatch strap": "strap",
    "bracelet": "bracelet",
    "necklace": "necklace",
    "earrings": "earrings",
    "ring": "ring",
    "charm": "charm",
    "pendant": "pendant",
    "bag": "bag",
    "accessory": "accessory",
    "accessories": "accessory",
    "luxury watch accessories": "accessory",
    "watch accessories": "accessory",
    "edc": "accessory",
    "options hidden product": "other",
    "clock": "other",
    "eyewear": "other",
}

# Words that mark a "watch ..." tag as an accessory rather than a watch.
_ACCESSORY_TAG_WORDS = (
    "accessor",
    "strap",
    "band",
    "bracelet",
    "part",
    "clasp",
    "buckle",
    "spring bar",
    "link",
    "tool",
    "pouch",
    "roll",
    "box",
    "finder",
    "plan",
)

# Free-text hints that almost always describe a watch even without the word.
_WATCH_HINTS = (
    "automatic",
    "quartz",
    "meca",
    "mechanical",
    "diver",
    "chronograph",
    "eco-drive",
    "gmt",
    "skeleton",
)

_ACCESSORY_HINTS = (
    "clasp",
    "buckle",
    "spring bar",
    "replacement part",
    "parts:",
    "links",
    "watch tool",
    "travel",
    "pouch",
    "roll",
    "protection plan",
)


def classify_product_kind(
    title: str | None,
    product_type: str | None,
    tags: list[str] | None = None,
) -> str:
    """Best-effort classification into one of ``schema.PRODUCT_KINDS``."""

    ptype = _normalize(product_type or "")
    if ptype in _WATCH_TYPES:
        return "watch"
    if ptype in _NONWATCH_TYPES:
        return _NONWATCH_TYPES[ptype]

    tag_kinds = {
        _normalize(tag.split(":", 1)[1])
        for tag in tags or []
        if tag.lower().startswith("type:")
    }
    if tag_kinds & {"watch", "watches"}:
        return "watch"

    # Store tags like "Automatic Watches" / "Pilot Watches" indicate a watch,
    # while "Watch Bands" / "Watch Accessories" must not.
    for tag in tags or []:
        lowered = _normalize(tag)
        if re.search(r"\bwatch(?:es)?\b", lowered) and not any(
            word in lowered for word in _ACCESSORY_TAG_WORDS
        ):
            return "watch"

    tag_set = {_normalize(tag) for tag in tags or []}
    if tag_set & {"accessory", "accessories"}:
        return "accessory"
    if any(tag.endswith("strap") or tag in {"strap", "straps"} for tag in tag_set):
        return "strap"

    text = _normalize(title or "")
    if (
        re.search(r"\b(strap|band)\b.{0,40}\bfor\b", text)
        or re.search(r"\breplacement (?:strap|band|bracelet)\b", text)
        or re.match(r"^\d{1,2}\s*mm\b", text)
    ):
        return "strap"
    if re.search(r"\b(watch|timepiece|chronograph)\b", text):
        return "watch"
    if re.search(r"\b(strap|band)\b", text):
        return "strap"
    if "bracelet" in text:
        return "bracelet"
    if "necklace" in text:
        return "necklace"
    if "earring" in text:
        return "earrings"
    if re.search(r"\bring\b", text):
        return "ring"
    if "charm" in text:
        return "charm"
    if "pendant" in text:
        return "pendant"
    if "eyewear" in text or "sunglasses" in text:
        return "other"
    if "bag" in text:
        return "bag"
    if any(hint in text for hint in _ACCESSORY_HINTS):
        return "accessory"
    if any(hint in text for hint in _WATCH_HINTS):
        return "watch"
    return "other"


# ---------------------------------------------------------------------------
# Public API.
# ---------------------------------------------------------------------------


def extract_features(
    description: str | None,
    tags: list[str] | None = None,
    options: list[dict[str, Any]] | None = None,
    attributes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract watch specs from free text plus structured tag/attribute metadata.

    Structured ``key:value`` tags, WooCommerce attributes and Shopify options
    take precedence over regex scanning of the title/description.
    """

    features: dict[str, Any] = {}
    text = description or ""
    pairs = _collect_pairs(tags, options, attributes)
    scan_text = _combine(text, tags)

    # Movement -----------------------------------------------------------------
    movement = None
    raw = _first(pairs, "movement")
    if raw:
        movement = _canon_movement(raw)
    if not movement:
        token = _first_token(scan_text, _MOVEMENT_TOKENS)
        if token:
            movement = _canon_movement(token)
    if movement:
        features["movement"] = movement

    # Case material ------------------------------------------------------------
    material = None
    raw = _first(pairs, "case_material")
    if raw:
        material = _canon_case_material(raw)
    if not material:
        token = _first_token(scan_text, _CASE_MATERIAL_TOKENS)
        if token:
            material = _canon_case_material(token)
    if material:
        features["case_material"] = material

    # Crystal ------------------------------------------------------------------
    crystal = None
    raw = _first(pairs, "crystal")
    if raw:
        crystal = _canon_crystal(raw)
    if not crystal:
        token = _first_token(scan_text, _CRYSTAL_TOKENS)
        if token:
            crystal = _canon_crystal(token)
    if crystal:
        features["crystal"] = crystal

    # Case size ----------------------------------------------------------------
    case_size = None
    raw = _first(pairs, "case_size")
    if raw:
        case_size = _parse_mm(raw)
    if case_size is None:
        match = _CASE_ANCHORED_RE.search(text)
        if match:
            case_size = float(match.group(1))
    if case_size is None:
        match = _CASE_SIZE_RE.search(text)
        if match:
            case_size = float(match.group(1))
    case_size = _clamp(case_size, 10, 70)
    if case_size is not None:
        features["case_size_mm"] = case_size

    # Case thickness -----------------------------------------------------------
    if raw := _first(pairs, "case_thickness"):
        value = _clamp(_parse_mm(raw), 3, 30)
        if value is not None:
            features["case_thickness_mm"] = value
    else:
        match = _THICKNESS_RE.search(text)
        if match:
            value = _clamp(float(match.group(1)), 3, 30)
            if value is not None:
                features["case_thickness_mm"] = value

    # Lug width ----------------------------------------------------------------
    if raw := _first(pairs, "lug_width"):
        value = _clamp(_parse_mm(raw), 5, 30)
        if value is not None:
            features["lug_width_mm"] = value
    else:
        match = _LUG_WIDTH_RE.search(text)
        if match:
            value = _clamp(float(match.group(1)), 5, 30)
            if value is not None:
                features["lug_width_mm"] = value

    if raw := _first(pairs, "lug_to_lug"):
        value = _clamp(_parse_mm(raw), 20, 80)
        if value is not None:
            features["lug_to_lug_mm"] = value

    # Water resistance ---------------------------------------------------------
    water = None
    raw = _first(pairs, "water_resistance")
    if raw:
        water = _parse_water(raw)
    if water is None:
        atm = _WATER_ATM_RE.search(text)
        if atm:
            water = int(atm.group(1)) * 10
        else:
            match = _WATER_M_RE.search(text)
            if match:
                water = int(match.group(1))
    water = _clamp(water, 10, 3000)
    if water is not None:
        features["water_resistance_m"] = water

    # Dial ---------------------------------------------------------------------
    dial_color = None
    raw = _first(pairs, "dial_color") or _first(pairs, "color")
    if raw:
        dial_color = _canon_dial_color(raw)
    if not dial_color:
        # Only fall back to a color word that is tied to "dial" in the text.
        for match in re.finditer(r"dial[^\d]{0,20}?([a-z]+(?: gold)?)", text, re.IGNORECASE):
            dial_color = _canon_dial_color(match.group(1))
            if dial_color:
                break
    if dial_color:
        features["dial_color"] = dial_color

    if raw := _first(pairs, "dial_style"):
        features["dial_style"] = raw.strip().lower()

    # Strap --------------------------------------------------------------------
    if raw := _first(pairs, "strap_material"):
        strap_material = _canon_strap_material(raw)
        if strap_material:
            features["strap_material"] = strap_material
    if raw := _first(pairs, "strap_style"):
        features["strap_style"] = raw.strip().lower()

    # Case color / gender / complication --------------------------------------
    if raw := _first(pairs, "case_color"):
        features["case_color"] = raw.strip().lower()

    gender = None
    raw = _first(pairs, "gender")
    if raw:
        gender = _canon_gender(raw)
    if not gender:
        for token in tags or []:
            lowered = token.lower()
            if lowered.startswith("for:"):
                gender = _canon_gender(lowered.split(":", 1)[1])
                if gender:
                    break
            elif lowered in {"mens", "men", "womens", "women", "unisex"}:
                gender = _canon_gender(lowered)
                break
    if gender:
        features["gender"] = gender

    if raw := _first(pairs, "complication"):
        complication = _canon_complication(raw)
        if complication:
            features["complication"] = complication

    # Preserve the raw metadata blocks (backwards compatible with the scraper).
    if attributes:
        features["attributes"] = attributes
    if options:
        features["options"] = {
            str(option.get("name")): option.get("values")
            for option in options
            if option.get("name")
        }
    if tags:
        features["tags"] = tags

    return features
