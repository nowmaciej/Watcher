"""Streamlit filter GUI over the EUR-normalized watch catalog."""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import streamlit as st

from catalog.query import facets, query
from catalog.schema import SORT_OPTIONS, WatchFilter

BASE_DIR = Path(__file__).resolve().parent
PARQUET = BASE_DIR / "data" / "catalog.parquet"

TABLE_COLUMNS = {
    "title": "Watch",
    "maker": "Maker",
    "price_eur": "Price (EUR)",
    "case_size_mm": "Case (mm)",
    "movement": "Movement",
    "case_material": "Case material",
    "crystal": "Crystal",
    "water_resistance_m": "Water (m)",
    "dial_color": "Dial",
    "store": "Store",
    "available": "In stock",
    "url": "Link",
}


@st.cache_data(show_spinner=False)
def load_facets(path: str, mtime: float) -> dict:
    return facets(path)


def _bound(value: float | int | None, default: float) -> float:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return default
    return float(value)


def _sidebar(fac: dict) -> WatchFilter:
    st.sidebar.header("Filters")

    text = st.sidebar.text_input(
        "Search", placeholder="e.g. diver, GMT, Seiko, blue dial"
    )

    kinds = st.sidebar.multiselect(
        "Product kind",
        options=fac["product_kinds"],
        default=["watch"] if "watch" in fac["product_kinds"] else [],
        help="Clear to include straps, bracelets and accessories.",
    )
    in_stock = st.sidebar.checkbox("In stock only", value=True)

    st.sidebar.subheader("Specs")
    makers = st.sidebar.multiselect("Maker", fac["makers"])
    movements = st.sidebar.multiselect("Movement", fac["movements"])
    materials = st.sidebar.multiselect("Case material", fac["case_materials"])
    crystals = st.sidebar.multiselect("Crystal", fac["crystals"])
    dial_colors = st.sidebar.multiselect("Dial colour", fac["dial_colors"])

    size_lo = _bound(fac["case_size_min"], 10.0)
    size_hi = _bound(fac["case_size_max"], 65.0)
    if size_hi <= size_lo:
        size_hi = size_lo + 1
    size_range = st.sidebar.slider(
        "Case size (mm)",
        min_value=float(math.floor(size_lo)),
        max_value=float(math.ceil(size_hi)),
        value=(float(math.floor(size_lo)), float(math.ceil(size_hi))),
        step=1.0,
    )

    water_max = int(min(1000, _bound(fac["water_resistance_max"], 300)))
    water_min = st.sidebar.number_input(
        "Min water resistance (m)",
        min_value=0,
        max_value=max(1000, water_max),
        value=0,
        step=50,
    )

    st.sidebar.subheader("Price")
    price_lo = 0.0
    price_hi = max(1.0, _bound(fac["price_max"], 10000.0))
    price_range = st.sidebar.slider(
        "Price range (EUR)",
        min_value=price_lo,
        max_value=float(math.ceil(price_hi)),
        value=(price_lo, float(math.ceil(price_hi))),
        step=50.0,
    )

    st.sidebar.subheader("Results")
    include_unknown = st.sidebar.checkbox(
        "Include unknown specs",
        value=False,
        help="Keep products that are missing the selected spec values.",
    )
    sort_label = st.sidebar.selectbox("Sort by", list(SORT_OPTIONS.keys()))
    descending = st.sidebar.checkbox("Descending", value=False)
    limit = st.sidebar.number_input(
        "Max results", min_value=10, max_value=2000, value=100, step=10
    )

    filters = WatchFilter(
        makers=makers,
        movements=movements,
        case_materials=materials,
        crystals=crystals,
        dial_colors=dial_colors,
        water_resistance_min=int(water_min) or None,
        in_stock=in_stock,
        product_kinds=kinds,
        include_unknown_specs=include_unknown,
        query=text or None,
        sort_by=sort_label,
        descending=descending,
        limit=int(limit),
    )

    if size_range[0] > math.floor(size_lo):
        filters.case_size_min = float(size_range[0])
    if size_range[1] < math.ceil(size_hi):
        filters.case_size_max = float(size_range[1])
    if price_range[0] > 0:
        filters.price_min = float(price_range[0])
    if price_range[1] < math.ceil(price_hi):
        filters.price_max = float(price_range[1])

    return filters


def _table(frame: pd.DataFrame) -> None:
    display = frame[list(TABLE_COLUMNS)].rename(columns=TABLE_COLUMNS)
    st.dataframe(
        display,
        hide_index=True,
        width="stretch",
        column_config={
            "Price (EUR)": st.column_config.NumberColumn(format="€ %.2f"),
            "Case (mm)": st.column_config.NumberColumn(format="%.1f"),
            "Water (m)": st.column_config.NumberColumn(format="%d"),
            "Link": st.column_config.LinkColumn(display_text="Open"),
        },
    )


def _cards(frame: pd.DataFrame) -> None:
    for _, row in frame.iterrows():
        with st.container(border=True):
            image_col, info_col = st.columns([1, 4])
            with image_col:
                image = row.get("image")
                if isinstance(image, str) and image.startswith("http"):
                    try:
                        st.image(image, width=140)
                    except Exception:  # noqa: BLE001 - broken image is non-fatal
                        st.caption("No image")
                else:
                    st.caption("No image")
            with info_col:
                title = row.get("title") or "Untitled"
                url = row.get("url")
                if isinstance(url, str) and url:
                    st.markdown(f"**[{title}]({url})**")
                else:
                    st.markdown(f"**{title}**")
                price = row.get("price_eur")
                price_text = f"€ {price:,.2f}" if pd.notna(price) else "Price n/a"
                maker = row.get("maker") or "Unknown maker"
                st.write(f"{maker} · {price_text} · {row.get('store')}")
                specs = [
                    f"Case {row['case_size_mm']:.1f}mm"
                    if pd.notna(row.get("case_size_mm"))
                    else None,
                    row.get("movement"),
                    row.get("case_material"),
                    row.get("crystal"),
                    f"{int(row['water_resistance_m'])}m WR"
                    if pd.notna(row.get("water_resistance_m"))
                    else None,
                    f"{row['dial_color']} dial" if row.get("dial_color") else None,
                ]
                st.caption(" · ".join(str(spec) for spec in specs if spec))


def main() -> None:
    st.set_page_config(page_title="Watch Finder", layout="wide")
    st.title("Watch Finder")
    st.caption("Filter the scraped catalog. Prices are normalized to EUR.")

    if not PARQUET.exists():
        st.error(
            "Catalog not found. Run `python -m catalog.prepare` "
            "(after `python -m watcher --reparse`) to build it."
        )
        st.stop()

    fac = load_facets(str(PARQUET), PARQUET.stat().st_mtime)
    filters = _sidebar(fac)

    frame = query(filters, PARQUET)

    metric_cols = st.columns(4)
    metric_cols[0].metric("Matches", f"{len(frame):,}")
    metric_cols[1].metric("Catalog", f"{fac['total']:,}")
    metric_cols[2].metric("Makers", f"{len(fac['makers']):,}")
    metric_cols[3].metric("Stores", f"{fac.get('stores', 0):,}")

    if frame.empty:
        st.info("No watches match these filters. Try widening the search.")
        return

    view = st.radio("View", ["Table", "Cards"], horizontal=True)
    if view == "Table":
        _table(frame)
    else:
        _cards(frame.head(60))
        if len(frame) > 60:
            st.caption("Showing the first 60 cards; narrow the filters to see more.")

    csv = frame[list(TABLE_COLUMNS)].to_csv(index=False).encode("utf-8")
    st.download_button(
        "Download results (CSV)",
        data=csv,
        file_name="watch_results.csv",
        mime="text/csv",
    )


if __name__ == "__main__":
    main()
