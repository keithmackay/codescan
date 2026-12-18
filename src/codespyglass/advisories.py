"""Validated identifiers and canonical overview links for advisory evidence.

Links are derived from identifiers, never copied from scanner-controlled URLs.
Creating a link does not fetch a page or assert that an identifier is published.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from codespyglass.analyzers.osv_scanner import Vulnerability

_CVE = re.compile(r"CVE-[0-9]{4}-[0-9]{4,}", re.IGNORECASE | re.ASCII)
_GHSA = re.compile(r"GHSA-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}", re.IGNORECASE | re.ASCII)
_OSV = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,127}", re.ASCII)
_SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "moderate": 2, "low": 3}


@dataclass(frozen=True)
class AdvisoryOverview:
    id: str
    url: str
    source: str


def cve_ids(advisory_id: str, aliases: Sequence[str] = ()) -> list[str]:
    """Return distinct, canonical CVE IDs from exact ID/alias matches only."""
    return sorted({value.upper() for value in (advisory_id, *aliases) if _CVE.fullmatch(value)})


def cve_overviews(advisory_id: str, aliases: Sequence[str] = ()) -> list[AdvisoryOverview]:
    return [
        AdvisoryOverview(identifier, f"https://nvd.nist.gov/vuln/detail/{identifier}", "NVD")
        for identifier in cve_ids(advisory_id, aliases)
    ]


def advisory_url(advisory_id: str) -> str | None:
    """Build a trusted-host overview URL for a syntactically safe identifier."""
    if _CVE.fullmatch(advisory_id):
        return f"https://nvd.nist.gov/vuln/detail/{advisory_id.upper()}"
    if _GHSA.fullmatch(advisory_id):
        return f"https://github.com/advisories/{advisory_id.upper()[:5]}{advisory_id[5:].lower()}"
    # CVE/GHSA-shaped malformed identifiers must not silently become another ID.
    if advisory_id.upper().startswith(("CVE-", "GHSA-")):
        return None
    if _OSV.fullmatch(advisory_id):
        return f"https://osv.dev/vulnerability/{advisory_id}"
    return None


def vulnerability_sort_key(item: Vulnerability) -> tuple[int, str, str, str, str, str]:
    """Put critical matches first even when upstream results are package-sorted."""
    return (
        _SEVERITY_ORDER.get((item.severity or "").strip().casefold(), 4),
        item.package.casefold(),
        item.version,
        item.advisory_id,
        item.ecosystem,
        item.source_path or "",
    )
