"""DuckDB queries over ``data/catalog.parquet`` used by the Streamlit GUI."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from .schema import (
    CASE_MATERIALS,
    CRYSTALS,
    DIAL_COLORS,
    MOVEMENTS,
    PRODUCT_KINDS,
    SORT_OPTIONS,
    WatchFilter,
)

DEFAULT_PARQUET = Path("data/catalog.parquet")

_SORTABLE = set(SORT_OPTIONS.values()) | {
    "price_eur",
    "case_size_mm",
    "water_resistance_m",
    "case_thickness_mm",
    "title",
    "maker",
    "store",
}


def _source(path: Path | str) -> str:
    literal = str(path).replace("'", "''")
    return f"read_parquet('{literal}')"


def _placeholders(count: int) -> str:
    return ", ".join("?" for _ in range(count))


def _spec_clause(
    column: str,
    values: list[str],
    where: list[str],
    params: list[Any],
    include_unknown: bool,
) -> None:
    if not values:
        return
    clause = f"{column} IN ({_placeholders(len(values))})"
    if include_unknown:
        clause = f"({clause} OR {column} IS NULL)"
    where.append(clause)
    params.extend(values)


def _range_clause(
    column: str,
    value: float | int | None,
    operator: str,
    where: list[str],
    params: list[Any],
    include_unknown: bool,
) -> None:
    if value is None:
        return
    clause = f"{column} {operator} ?"
    if include_unknown:
        clause = f"({clause} OR {column} IS NULL)"
    where.append(clause)
    params.append(value)


def build_sql(
    filters: WatchFilter,
    parquet: Path | str = DEFAULT_PARQUET,
) -> tuple[str, list[Any]]:
    """Translate a :class:`WatchFilter` into parameterized SQL."""

    where: list[str] = []
    params: list[Any] = []
    include_unknown = filters.include_unknown_specs

    if filters.product_kinds:
        where.append(f"product_kind IN ({_placeholders(len(filters.product_kinds))})")
        params.extend(filters.product_kinds)
    if filters.in_stock:
        where.append("available = TRUE")
    if filters.makers:
        where.append(f"maker IN ({_placeholders(len(filters.makers))})")
        params.extend(filters.makers)

    _spec_clause("movement", filters.movements, where, params, include_unknown)
    _spec_clause(
        "case_material", filters.case_materials, where, params, include_unknown
    )
    _spec_clause("crystal", filters.crystals, where, params, include_unknown)
    _spec_clause("dial_color", filters.dial_colors, where, params, include_unknown)

    _range_clause(
        "case_size_mm", filters.case_size_min, ">=", where, params, include_unknown
    )
    _range_clause(
        "case_size_mm", filters.case_size_max, "<=", where, params, include_unknown
    )
    _range_clause(
        "water_resistance_m",
        filters.water_resistance_min,
        ">=",
        where,
        params,
        include_unknown,
    )

    # Price is always strict: an unknown price cannot satisfy a price filter.
    _range_clause("price_eur", filters.price_min, ">=", where, params, False)
    _range_clause("price_eur", filters.price_max, "<=", where, params, False)

    if filters.query and filters.query.strip():
        needle = f"%{filters.query.strip()}%"
        where.append(
            "(title ILIKE ? OR maker ILIKE ? OR model ILIKE ? "
            "OR description ILIKE ? OR store ILIKE ?)"
        )
        params.extend([needle] * 5)

    sort_column = SORT_OPTIONS.get(filters.sort_by, filters.sort_by)
    if sort_column not in _SORTABLE:
        sort_column = "price_eur"
    direction = "DESC" if filters.descending else "ASC"

    sql = f"SELECT * FROM {_source(parquet)}"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += f" ORDER BY {sort_column} {direction} NULLS LAST"

    if filters.limit is not None and filters.limit > 0:
        sql += f" LIMIT {int(filters.limit)}"

    return sql, params


def query(
    filters: WatchFilter,
    parquet: Path | str = DEFAULT_PARQUET,
) -> pd.DataFrame:
    sql, params = build_sql(filters, parquet)
    con = duckdb.connect()
    try:
        return con.execute(sql, params).df()
    finally:
        con.close()


def _distinct(con: duckdb.DuckDBPyConnection, column: str, source: str) -> set[str]:
    rows = con.execute(
        f"SELECT DISTINCT {column} FROM {source} WHERE {column} IS NOT NULL"
    ).fetchall()
    return {str(row[0]) for row in rows if row[0] is not None}


def facets(parquet: Path | str = DEFAULT_PARQUET) -> dict[str, Any]:
    """Return filter choices and simple ranges for the whole catalog."""

    source = _source(parquet)
    con = duckdb.connect()
    try:
        makers = sorted(_distinct(con, "maker", source), key=str.lower)
        movements = [m for m in MOVEMENTS if m in _distinct(con, "movement", source)]
        materials = [
            m for m in CASE_MATERIALS if m in _distinct(con, "case_material", source)
        ]
        crystals = [c for c in CRYSTALS if c in _distinct(con, "crystal", source)]
        dial_colors = [
            c for c in DIAL_COLORS if c in _distinct(con, "dial_color", source)
        ]
        kinds_present = _distinct(con, "product_kind", source)
        product_kinds = [k for k in PRODUCT_KINDS if k in kinds_present]

        stats = con.execute(
            f"""
            SELECT
                MIN(price_eur), MAX(price_eur),
                MIN(case_size_mm), MAX(case_size_mm),
                MAX(water_resistance_m), COUNT(*), COUNT(DISTINCT store)
            FROM {source}
            """
        ).fetchone()
        by_kind = dict(
            con.execute(
                f"SELECT product_kind, COUNT(*) FROM {source} "
                "GROUP BY product_kind ORDER BY 2 DESC"
            ).fetchall()
        )
    finally:
        con.close()

    return {
        "makers": makers,
        "movements": movements,
        "case_materials": materials,
        "crystals": crystals,
        "dial_colors": dial_colors,
        "product_kinds": product_kinds or list(PRODUCT_KINDS),
        "price_min": stats[0],
        "price_max": stats[1],
        "case_size_min": stats[2],
        "case_size_max": stats[3],
        "water_resistance_max": stats[4],
        "total": stats[5],
        "stores": stats[6],
        "by_kind": by_kind,
    }
