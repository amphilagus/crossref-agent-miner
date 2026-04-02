"""Normalize raw Crossref items into a stable work schema."""
from __future__ import annotations

import html
import re
from datetime import date
from typing import Any, Dict, List, Optional


TAG_RE = re.compile(r"<[^>]+>")


def _extract_authors(item: Dict[str, Any]) -> List[str]:
    authors: List[str] = []
    for author in item.get("author", []) or []:
        parts: List[str] = []
        given = author.get("given")
        family = author.get("family")
        if given:
            parts.append(given)
        if family:
            parts.append(family)
        if parts:
            authors.append(" ".join(parts))
    return authors


def _date_from_parts(parts: List[int]) -> Optional[str]:
    if not parts:
        return None
    year = parts[0]
    month = parts[1] if len(parts) >= 2 else 1
    day = parts[2] if len(parts) >= 3 else 1
    try:
        return date(year=year, month=month, day=day).isoformat()
    except ValueError:
        return None


def _extract_published(item: Dict[str, Any]) -> Optional[str]:
    for key in ("published-print", "published-online", "published", "issued", "created"):
        node = item.get(key)
        if not node:
            continue
        parts = node.get("date-parts")
        if parts and isinstance(parts, list) and parts[0]:
            value = _date_from_parts(parts[0])
            if value:
                return value
    return None


def _extract_issn(item: Dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
    print_issn = None
    electronic_issn = None

    for entry in item.get("issn-type", []) or []:
        if entry.get("type") == "print":
            print_issn = entry.get("value")
        elif entry.get("type") == "electronic":
            electronic_issn = entry.get("value")

    if not (print_issn or electronic_issn):
        issn_values = item.get("ISSN", []) or []
        if issn_values:
            print_issn = issn_values[0]
        if len(issn_values) > 1:
            electronic_issn = issn_values[1]

    return print_issn, electronic_issn


def _clean_abstract(abstract: Optional[str]) -> Optional[str]:
    if not abstract:
        return None
    cleaned = TAG_RE.sub(" ", abstract)
    cleaned = html.unescape(cleaned)
    cleaned = " ".join(cleaned.split())
    return cleaned or None


def _extract_references(item: Dict[str, Any]) -> List[str]:
    dois: List[str] = []
    for ref in item.get("reference", []) or []:
        doi = ref.get("DOI") or ref.get("doi")
        if doi and doi not in dois:
            dois.append(doi)
    return dois


def _extract_license(item: Dict[str, Any]) -> List[str]:
    licenses: List[str] = []
    for entry in item.get("license", []) or []:
        url = entry.get("URL") or entry.get("url")
        if url and url not in licenses:
            licenses.append(url)
    return licenses


def normalize_crossref_work(item: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a raw Crossref work item to normalized schema."""
    doi = item.get("DOI") or item.get("doi")
    title = None
    titles = item.get("title") or []
    if titles:
        title = titles[0]

    journal = None
    container = item.get("container-title") or []
    if container:
        journal = container[0]

    issn, eissn = _extract_issn(item)

    return {
        "doi": doi,
        "title": title,
        "authors": _extract_authors(item),
        "published": _extract_published(item),
        "journal": journal,
        "abstract": _clean_abstract(item.get("abstract")),
        "url": item.get("URL") or item.get("url"),
        "citation_count": int(item.get("is-referenced-by-count") or 0),
        "issn": issn,
        "eissn": eissn,
        "work_type": item.get("type"),
        "publisher": item.get("publisher"),
        "references": _extract_references(item),
        "relation": item.get("relation") or {},
        "license": _extract_license(item),
        "subject": list(item.get("subject") or []),
        "source": "crossref",
    }
