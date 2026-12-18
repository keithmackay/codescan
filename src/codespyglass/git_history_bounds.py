"""Words for the history window a reader covered and the bound that stopped it.

History readers stream ``git log`` newest first and keep every whole commit, so a read
that stops early still covers a valid newest-first window. These helpers name that
window (commit count and dates) and exactly which bound ended the read: the commit
limit, the deadline, or a Git error. The requested time window, when one was given,
is named too, so a reader of the report can compare analyzers that covered different
spans.
"""

from __future__ import annotations

from codespyglass.git_stream import StreamOutcome


def covered_window(commits: int, first: str | None, last: str | None) -> str:
    """``"2,500 commit(s) (2026-09-01 to 2026-12-18)"``."""
    span = f" ({first[:10]} to {last[:10]})" if commits and first and last else ""
    return f"{commits:,} commit(s){span}"


def requested_history(commit_limit: int, since: str | None, until: str | None) -> str:
    text = f"up to {commit_limit:,} commits"
    if since:
        text += f" since {since}"
    if until:
        text += f" until {until}"
    return text


def deadline_label(timeout: float, command_limit: float, total_budget: float) -> str:
    """Name the deadline that applied: the per-command limit or what was left of the total."""
    if timeout < command_limit:
        return f"the {total_budget:g}-second total collection time budget"
    return f"the {command_limit:g}-second Git command time limit"


def stopped_reason(
    outcome: StreamOutcome,
    commits: int,
    first: str | None,
    last: str | None,
    *,
    commit_limit: int,
    deadline: str,
    since: str | None = None,
    until: str | None = None,
) -> str | None:
    """Why a streamed read ended before Git finished, with the window it covered.

    Returns None when Git finished: the commit limit is reported separately by
    :func:`commit_limit_reason`."""
    requested = requested_history(commit_limit, since, until)
    if outcome.timed_out:
        stop = f"{deadline} was reached before the requested history ({requested}) was read"
    elif outcome.reason:
        stop = f"{outcome.reason.rstrip('.')} before the requested history ({requested}) was read"
    elif outcome.returncode not in (0, None):
        category = outcome.category or f"Git exited with status {outcome.returncode}"
        stop = (
            f"Git stopped with an error ({category}) before the requested history "
            f"({requested}) was read"
        )
    else:
        return None
    if not commits:
        return f"No complete commit could be read; {stop}."
    return f"Only the newest {covered_window(commits, first, last)} were read; {stop}."


def commit_limit_reason(
    commits: int,
    first: str | None,
    last: str | None,
    *,
    commit_limit: int,
    since: str | None = None,
    until: str | None = None,
) -> str:
    """The commit-count bound was reached; older history in the window was not read."""
    window = " in the requested window" if since or until else ""
    return (
        f"The {commit_limit:,}-commit limit was reached: the newest "
        f"{covered_window(commits, first, last)} were read and older history{window} was "
        "not; counts cover the observed sample."
    )


def analyzer_window(
    commits: int | None,
    first: str | None,
    last: str | None,
    *,
    commit_limit: int,
    limit_reached: bool = False,
    complete: bool = True,
    subject: str = "History read",
) -> str:
    """One sentence for an analyzer status: the history window it actually covered.

    The git-history, repository-activity and developer-activity analyzers each read
    history on their own, so stating each window lets a reader see when they differ."""
    if commits is None:
        return "No history window was measured."
    text = f"{subject}: {covered_window(commits, first, last)}"
    if limit_reached:
        text += f", stopped at the {commit_limit:,}-commit limit"
    elif not complete:
        text += ", incomplete (see the repository reason)"
    return text + "."
