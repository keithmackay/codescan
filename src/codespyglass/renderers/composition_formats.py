"""Shared presentation grouping for complete language/file-format composition.

Eligibility follows whole-system LOC, independently of rounded display shares.
Keeping a format because rules exist does not claim that its files were parsed.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from codespyglass.languages.registry import PACK_IDS, manifest

FORMAT_GROUPING_DESCRIPTION = (
    "Shown separately: languages with CodeSpyglass rules, or formats with at least 1% of all "
    "system nonblank lines. The same format choices apply to project breakdowns. "
    "Other groups the remaining formats; expand it for the breakdown. "
    "Rules available does not mean every file was analyzed."
)


@dataclass(frozen=True)
class CompositionFormatGroups:
    """Copied detail rows and an optional reconciled Other presentation row."""

    primary: list[dict[str, Any]]
    other: list[dict[str, Any]]
    aggregate: dict[str, Any] | None


def _name(row: Mapping[str, Any]) -> str:
    return str(row.get("file_format") or row.get("language") or "Unrecognized")


def _normalized(value: str) -> str:
    return " ".join(value.split()).casefold()


def _count(value: object, field: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{field} must be a nonnegative integer")
    return value


def _available_rule_formats() -> set[str]:
    # HTML has dedicated static accessibility rules outside the pack registry.
    names = {_normalized("HTML")}
    available_ids = set()
    for pack_id in PACK_IDS:
        metadata = manifest(pack_id)
        if not any(
            isinstance(metric, Mapping)
            and metric.get("status") == "supported"
            and isinstance(metric.get("implementation"), str)
            and bool(metric["implementation"])
            for metric in metadata.get("metrics", [])
        ):
            continue
        available_ids.add(pack_id)
        name = str(metadata.get("name", pack_id))
        names.update({_normalized(pack_id), _normalized(name)})
        # These are named identities, not the pack's filename extensions. In
        # particular JSON/YAML stay generic formats for schema-routed infra packs.
        if " / " in name:
            names.update(_normalized(part) for part in name.split(" / ") if part.strip())
    if "bash" in available_ids:
        names.add(_normalized("Shell script"))
    if {"c", "cpp"} <= available_ids:
        names.add(_normalized("C/C++"))
    return names


def _percentage(loc: int, denominator: int) -> float:
    return round(loc / denominator * 100, 2) if denominator else 0.0


def group_composition_formats(
    rows: Sequence[Mapping[str, Any]],
    *,
    system_loc: int,
    scope_loc: int | None = None,
    system_rows: Sequence[Mapping[str, Any]] | None = None,
) -> CompositionFormatGroups:
    """Keep rule-backed or >=1%-of-system formats, grouping the rest as Other.

    ``rows`` are the existing complete composition rows for one scope. Pass the
    complete system rows as ``system_rows`` for project scopes so a globally
    prominent format stays visible consistently, even in a small project.
    Without ``system_rows``, eligibility uses the supplied rows and the same
    whole-system denominator. Zero system LOC keeps only rule-backed formats.

    All detail rows are independent copies, including nested metadata. Existing
    counts are unchanged; display percentages are derived from the supplied
    integer LOC denominators rather than summed rounded percentages.
    """
    system_total = _count(system_loc, "system_loc")
    copied = [deepcopy(dict(row)) for row in rows]
    for row in copied:
        row["loc"] = _count(row.get("loc", 0), "row loc")
        row["files"] = _count(row.get("files", 0), "row files")
    scope_total = (
        sum(row["loc"] for row in copied) if scope_loc is None else _count(scope_loc, "scope_loc")
    )
    totals: dict[str, int] = defaultdict(int)
    for system_row in system_rows if system_rows is not None else rows:
        totals[_normalized(_name(system_row))] += _count(system_row.get("loc", 0), "system row loc")
    visible = _available_rule_formats()
    if system_total:
        visible.update(name for name, loc in totals.items() if loc * 100 >= system_total)
    for row in copied:
        row["percentage"] = _percentage(row["loc"], scope_total)
        row["percentage_of_system"] = _percentage(row["loc"], system_total)
    copied.sort(key=lambda row: (-row["loc"], _normalized(_name(row)), _name(row), row["files"]))
    primary = [row for row in copied if _normalized(_name(row)) in visible]
    other = [row for row in copied if _normalized(_name(row)) not in visible]
    aggregate = None
    if other:
        other_loc = sum(row["loc"] for row in other)
        aggregate = {
            "language": "Other",
            "file_format": "Other",
            "files": sum(row["files"] for row in other),
            "loc": other_loc,
            "percentage": _percentage(other_loc, scope_total),
            "percentage_of_system": _percentage(other_loc, system_total),
        }
    return CompositionFormatGroups(primary=primary, other=other, aggregate=aggregate)
