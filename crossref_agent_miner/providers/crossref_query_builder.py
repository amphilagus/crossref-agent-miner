"""Helpers for building Crossref query params."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional


def _stringify(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def build_filter_string(filters: Dict[str, Any]) -> Optional[str]:
    """Build Crossref filter string from a dictionary payload."""
    if not filters:
        return None

    segments: List[str] = []
    for key, value in filters.items():
        if value is None:
            continue
        if isinstance(value, (list, tuple, set)):
            values: Iterable[Any] = value
        else:
            values = [value]
        for item in values:
            segments.append(f"{key}:{_stringify(item)}")

    return ",".join(segments) if segments else None


def build_search_params(
    query: str,
    *,
    filters: Optional[Dict[str, Any]] = None,
    cursor: str = "*",
    rows: int = 100,
    sort: Optional[str] = None,
    order: Optional[str] = None,
) -> Dict[str, Any]:
    """Build query params for Crossref /works endpoint."""
    params: Dict[str, Any] = {
        "query": query,
        "rows": rows,
        "cursor": cursor,
    }

    filter_string = build_filter_string(filters or {})
    if filter_string:
        params["filter"] = filter_string

    if sort:
        params["sort"] = sort
    if order:
        params["order"] = order

    return params
