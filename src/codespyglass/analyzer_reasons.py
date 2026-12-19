"""Turn per-item partial/skipped reasons into one specific analyzer status message.

An analyzer that reports ``partial`` or ``skipped`` must say which limit or condition
caused it, with counts, so a reader can judge whether the gap matters and what to
change. These helpers group the reasons already recorded on each item (a repository,
a file) instead of replacing them with a generic summary.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

MAX_REASONS = 3


def grouped_reasons(reasons: Iterable[str | None], *, limit: int = MAX_REASONS) -> str:
    """Most frequent distinct reasons first, each with its count; the rest are counted."""
    counts = Counter(reason.strip() for reason in reasons if reason and reason.strip())
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    shown = [f"{reason.rstrip('.')} ({count})" for reason, count in ranked[:limit]]
    hidden = len(ranked) - len(shown)
    return "; ".join(shown) + (f"; {hidden} other reason(s)" if hidden > 0 else "")


def record_reasons(
    records: Iterable[tuple[str, str, str | None]], *, noun: str, limit: int = MAX_REASONS
) -> str:
    """``path: reason`` for each record that is not completed, e.g. per repository."""
    incomplete = [
        (path, status, reason) for path, status, reason in records if status != "completed"
    ]
    if not incomplete:
        return ""
    parts = [
        f"{noun} {path} {status}: {(reason or 'no reason was recorded').rstrip('.')}"
        for path, status, reason in incomplete[:limit]
    ]
    hidden = len(incomplete) - len(parts)
    return (
        "; ".join(parts) + (f"; {hidden} more {noun} record(s) incomplete" if hidden else "") + "."
    )
