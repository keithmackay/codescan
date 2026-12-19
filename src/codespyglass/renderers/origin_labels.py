"""Origin badges for findings in team, vendored, generated or unknown-origin code.

The label comes from the shared path classifier (``file_classification.code_origin``).
It describes where a finding sits; it never hides or removes one.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from codespyglass.file_classification import CODE_ORIGIN_LABELS, CODE_ORIGINS

# The evidence page's existing "Source origin" filter values for each finding origin.
EXPLORER_ORIGIN = {"team": "project", "vendored": "vendor", "generated": "generated"}

ORIGIN_STYLE = (
    ".origin-badge{display:inline-block;border-radius:999px;padding:.05rem .45rem;"
    "font-size:.75rem;font-weight:700;background:#e9edf1;color:#34485b}"
    ".origin-badge--vendored{background:#e6eefc;color:#1f3f7a}"
    ".origin-badge--generated{background:#efe8fb;color:#4b2a7f}"
    ".origin-badge--unknown{background:#f3efe2;color:#5c4a12}"
    ".origin-reason{display:block;font-size:.78rem;color:#55606b}"
)


def row_origin(row: Mapping[str, Any]) -> str | None:
    """The row's origin label, or None for rows written before origins were recorded."""
    value = row.get("origin")
    return value if value in CODE_ORIGINS else None


def origin_label(origin: str | None) -> str:
    return CODE_ORIGIN_LABELS.get(origin or "", "Origin not recorded")


def origin_badge_html(
    origin: str | None, reason: object, escape: Callable[[object], str], *, show_team: bool = True
) -> str:
    """A badge plus the classifier's reason; team code gets a plain label (or nothing)."""
    if origin is None:
        return ""
    if origin == "team" and not show_team:
        return ""
    reason_text = str(reason) if isinstance(reason, str) and reason else ""
    return (
        f'<span class="origin-badge origin-badge--{escape(origin)}" '
        f'title="{escape(reason_text)}">{escape(origin_label(origin))}</span>'
        + (
            f'<span class="origin-reason">{escape(reason_text)}</span>'
            if reason_text and origin != "team"
            else ""
        )
    )


def origin_text(origin: str | None, reason: object) -> str:
    """Plain text for Markdown: ``Vendored (Conventional third-party dependency directory.)``."""
    if origin is None:
        return "Not recorded"
    if origin == "team" or not isinstance(reason, str) or not reason:
        return origin_label(origin)
    return f"{origin_label(origin)} ({reason})"


def origin_count_text(counts: object) -> str:
    """``3 team code, 2 vendored, 0 generated, 0 unknown origin``; empty when absent."""
    if not isinstance(counts, Mapping):
        return ""
    return ", ".join(
        f"{int(counts.get(origin) or 0):,} {origin_label(origin).lower()}"
        for origin in CODE_ORIGINS
    )
