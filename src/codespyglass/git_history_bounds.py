"""Keep the commits Git fully wrote when a history read stops at its output or time limit.

``git log`` writes newest commits first, so the output written before a limit is a
valid prefix: every commit record followed by the next commit's header is complete.
Readers keep those commits and report the window they actually cover, instead of
discarding the whole history.
"""

from __future__ import annotations

import re
from typing import Literal

Truncation = Literal["output", "timeout"]


def complete_commit_prefix(text: str, header: re.Pattern[str]) -> str:
    """Drop the last commit record, which the limit may have cut short.

    ``header`` matches the start of every commit record. The text before the last
    match holds only records that the following header proves complete."""
    last = None
    for match in header.finditer(text):
        last = match.start()
    return text[:last] if last is not None else ""


def truncated_window_reason(
    kind: Truncation,
    commits: int,
    first: str | None,
    last: str | None,
    *,
    commit_limit: int,
    max_output_bytes: int,
) -> str:
    """Name the window actually read and the limit that stopped the rest."""
    limit = (
        f"the {max_output_bytes / (1024 * 1024):g} MiB Git output limit"
        if kind == "output"
        else "the Git command time limit"
    )
    requested = f"the requested history (up to {commit_limit:,} commits)"
    if not commits:
        return f"No complete commit could be read; {requested} exceeded {limit}."
    span = f" ({first[:10]} to {last[:10]})" if first and last else ""
    return f"Only the newest {commits:,} commit(s){span} were read; {requested} exceeded {limit}."
