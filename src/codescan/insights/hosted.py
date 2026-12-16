"""Opt-in pull-request and issue flow metrics from the repository's hosting service.

Only GitHub is collected. The request sends the owner/repository name and a
read token to api.github.com. Titles, bodies, branch names and logins are not
requested where avoidable and are never written to output: logins are compared
in memory to detect independent review, then discarded.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from typing import Any

from codescan.insights.thresholds import Thresholds, default_thresholds
from codescan.repository_activity import _git

CONTRACT_VERSION = "1.0"
GRAPHQL_URL = "https://api.github.com/graphql"
TIMEOUT_SECONDS = 30
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_PAGES = 20
PAGE_SIZE = 50

_REMOTE = re.compile(
    r"^(?:https://(?:[^@/]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)"
    r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
_BUG_LABEL = re.compile(r"bug|defect|regression|incident|crash", re.IGNORECASE)
_FEATURE_LABEL = re.compile(r"feature|enhancement|story|improvement", re.IGNORECASE)

_PULLS_QUERY = """
query($owner:String!,$name:String!,$cursor:String){repository(owner:$owner,name:$name){
pullRequests(first:__PAGE__,after:$cursor,orderBy:{field:CREATED_AT,direction:DESC}){
pageInfo{hasNextPage endCursor}
nodes{createdAt mergedAt closedAt state isDraft additions deletions changedFiles
author{__typename login} mergedBy{login}
closingIssuesReferences{totalCount}
reviews(first:30){nodes{submittedAt state author{login}}}}}}}
""".replace("__PAGE__", str(PAGE_SIZE))
_ISSUES_QUERY = """
query($owner:String!,$name:String!,$cursor:String){repository(owner:$owner,name:$name){
issues(first:__PAGE__,after:$cursor,orderBy:{field:CREATED_AT,direction:DESC}){
pageInfo{hasNextPage endCursor}
nodes{createdAt closedAt updatedAt state comments{totalCount}
labels(first:10){nodes{name}}}}}}
""".replace("__PAGE__", str(PAGE_SIZE))

Transport = Callable[[str, Mapping[str, Any], str], Mapping[str, Any]]


class HostedError(Exception):
    """A sanitized, user-presentable collection failure."""


def github_slug(remote_url: str) -> tuple[str, str] | None:
    """Return (owner, repository) only for an explicit github.com remote."""
    match = _REMOTE.match(remote_url.strip())
    return (match.group(1), match.group(2)) if match else None


def discover_remote(root: Path, path: str) -> str | None:
    result = _git(
        root if path == "." else root / path,
        "config",
        "--get",
        "remote.origin.url",
        timeout=10.0,
        max_output_bytes=4096,
    )
    return result.stdout.strip() or None if result.returncode == 0 else None


def provider_name(remote_url: str | None) -> str:
    if not remote_url:
        return "none"
    for marker, name in (
        ("github.com", "github"),
        ("dev.azure.com", "azure-devops"),
        ("visualstudio.com", "azure-devops"),
        ("gitlab", "gitlab"),
        ("bitbucket", "bitbucket"),
    ):
        if marker in remote_url:
            return name
    return "other"


def resolve_github_token() -> str | None:
    """Prefer an explicit environment token, then the signed-in GitHub CLI."""
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    executable = shutil.which("gh")
    if not executable:
        return None
    try:
        completed = subprocess.run(
            [executable, "auth", "token", "--hostname", "github.com"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout.strip() or None if completed.returncode == 0 else None


def _post(query: str, variables: Mapping[str, Any], token: str) -> Mapping[str, Any]:
    request = urllib.request.Request(
        GRAPHQL_URL,
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "CodeScan",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403}:
            raise HostedError("GitHub denied access; check the token's read permissions.") from None
        raise HostedError(f"GitHub API request failed with HTTP {exc.code}.") from None
    except (OSError, TimeoutError):
        raise HostedError("GitHub API request failed or timed out.") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise HostedError("GitHub response exceeded the configured size limit.")
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HostedError("GitHub returned invalid JSON.") from None
    if not isinstance(payload, dict):
        raise HostedError("GitHub returned an unexpected response shape.")
    return payload


def _paged(
    query: str, connection: str, owner: str, name: str, token: str, transport: Transport
) -> tuple[list[Mapping[str, Any]], bool]:
    nodes: list[Mapping[str, Any]] = []
    cursor: str | None = None
    for _ in range(MAX_PAGES):
        payload = transport(query, {"owner": owner, "name": name, "cursor": cursor}, token)
        data = payload.get("data")
        repository = data.get("repository") if isinstance(data, dict) else None
        block = repository.get(connection) if isinstance(repository, dict) else None
        if not isinstance(block, dict) or not isinstance(block.get("nodes"), list):
            raise HostedError("GitHub repository was not found or is not accessible.")
        nodes.extend(node for node in block["nodes"] if isinstance(node, dict))
        page = block.get("pageInfo")
        if not isinstance(page, dict) or not page.get("hasNextPage"):
            return nodes, True
        cursor = page.get("endCursor") if isinstance(page.get("endCursor"), str) else None
        if cursor is None:
            return nodes, True
    return nodes, False


def _time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _login(value: object) -> str | None:
    login = value.get("login") if isinstance(value, dict) else None
    return login.casefold() if isinstance(login, str) else None


def _hours(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None or end < start:
        return None
    return (end - start).total_seconds() / 3600


def _stats(values: Sequence[float], digits: int = 1) -> dict[str, float | int | None]:
    ordered = sorted(values)
    return {
        "count": len(ordered),
        "median": round(median(ordered), digits) if ordered else None,
        "p90": round(ordered[min(len(ordered) - 1, round(0.9 * (len(ordered) - 1)))], digits)
        if ordered
        else None,
    }


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def summarize_pull_requests(
    nodes: Sequence[Mapping[str, Any]], now: datetime, thresholds: Thresholds | None = None
) -> dict[str, Any]:
    """Reduce pull-request records to aggregate flow and review metrics."""
    large_lines = (thresholds or default_thresholds()).integer("pull_requests.large_lines")
    cycle: list[float] = []
    first_review: list[float] = []
    sizes: list[float] = []
    open_ages: list[float] = []
    months: dict[str, Counter[str]] = {}
    merged = closed_unmerged = open_count = bots = 0
    reviewed = self_merged = linked = large = 0
    for node in nodes:
        created = _time(node.get("createdAt"))
        if created is None:
            continue
        author = _login(node.get("author"))
        author_block = node.get("author")
        is_bot = isinstance(author_block, dict) and author_block.get("__typename") == "Bot"
        bots += is_bot
        months.setdefault(created.strftime("%Y-%m"), Counter())["opened"] += 1
        merged_at = _time(node.get("mergedAt"))
        state = node.get("state")
        review_block = node.get("reviews")
        reviews = review_block.get("nodes", []) if isinstance(review_block, dict) else []
        independent = [
            review
            for review in reviews
            if isinstance(review, dict)
            and _login(review.get("author")) not in {None, author}
            and review.get("state") in {"APPROVED", "CHANGES_REQUESTED", "COMMENTED"}
        ]
        if merged_at is not None:
            merged += 1
            months.setdefault(merged_at.strftime("%Y-%m"), Counter())["merged"] += 1
            if is_bot:
                continue
            hours = _hours(created, merged_at)
            if hours is not None:
                cycle.append(hours)
            lines = node.get("additions", 0), node.get("deletions", 0)
            if all(isinstance(value, int) for value in lines):
                size = float(lines[0] + lines[1])
                sizes.append(size)
                large += size > large_lines
            reviewed += bool(independent)
            self_merged += not independent and _login(node.get("mergedBy")) == author
            stamps = [_time(review.get("submittedAt")) for review in independent]
            waits = [_hours(created, stamp) for stamp in stamps if stamp is not None]
            if any(wait is not None for wait in waits):
                first_review.append(min(wait for wait in waits if wait is not None))
            closing = node.get("closingIssuesReferences")
            linked += isinstance(closing, dict) and bool(closing.get("totalCount"))
        elif state == "OPEN":
            open_count += 1
            open_ages.append((now - created).total_seconds() / 86400)
        else:
            closed_unmerged += 1
    human_merged = len(cycle)
    return {
        "total": merged + closed_unmerged + open_count,
        "merged": merged,
        "closed_unmerged": closed_unmerged,
        "open": open_count,
        "bot_authored": bots,
        "cycle_time_hours": _stats(cycle),
        "time_to_first_review_hours": _stats(first_review),
        "merged_size_lines": _stats(sizes, 0),
        # Key name keeps its default-derived wording; the configured line count applies.
        "over_1000_lines_share": _share(large, len(sizes)),
        "large_lines": large_lines,
        "independent_review_share": _share(reviewed, human_merged),
        "self_merged_without_review_share": _share(self_merged, human_merged),
        "linked_issue_share": _share(linked, human_merged),
        "open_age_days": _stats(open_ages),
        "open_over_30_days": sum(age > 30 for age in open_ages),
        "months": [
            {"month": month, "opened": months[month]["opened"], "merged": months[month]["merged"]}
            for month in sorted(months)
        ],
        "basis": "Bot-authored pull requests are counted but excluded from cycle-time, size "
        "and review shares. Independent review means a review by an account other than the "
        "author.",
    }


def summarize_issues(
    nodes: Sequence[Mapping[str, Any]], now: datetime, thresholds: Thresholds | None = None
) -> dict[str, Any]:
    """Reduce issue records to aggregate backlog and resolution metrics."""
    stale_days = (thresholds or default_thresholds()).integer("issues.stale_days")
    resolution: list[float] = []
    open_ages: list[float] = []
    months: dict[str, Counter[str]] = {}
    kinds: Counter[str] = Counter()
    open_kinds: Counter[str] = Counter()
    stale = unanswered = 0
    for node in nodes:
        created = _time(node.get("createdAt"))
        if created is None:
            continue
        closed = _time(node.get("closedAt"))
        label_block = node.get("labels")
        labels = [
            str(label.get("name", ""))
            for label in (label_block.get("nodes", []) if isinstance(label_block, dict) else [])
            if isinstance(label, dict)
        ]
        kind = (
            "bug"
            if any(_BUG_LABEL.search(label) for label in labels)
            else "feature"
            if any(_FEATURE_LABEL.search(label) for label in labels)
            else "other"
            if labels
            else "unlabeled"
        )
        kinds[kind] += 1
        months.setdefault(created.strftime("%Y-%m"), Counter())["opened"] += 1
        if closed is not None:
            months.setdefault(closed.strftime("%Y-%m"), Counter())["closed"] += 1
            days = _hours(created, closed)
            if days is not None:
                resolution.append(days / 24)
            continue
        open_kinds[kind] += 1
        open_ages.append((now - created).total_seconds() / 86400)
        updated = _time(node.get("updatedAt")) or created
        stale += (now - updated).total_seconds() / 86400 > stale_days
        comments = node.get("comments")
        unanswered += isinstance(comments, dict) and comments.get("totalCount") == 0
    total = sum(kinds.values())
    return {
        "total": total,
        "open": len(open_ages),
        "closed": total - len(open_ages),
        "resolution_days": _stats(resolution),
        "open_age_days": _stats(open_ages),
        "open_stale_share": _share(stale, len(open_ages)),
        "open_without_reply_share": _share(unanswered, len(open_ages)),
        "by_kind": dict(sorted(kinds.items())),
        "open_by_kind": dict(sorted(open_kinds.items())),
        "labeled_share": _share(total - kinds["unlabeled"], total),
        "months": [
            {"month": month, "opened": months[month]["opened"], "closed": months[month]["closed"]}
            for month in sorted(months)
        ],
        "basis": f"Stale means open with no update for more than {stale_days} days. Kinds come "
        "from label names matching common bug and feature wording.",
    }


def collect_hosted_activity(
    root: Path,
    repository_paths: Sequence[str],
    *,
    enabled: bool,
    token: str | None = None,
    transport: Transport = _post,
    now: datetime | None = None,
    thresholds: Thresholds | None = None,
) -> dict[str, Any]:
    """Collect pull-request and issue flow for each GitHub-hosted repository."""
    moment = now or datetime.now(UTC)
    report: dict[str, Any] = {
        "version": CONTRACT_VERSION,
        "status": "not_requested",
        "repositories": [],
        "data_transfer": "Not requested; no hosting service was contacted.",
        "limitations": [
            (
                "Pull requests and issues are reduced to counts and durations. Titles, bodies, "
                "branch names and account names are not stored."
            ),
            "Review metrics see GitHub reviews only; discussion elsewhere is invisible.",
            f"Collection stops after {MAX_PAGES * PAGE_SIZE} newest records per type.",
        ],
    }
    if not enabled:
        return report
    report["data_transfer"] = (
        "Sent the owner/repository name and a read token to api.github.com for each "
        "GitHub-hosted repository. No source code was sent."
    )
    token = token or resolve_github_token()
    states: list[str] = []
    for path in repository_paths:
        remote = discover_remote(root, path)
        provider = provider_name(remote)
        entry: dict[str, Any] = {"path": path, "provider": provider}
        slug = github_slug(remote) if remote else None
        if slug is None:
            entry.update(
                status="unavailable",
                reason="No remote is configured."
                if provider == "none"
                else f"Pull-request and issue collection is not implemented for {provider}.",
            )
        elif not token:
            entry.update(
                status="unavailable",
                reason="No GitHub token: set GITHUB_TOKEN or sign in with the GitHub CLI.",
            )
        else:
            try:
                pulls, pulls_complete = _paged(
                    _PULLS_QUERY, "pullRequests", slug[0], slug[1], token, transport
                )
                issues, issues_complete = _paged(
                    _ISSUES_QUERY, "issues", slug[0], slug[1], token, transport
                )
            except HostedError as error:
                entry.update(status="unavailable", reason=str(error))
            else:
                complete = pulls_complete and issues_complete
                entry.update(
                    status="completed" if complete else "partial",
                    reason=None if complete else "Only the newest records were collected.",
                    pull_requests=summarize_pull_requests(pulls, moment, thresholds),
                    issues=summarize_issues(issues, moment, thresholds),
                )
        states.append(entry["status"])
        report["repositories"].append(entry)
    if not states or all(state == "unavailable" for state in states):
        report["status"] = "unavailable"
    elif all(state == "completed" for state in states):
        report["status"] = "completed"
    else:
        report["status"] = "partial"
    return report
