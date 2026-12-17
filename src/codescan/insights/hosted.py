"""Opt-in pull-request and issue flow metrics from the repository's hosting service.

GitHub and Azure DevOps Services are collected, each only when the user selects
it. GitHub receives the owner/repository name and a read token at
api.github.com; Azure DevOps receives the organization, project and repository
names, pull-request ids, a work-item query and a credential at dev.azure.com.
Titles, bodies, branch names and account names are not requested where
avoidable and are never written to output: account ids are compared in memory
to detect independent review, then discarded.
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from typing import Any

from codescan.env_file import credential
from codescan.insights.thresholds import Thresholds, default_thresholds
from codescan.integrations.azure_devops_git import API_VERSION as AZURE_API_VERSION
from codescan.integrations.azure_token import azure_devops_token
from codescan.repository_activity import _git

CONTRACT_VERSION = "1.0"
GRAPHQL_URL = "https://api.github.com/graphql"
TIMEOUT_SECONDS = 30
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_PAGES = 20
PAGE_SIZE = 50
PROVIDERS = ("github", "azure-devops")

AZURE_API = "https://dev.azure.com"
# Azure CLI resource id for Azure DevOps, documented in "Use Microsoft Entra tokens".
AZURE_DEVOPS_RESOURCE = "499b84ac-1321-427f-aa17-267ca6975798"
AZURE_PAGE_SIZE = 100
AZURE_MAX_PAGES = 10
AZURE_MAX_WORK_ITEMS = 1000
AZURE_BATCH_SIZE = 200
DEFAULT_REVIEW_THREAD_LIMIT = 50

_REMOTE = re.compile(
    r"^(?:https://(?:[^@/]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)"
    r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
_AZURE_SEGMENT = r"[^/?#\s@:]+"
_AZURE_REMOTES = (
    re.compile(
        rf"^https://(?:[^@/\s]+@)?dev\.azure\.com/(?P<org>{_AZURE_SEGMENT})/"
        rf"(?P<project>{_AZURE_SEGMENT})/_git/(?P<repo>{_AZURE_SEGMENT})/?$"
    ),
    re.compile(
        r"^https://(?:[^@/\s]+@)?(?P<org>[A-Za-z0-9][A-Za-z0-9-]*)\.visualstudio\.com/"
        rf"(?:DefaultCollection/)?(?P<project>{_AZURE_SEGMENT})/_git/"
        rf"(?P<repo>{_AZURE_SEGMENT})/?$"
    ),
    re.compile(
        rf"^git@ssh\.dev\.azure\.com:v3/(?P<org>{_AZURE_SEGMENT})/"
        rf"(?P<project>{_AZURE_SEGMENT})/(?P<repo>{_AZURE_SEGMENT})/?$"
    ),
)
_AZURE_FRACTION = re.compile(r"(\.\d{6})\d+")
_AZURE_THROTTLED = "_codescan_retry_after"
_AZURE_PULL_STATES = {"active": "OPEN", "completed": "MERGED", "abandoned": "CLOSED"}
_AZURE_BUG_TYPES = frozenset({"bug"})
_AZURE_FEATURE_TYPES = frozenset(
    {"user story", "product backlog item", "requirement", "feature", "epic"}
)
# Test-management and review-request types are not backlog work; names that a
# project does not use simply match nothing.
_AZURE_EXCLUDED_TYPES = (
    "Test Plan",
    "Test Suite",
    "Test Case",
    "Shared Steps",
    "Shared Parameter",
    "Code Review Request",
    "Code Review Response",
    "Feedback Request",
    "Feedback Response",
)
_AZURE_WORK_ITEM_FIELDS = (
    "System.Id",
    "System.WorkItemType",
    "System.CreatedDate",
    "System.ChangedDate",
    "Microsoft.VSTS.Common.ClosedDate",
    "System.CommentCount",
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
# (method, url, JSON body or None, Authorization header value) -> decoded JSON object.
AzureTransport = Callable[[str, str, Mapping[str, Any] | None, str], Mapping[str, Any]]


# Reason prefixes that mean Azure DevOps refused the credential itself.
AZURE_CREDENTIAL_REJECTED = (
    "Azure DevOps denied access",
    "Azure DevOps returned a non-JSON response",
)


class HostedError(Exception):
    """A sanitized, user-presentable collection failure."""


class HostedRateLimited(HostedError):
    """The service throttled the request; collection stops instead of waiting."""


def github_slug(remote_url: str) -> tuple[str, str] | None:
    """Return (owner, repository) only for an explicit github.com remote."""
    match = _REMOTE.match(remote_url.strip())
    return (match.group(1), match.group(2)) if match else None


def azure_devops_target(remote_url: str) -> tuple[str, str, str] | None:
    """Return (organization, project, repository) for an Azure DevOps Services remote.

    Accepts https://[user@]dev.azure.com/ORG/PROJECT/_git/REPO, the legacy
    https://ORG.visualstudio.com/[DefaultCollection/]PROJECT/_git/REPO and
    git@ssh.dev.azure.com:v3/ORG/PROJECT/REPO. On-premises servers are rejected.
    """
    text = remote_url.strip()
    for pattern in _AZURE_REMOTES:
        match = pattern.match(text)
        if match is None:
            continue
        parts = tuple(
            urllib.parse.unquote(match.group(name)) for name in ("org", "project", "repo")
        )
        if all(part.strip() and part.isprintable() and "/" not in part for part in parts):
            return parts[0], parts[1], parts[2]
    return None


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
        value = credential(name)
        if value:
            return value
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


def azure_basic_authorization(token: str) -> str:
    """Personal access tokens go in Basic auth with an empty user name."""
    return "Basic " + base64.b64encode(f":{token}".encode()).decode("ascii")


def resolve_azure_authorization() -> str | None:
    """Prefer ADO_TOKEN (a personal access token), then the signed-in Azure CLI."""
    token = azure_devops_token()
    if token:
        return azure_basic_authorization(token)
    return azure_cli_authorization()


def azure_cli_authorization() -> str | None:
    """A bearer token from the signed-in Azure CLI, or None."""
    executable = shutil.which("az")
    if not executable:
        return None
    try:
        completed = subprocess.run(
            [executable, "account", "get-access-token", "--resource", AZURE_DEVOPS_RESOURCE,
             "--query", "accessToken", "-o", "tsv"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    token = completed.stdout.strip() if completed.returncode == 0 else ""
    return f"Bearer {token}" if token else None


def _azure_request(
    method: str, url: str, body: Mapping[str, Any] | None, authorization: str
) -> Mapping[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={
            "Accept": "application/json",
            "Authorization": authorization,
            "Content-Type": "application/json",
            "User-Agent": "CodeScan",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            throttled = response.headers.get("Retry-After") is not None
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise HostedRateLimited("Azure DevOps rate limit was reached.") from None
        if exc.code in {401, 403}:
            raise HostedError(
                "Azure DevOps denied access; check the credential's Code (Read) and "
                "Work Items (Read) scopes."
            ) from None
        if exc.code == 404:
            raise HostedError(
                "Azure DevOps project or repository was not found or is not accessible."
            ) from None
        raise HostedError(f"Azure DevOps API request failed with HTTP {exc.code}.") from None
    except (OSError, TimeoutError):
        raise HostedError("Azure DevOps API request failed or timed out.") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise HostedError("Azure DevOps response exceeded the configured size limit.")
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        # An expired or invalid token commonly yields an HTML sign-in page.
        raise HostedError(
            "Azure DevOps returned a non-JSON response; the credential may be invalid or expired."
        ) from None
    if not isinstance(payload, dict):
        raise HostedError("Azure DevOps returned an unexpected response shape.")
    # Retry-After on a successful response asks the client to slow down.
    return {**payload, _AZURE_THROTTLED: True} if throttled else payload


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


def _azure_time(value: object) -> str | None:
    """Azure DevOps sends up to seven fractional digits; keep the six datetime accepts."""
    return _AZURE_FRACTION.sub(r"\1", value) if isinstance(value, str) else None


def _azure_id(value: object) -> str | None:
    identifier = value.get("id") if isinstance(value, dict) else None
    return identifier.casefold() if isinstance(identifier, str) and identifier else None


def normalize_azure_pull_request(row: Mapping[str, Any]) -> dict[str, Any]:
    """Map an Azure DevOps pull request onto the node shape `summarize_pull_requests` reads.

    Line counts and linked issues are left out, so those metrics stay empty rather than
    zero. Reviews come from individual reviewers' non-zero votes; group reviewers are
    skipped because a member's vote is rolled up into the group's vote.
    """
    status = row.get("status")
    closed = _azure_time(row.get("closedDate"))
    reviewers = row.get("reviewers")
    reviews = [
        {
            "state": "APPROVED" if reviewer["vote"] > 0 else "CHANGES_REQUESTED",
            "author": {"login": _azure_id(reviewer)},
        }
        for reviewer in (reviewers if isinstance(reviewers, list) else [])
        if isinstance(reviewer, dict)
        and not reviewer.get("isContainer")
        and isinstance(reviewer.get("vote"), int)
        and reviewer["vote"] != 0
    ]
    return {
        "createdAt": _azure_time(row.get("creationDate")),
        "mergedAt": closed if status == "completed" else None,
        "closedAt": closed if status in {"completed", "abandoned"} else None,
        "state": _AZURE_PULL_STATES.get(str(status), "UNKNOWN"),
        "isDraft": row.get("isDraft") is True,
        "author": {"login": _azure_id(row.get("createdBy"))},
        "mergedBy": {"login": _azure_id(row.get("closedBy"))} if status == "completed" else None,
        "reviews": {"nodes": reviews},
    }


def normalize_azure_work_item(row: Mapping[str, Any]) -> dict[str, Any]:
    """Map a work item onto the issue node shape; its type becomes a synthetic kind label."""
    fields = row.get("fields")
    values: Mapping[str, Any] = fields if isinstance(fields, dict) else {}
    type_name = values.get("System.WorkItemType")
    labels: list[dict[str, str]] = []
    if isinstance(type_name, str) and type_name.strip():
        folded = type_name.strip().casefold()
        kind = (
            "bug"
            if folded in _AZURE_BUG_TYPES
            else "feature"
            if folded in _AZURE_FEATURE_TYPES
            else "other"
        )
        labels.append({"name": kind})
    comments = values.get("System.CommentCount")
    return {
        "createdAt": _azure_time(values.get("System.CreatedDate")),
        "closedAt": _azure_time(values.get("Microsoft.VSTS.Common.ClosedDate")),
        "updatedAt": _azure_time(values.get("System.ChangedDate")),
        "comments": {"totalCount": comments} if isinstance(comments, int) else None,
        "labels": {"nodes": labels},
    }


def _azure_repository_url(base: str, repository: str) -> str:
    return f"{base}/git/repositories/{urllib.parse.quote(repository, safe='')}"


def _azure_pull_requests(
    base: str, repository: str, authorization: str, transport: AzureTransport
) -> tuple[list[Mapping[str, Any]], str | None]:
    """Page through pull requests of every status; returns the rows and a partial note."""
    url = f"{_azure_repository_url(base, repository)}/pullrequests"
    rows: list[Mapping[str, Any]] = []
    for page in range(AZURE_MAX_PAGES):
        query = urllib.parse.urlencode(
            {
                "searchCriteria.status": "all",
                "$top": AZURE_PAGE_SIZE,
                "$skip": page * AZURE_PAGE_SIZE,
                "api-version": AZURE_API_VERSION,
            }
        )
        try:
            payload = transport("GET", f"{url}?{query}", None, authorization)
        except HostedRateLimited:
            if not rows:
                raise
            return rows, (
                "Azure DevOps rate limit was reached; only the newest pull requests were collected."
            )
        value = payload.get("value")
        if not isinstance(value, list):
            raise HostedError("Azure DevOps returned an unexpected pull-request response.")
        rows.extend(row for row in value if isinstance(row, dict))
        if len(value) < AZURE_PAGE_SIZE:
            return rows, None
        if payload.get(_AZURE_THROTTLED):
            return rows, (
                "Azure DevOps asked CodeScan to slow down; only the newest pull "
                "requests were collected."
            )
    return rows, "Only the newest pull requests were collected."


def _azure_first_reviews(
    base: str,
    repository: str,
    pulls: Sequence[tuple[int, Mapping[str, Any]]],
    authorization: str,
    transport: AzureTransport,
    limit: int,
) -> tuple[list[float], int, str | None]:
    """Hours to the first non-author text comment, for the newest `limit` merged pulls.

    Returns the waits, how many pull requests had their threads read, and a partial note.
    """
    floor = datetime.min.replace(tzinfo=UTC)
    merged = sorted(
        (pair for pair in pulls if pair[1].get("mergedAt")),
        key=lambda pair: _time(pair[1]["mergedAt"]) or floor,
        reverse=True,
    )
    url = f"{_azure_repository_url(base, repository)}/pullRequests"
    query = urllib.parse.urlencode({"api-version": AZURE_API_VERSION})
    fewer = "Time to first review covers fewer pull requests than the thread limit."
    waits: list[float] = []
    sampled = 0
    for identifier, node in merged[:limit]:
        try:
            payload = transport("GET", f"{url}/{identifier}/threads?{query}", None, authorization)
        except HostedRateLimited:
            return waits, sampled, f"Azure DevOps rate limit was reached. {fewer}"
        except HostedError as error:
            return waits, sampled, f"Review threads could not be read: {error}"
        sampled += 1
        author = _login(node.get("author"))
        created, merged_at = _time(node.get("createdAt")), _time(node.get("mergedAt"))
        threads = payload.get("value")
        stamps = [
            _time(_azure_time(comment.get("publishedDate")))
            for thread in (threads if isinstance(threads, list) else [])
            if isinstance(thread, dict) and isinstance(thread.get("comments"), list)
            for comment in thread["comments"]
            if isinstance(comment, dict)
            and comment.get("commentType") == "text"
            and _azure_id(comment.get("author")) not in {None, author}
        ]
        before_merge = [
            stamp
            for stamp in stamps
            if stamp is not None and merged_at is not None and stamp <= merged_at
        ]
        wait = _hours(created, min(before_merge)) if before_merge else None
        if wait is not None:
            waits.append(wait)
        if payload.get(_AZURE_THROTTLED):
            return waits, sampled, f"Azure DevOps asked CodeScan to slow down. {fewer}"
    if len(merged) > limit:
        cap = f"Time to first review was measured on the newest {limit} of {len(merged)} merged "
        return waits, sampled, cap + "pull requests."
    return waits, sampled, None


def _azure_work_items(
    base: str, project: str, authorization: str, transport: AzureTransport
) -> tuple[list[dict[str, Any]], str | None]:
    """Newest work items of the project via WIQL ids and batched field reads."""
    excluded = ", ".join("'" + name.replace("'", "''") + "'" for name in _AZURE_EXCLUDED_TYPES)
    wiql = (
        "SELECT [System.Id] FROM WorkItems WHERE [System.TeamProject] = '"
        + project.replace("'", "''")
        + "' AND [System.State] <> 'Removed' AND [System.WorkItemType] NOT IN ("
        + excluded
        + ") ORDER BY [System.CreatedDate] DESC"
    )
    query = urllib.parse.urlencode({"$top": AZURE_MAX_WORK_ITEMS, "api-version": AZURE_API_VERSION})
    payload = transport("POST", f"{base}/wit/wiql?{query}", {"query": wiql}, authorization)
    refs = payload.get("workItems")
    if not isinstance(refs, list):
        raise HostedError("Azure DevOps returned an unexpected work-item query response.")
    ids = [ref["id"] for ref in refs if isinstance(ref, dict) and isinstance(ref.get("id"), int)]
    note = (
        "Only the newest work items were collected." if len(refs) >= AZURE_MAX_WORK_ITEMS else None
    )
    throttled = bool(payload.get(_AZURE_THROTTLED))
    nodes: list[dict[str, Any]] = []
    batch_url = f"{base}/wit/workitemsbatch?" + urllib.parse.urlencode(
        {"api-version": AZURE_API_VERSION}
    )
    for start in range(0, len(ids), AZURE_BATCH_SIZE):
        if throttled:
            return (
                nodes,
                "Azure DevOps asked CodeScan to slow down; only some work items were read.",
            )
        body = {
            "ids": ids[start : start + AZURE_BATCH_SIZE],
            "fields": list(_AZURE_WORK_ITEM_FIELDS),
            "errorPolicy": "omit",
        }
        try:
            batch = transport("POST", batch_url, body, authorization)
        except HostedRateLimited:
            if not nodes:
                raise
            return nodes, "Azure DevOps rate limit was reached; only some work items were read."
        value = batch.get("value")
        if not isinstance(value, list):
            raise HostedError("Azure DevOps returned an unexpected work-item response.")
        nodes.extend(normalize_azure_work_item(row) for row in value if isinstance(row, dict))
        throttled = bool(batch.get(_AZURE_THROTTLED))
    return nodes, note


_AZURE_SIZE_UNAVAILABLE = "N/A - ADO does not report lines changed per PR."
_AZURE_PULL_BASIS = (
    "Completed pull requests count as merged and abandoned ones as closed without merge. "
    "Independent review means a non-zero vote from an individual reviewer other than the "
    "author; group votes are excluded because they roll up member votes. Self-merged means "
    "the account that completed the pull request is its author and no independent vote "
    "exists. Bot authorship is not detected."
)
_AZURE_ISSUE_BASIS = (
    "Work items stand in for issues and cover the whole Azure DevOps project. Kinds come from "
    "the work-item type: Bug is a bug; User Story, Product Backlog Item, Requirement, Feature "
    "and Epic are features; other types are other. Test-management and review-request types "
    "are excluded. Closed means the Closed Date field is set. Stale means open with no change "
    "for more than {stale_days} days."
)


def _collect_azure(
    target: tuple[str, str, str],
    authorization: str,
    transport: AzureTransport,
    now: datetime,
    thresholds: Thresholds | None,
    review_limit: int,
    work_item_cache: dict[tuple[str, str], tuple[list[dict[str, Any]], str | None] | HostedError],
) -> dict[str, Any]:
    """One Azure DevOps repository; raises HostedError when no pull requests could be read."""
    organization, project, repository = target
    base = (
        f"{AZURE_API}/{urllib.parse.quote(organization, safe='')}/"
        f"{urllib.parse.quote(project, safe='')}/_apis"
    )
    rows, pull_note = _azure_pull_requests(base, repository, authorization, transport)
    notes = [pull_note] if pull_note else []
    pairs = [
        (row["pullRequestId"], normalize_azure_pull_request(row))
        for row in rows
        if isinstance(row.get("pullRequestId"), int)
    ]
    pulls = summarize_pull_requests([node for _, node in pairs], now, thresholds)
    unavailable = {
        "merged_size_lines": _AZURE_SIZE_UNAVAILABLE,
        "over_1000_lines_share": _AZURE_SIZE_UNAVAILABLE,
        "linked_issue_share": "Linked work items per pull request are not collected.",
        "bot_authored": "Azure DevOps does not mark bot accounts.",
    }
    pulls.update(
        merged_size_lines=None, over_1000_lines_share=None, linked_issue_share=None,
        bot_authored=None, basis=_AZURE_PULL_BASIS,
    )  # fmt: skip
    if review_limit > 0:
        waits, sampled, review_note = _azure_first_reviews(
            base, repository, pairs, authorization, transport, review_limit
        )
        pulls["time_to_first_review_hours"] = _stats(waits)
        pulls["time_to_first_review_basis"] = (
            "Heuristic and partial: the earliest text comment by someone other than the author "
            f"before completion, read from the comment threads of {sampled} of the newest merged "
            f"pull requests (limit {review_limit}). Votes carry no timestamp, so a review "
            "without a comment is not seen."
        )
        notes.extend([review_note] if review_note else [])
    else:
        pulls["time_to_first_review_hours"] = None
        unavailable["time_to_first_review_hours"] = "Skipped: review-thread lookups were set to 0."
    pulls["unavailable"] = unavailable
    entry: dict[str, Any] = {"pull_requests": pulls}
    key = (organization.casefold(), project.casefold())
    if key not in work_item_cache:
        try:
            work_item_cache[key] = _azure_work_items(base, project, authorization, transport)
        except HostedError as error:
            work_item_cache[key] = error
    cached = work_item_cache[key]
    if isinstance(cached, HostedError):
        notes.append(f"Work items: {cached}")
    else:
        nodes, items_note = cached
        issues = summarize_issues(nodes, now, thresholds)
        if not any(isinstance(node.get("comments"), dict) for node in nodes):
            issues["open_without_reply_share"] = None
        stale_days = (thresholds or default_thresholds()).integer("issues.stale_days")
        issues.update(
            basis=_AZURE_ISSUE_BASIS.format(stale_days=stale_days),
            kind_source="work_item_type",
            scope="project",
        )
        entry["issues"] = issues
        notes.extend([items_note] if items_note else [])
    entry.update(status="partial" if notes else "completed", reason=" ".join(notes) or None)
    return entry


def _collect_github(
    slug: tuple[str, str],
    token: str,
    transport: Transport,
    now: datetime,
    thresholds: Thresholds | None,
) -> dict[str, Any]:
    try:
        pulls, pulls_complete = _paged(
            _PULLS_QUERY, "pullRequests", slug[0], slug[1], token, transport
        )
        issues, issues_complete = _paged(
            _ISSUES_QUERY, "issues", slug[0], slug[1], token, transport
        )
    except HostedError as error:
        return {"status": "unavailable", "reason": str(error)}
    complete = pulls_complete and issues_complete
    return {
        "status": "completed" if complete else "partial",
        "reason": None if complete else "Only the newest records were collected.",
        "pull_requests": summarize_pull_requests(pulls, now, thresholds),
        "issues": summarize_issues(issues, now, thresholds),
    }


_TRANSFER = {
    "github": "Sent the owner/repository name and a read token to api.github.com for each "
    "GitHub-hosted repository.",
    "azure-devops": "Sent the organization, project and repository names, pull-request ids, a "
    "work-item query naming the project, and the Azure DevOps credential (ADO_TOKEN or an "
    "Azure CLI access token) to dev.azure.com for each Azure DevOps-hosted repository.",
}


def _azure_limitations(review_limit: int) -> list[str]:
    return [
        (
            "Azure DevOps has no pull-request line counts, so pull-request size and the large "
            "pull-request signal are unavailable rather than zero."
        ),
        (
            "Azure DevOps review metrics use final votes from individual reviewers; votes have no "
            "timestamp, and an auto-completed pull request may record a different completer than "
            "the person who approved the merge."
        ),
        (
            f"Azure DevOps time to first review is a heuristic read from the comment threads of at "
            f"most {review_limit} newest merged pull requests (--hosted-review-threads)."
        ),
        (
            "Azure DevOps work items stand in for issues; they are project-wide, so repositories in "
            "one project share them, and kinds come from the work-item type name."
        ),
        (
            f"Azure DevOps collection reads at most {AZURE_MAX_PAGES * AZURE_PAGE_SIZE} pull "
            f"requests and {AZURE_MAX_WORK_ITEMS} work items, assuming the pull-request list is "
            "returned newest first, which the API reference does not state."
        ),
        (
            "On HTTP 429 or a Retry-After header, Azure DevOps collection stops and reports partial "
            "results instead of waiting."
        ),
        (
            "Azure DevOps Server (on-premises) and legacy vs-ssh.visualstudio.com remotes are not "
            "supported."
        ),
    ]


def collect_hosted_activity(
    root: Path,
    repository_paths: Sequence[str],
    *,
    enabled: bool = False,
    providers: Collection[str] | None = None,
    token: str | None = None,
    azure_token: str | None = None,
    transport: Transport = _post,
    azure_transport: AzureTransport = _azure_request,
    now: datetime | None = None,
    thresholds: Thresholds | None = None,
    review_thread_limit: int = DEFAULT_REVIEW_THREAD_LIMIT,
) -> dict[str, Any]:
    """Collect pull-request and issue flow for each repository on a selected provider.

    `providers` names the services the user opted into. Without it, `enabled=True` keeps
    the original GitHub-only selection. Repositories on other providers are not contacted.
    """
    selected = set(providers) if providers is not None else ({"github"} if enabled else set())
    unknown = selected - set(PROVIDERS)
    if unknown:
        raise ValueError(f"Unknown hosted provider: {', '.join(sorted(unknown))}.")
    moment = now or datetime.now(UTC)
    report: dict[str, Any] = {
        "version": CONTRACT_VERSION,
        "status": "not_requested",
        "providers": [name for name in PROVIDERS if name in selected],
        "repositories": [],
        "data_transfer": "Not requested; no hosting service was contacted.",
        "limitations": [
            (
                "Pull requests and issues are reduced to counts and durations. Titles, bodies, "
                "branch names and account names are not stored."
            ),
            (
                "Review metrics see the hosting service's reviews only; discussion elsewhere is "
                "invisible."
            ),
            f"Collection stops after {MAX_PAGES * PAGE_SIZE} newest records per type.",
        ],
    }
    if not selected:
        return report
    if "azure-devops" in selected:
        report["limitations"].extend(_azure_limitations(review_thread_limit))
    credentials: dict[str, str | None] = {}
    if token:
        credentials["github"] = token
    if azure_token:
        credentials["azure-devops"] = azure_basic_authorization(azure_token)
    contacted: list[str] = []
    work_item_cache: dict[
        tuple[str, str], tuple[list[dict[str, Any]], str | None] | HostedError
    ] = {}
    states: list[str] = []
    for path in repository_paths:
        remote = discover_remote(root, path)
        provider = provider_name(remote)
        entry: dict[str, Any] = {"path": path, "provider": provider}
        slug = github_slug(remote) if remote and provider == "github" else None
        target = azure_devops_target(remote) if remote and provider == "azure-devops" else None
        if provider == "none":
            entry.update(status="unavailable", reason="No remote is configured.")
        elif provider not in PROVIDERS:
            entry.update(
                status="unavailable",
                reason=f"Pull-request and issue collection is not implemented for {provider}.",
            )
        elif provider not in selected:
            entry.update(
                status="unavailable",
                reason=f"Not requested; add --hosted {provider} to collect it.",
            )
        elif slug is None and target is None:
            entry.update(
                status="unavailable",
                reason=f"The {provider} remote address is not in a supported form.",
            )
        elif slug is not None:
            if "github" not in credentials:
                credentials["github"] = resolve_github_token()
            github_token = credentials["github"]
            if not github_token:
                entry.update(
                    status="unavailable",
                    reason="No GitHub token: set GITHUB_TOKEN, save one with codescan "
                    "credentials set GITHUB_TOKEN, or sign in with the GitHub CLI.",
                )
            else:
                contacted.append("github")
                entry.update(_collect_github(slug, github_token, transport, moment, thresholds))
        elif target is not None:
            if "azure-devops" not in credentials:
                credentials["azure-devops"] = resolve_azure_authorization()
            authorization = credentials["azure-devops"]
            if not authorization:
                entry.update(
                    status="unavailable",
                    reason="No Azure DevOps credential: set ADO_TOKEN to a personal access "
                    "token with Code (Read) and Work Items (Read), save one with "
                    "codescan credentials set ADO_TOKEN, or sign in with the Azure CLI.",
                )
            else:
                contacted.append("azure-devops")
                try:
                    entry.update(
                        _collect_azure(
                            target, authorization, azure_transport, moment, thresholds,
                            review_thread_limit, work_item_cache,
                        )
                    )  # fmt: skip
                except HostedError as error:
                    entry.update(status="unavailable", reason=str(error))
        states.append(entry["status"])
        report["repositories"].append(entry)
    report["data_transfer"] = (
        " ".join(_TRANSFER[name] for name in PROVIDERS if name in contacted)
        + " No source code was sent."
        if contacted
        else "Requested, but no hosting service was contacted; see each repository's reason."
    )
    if not states or all(state == "unavailable" for state in states):
        report["status"] = "unavailable"
    elif all(state == "completed" for state in states):
        report["status"] = "completed"
    else:
        report["status"] = "partial"
    return report
