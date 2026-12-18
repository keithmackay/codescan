import json
import subprocess
from datetime import UTC, datetime

import pytest

from codespyglass.insights.hosted import (
    HostedError,
    collect_hosted_activity,
    github_slug,
    summarize_issues,
    summarize_pull_requests,
)

NOW = datetime(2026, 6, 1, tzinfo=UTC)


def _repo(tmp_path, remote):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    if remote:
        subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", remote], check=True)
    return tmp_path


def _pull(created, merged=None, *, author="ann", merged_by="ann", reviews=(), size=10, bot=False):
    return {
        "createdAt": created,
        "mergedAt": merged,
        "closedAt": merged,
        "state": "MERGED" if merged else "OPEN",
        "additions": size,
        "deletions": 0,
        "author": {"__typename": "Bot" if bot else "User", "login": author},
        "mergedBy": {"login": merged_by} if merged else None,
        "closingIssuesReferences": {"totalCount": 0},
        "reviews": {"nodes": list(reviews)},
    }


def test_pull_request_review_and_cycle_metrics_use_independent_reviewers_only():
    review = {
        "submittedAt": "2026-05-01T02:00:00Z",
        "state": "APPROVED",
        "author": {"login": "Bob"},
    }
    own = {"submittedAt": "2026-05-01T01:00:00Z", "state": "COMMENTED", "author": {"login": "ann"}}
    summary = summarize_pull_requests(
        [
            _pull("2026-05-01T00:00:00Z", "2026-05-01T04:00:00Z", reviews=[own, review]),
            _pull("2026-05-02T00:00:00Z", "2026-05-02T02:00:00Z", reviews=[own], size=2000),
            _pull("2026-04-01T00:00:00Z"),
            _pull("2026-05-03T00:00:00Z", "2026-05-03T01:00:00Z", author="dependabot", bot=True),
            {"createdAt": "not a date"},
            {},
        ],
        NOW,
    )  # fmt: skip

    assert summary["merged"] == 3 and summary["open"] == 1 and summary["bot_authored"] == 1
    assert summary["cycle_time_hours"] == {"count": 2, "median": 3.0, "p90": 4.0}
    assert summary["time_to_first_review_hours"]["median"] == 2.0
    # The bot pull request is counted but excluded from human review and size shares.
    assert summary["independent_review_share"] == 0.5
    assert summary["self_merged_without_review_share"] == 0.5
    assert summary["over_1000_lines_share"] == 0.5
    assert summary["open_over_30_days"] == 1


def test_issue_backlog_kinds_and_staleness():
    summary = summarize_issues(
        [
            {"createdAt": "2026-05-01T00:00:00Z", "closedAt": "2026-05-03T00:00:00Z",
             "labels": {"nodes": [{"name": "Bug"}]}},
            {"createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-02T00:00:00Z",
             "comments": {"totalCount": 0}, "labels": {"nodes": [{"name": "enhancement"}]}},
            {"createdAt": "2026-05-20T00:00:00Z", "updatedAt": "2026-05-21T00:00:00Z"},
            {"labels": "malformed"},
        ],
        NOW,
    )  # fmt: skip

    assert summary["total"] == 3 and summary["open"] == 2
    assert summary["resolution_days"]["median"] == 2.0
    assert summary["open_stale_share"] == 0.5
    assert summary["open_without_reply_share"] == 0.5
    assert summary["by_kind"] == {"bug": 1, "feature": 1, "unlabeled": 1}


def test_collection_is_opt_in_and_makes_no_request_when_not_enabled(tmp_path):
    def transport(*_args):
        raise AssertionError("no request may be made without an explicit opt-in")

    report = collect_hosted_activity(
        _repo(tmp_path, "git@github.com:owner/repo.git"), ["."], enabled=False, transport=transport
    )

    assert report["status"] == "not_requested"
    assert report["repositories"] == []
    assert "no hosting service was contacted" in report["data_transfer"]


def test_completed_collection_stores_aggregates_without_logins_or_token(tmp_path):
    calls = []

    def transport(query, variables, token):
        calls.append((variables["owner"], variables["name"], token))
        connection = "pullRequests" if "pullRequests" in query else "issues"
        nodes = [_pull("2026-05-01T00:00:00Z", "2026-05-01T04:00:00Z", author="secret-login")]
        return {"data": {"repository": {connection: {
            "nodes": nodes if connection == "pullRequests" else [],
            "pageInfo": {"hasNextPage": False},
        }}}}  # fmt: skip

    report = collect_hosted_activity(
        _repo(tmp_path, "https://github.com/owner/repo.git"),
        ["."], enabled=True, token="tok-123", transport=transport, now=NOW,
    )  # fmt: skip

    assert calls == [("owner", "repo", "tok-123")] * 2
    assert report["status"] == "completed"
    assert report["repositories"][0]["pull_requests"]["merged"] == 1
    text = json.dumps(report)
    assert "secret-login" not in text and "tok-123" not in text


@pytest.mark.parametrize(
    ("remote", "reason"),
    [
        ("https://org@dev.azure.com/org/project/_git/repo", "Not requested; add --hosted azure"),
        ("https://gitlab.com/owner/repo.git", "not implemented for gitlab"),
        (None, "No remote is configured"),
    ],
)
def test_non_github_or_missing_remote_is_reported_unavailable(tmp_path, remote, reason):
    report = collect_hosted_activity(_repo(tmp_path, remote), ["."], enabled=True, token="t")

    assert report["status"] == "unavailable"
    assert reason in report["repositories"][0]["reason"]


def test_provider_failure_and_unexpected_shape_are_sanitized(tmp_path):
    repo = _repo(tmp_path, "git@github.com:owner/repo.git")

    def failing(*_args):
        raise HostedError("GitHub API request failed with HTTP 500.")

    failed = collect_hosted_activity(repo, ["."], enabled=True, token="t", transport=failing)
    odd = collect_hosted_activity(
        repo, ["."], enabled=True, token="t", transport=lambda *_: {"errors": [{"message": "x"}]}
    )

    assert failed["repositories"][0]["reason"] == "GitHub API request failed with HTTP 500."
    assert odd["repositories"][0]["status"] == "unavailable"
    assert "not found or is not accessible" in odd["repositories"][0]["reason"]


def test_missing_token_is_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr("codespyglass.insights.hosted.resolve_github_token", lambda: None)
    report = collect_hosted_activity(
        _repo(tmp_path, "git@github.com:owner/repo.git"), ["."], enabled=True
    )

    assert "No GitHub token" in report["repositories"][0]["reason"]


@pytest.mark.parametrize(
    ("remote", "expected"),
    [
        ("git@github.com:owner/repo.git", ("owner", "repo")),
        ("https://user@github.com/owner/re.po", ("owner", "re.po")),
        ("https://github.com.evil.example/owner/repo", None),
        ("https://gitlab.com/owner/repo.git", None),
        ("git@github.com:owner/repo/extra", None),
    ],
)
def test_github_slug_accepts_only_explicit_github_remotes(remote, expected):
    assert github_slug(remote) == expected
