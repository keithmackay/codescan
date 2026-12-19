import json
import urllib.error
from datetime import UTC, datetime
from typing import ClassVar

import pytest

from codespyglass.integrations.base import IntegrationConfig
from codespyglass.integrations.gitlab import GitLabAdapter, collect_gitlab


def test_gitlab_adapter_is_opt_in_and_validates_target_and_host():
    result = collect_gitlab("group/project", token=None)
    assert result.status == "skipped"
    assert "GITLAB_TOKEN" in result.message
    assert "read_api" in result.message

    invalid = collect_gitlab("https://gitlab.com/group/project", token="secret")
    assert invalid.status == "failed"
    assert "explicit GitLab project path" in invalid.message

    for host in (
        "http://gitlab.example.com",
        "https://user:secret@gitlab.example.com",
        "https://gitlab.example.com/api",
    ):
        with pytest.raises(ValueError, match="HTTPS origin"):
            GitLabAdapter(host)


def test_gitlab_normalizes_merge_requests_approvals_and_issues(monkeypatch):
    adapter = GitLabAdapter()
    calls = []

    def collect_endpoint(path, token):
        calls.append(path)
        if "/merge_requests?" in path:
            return (
                [
                    {"iid": 1, "state": "merged", "created_at": "2025-12-31T23:00:00Z"},
                    {
                        "iid": 2,
                        "state": "opened",
                        "created_at": "2026-01-01T12:00:00Z",
                        "updated_at": "2026-01-02T00:00:00Z",
                    },
                ],
                "completed",
                None,
            )
        if "/issues?" in path:
            return (
                [{"iid": 7, "state": "opened", "created_at": "2026-01-01T16:00:00Z"}],
                "completed",
                None,
            )
        raise AssertionError(path)

    def collect_object(path, token):
        assert path.endswith("/merge_requests/2/approvals")
        return (
            {
                "approved_by": [
                    {"user": {"username": "reviewer"}, "approved_at": "2026-01-01T18:30:00Z"}
                ]
            },
            "completed",
            None,
        )

    monkeypatch.setattr(adapter, "_collect_endpoint", collect_endpoint)
    monkeypatch.setattr(adapter, "_collect_object", collect_object)
    result = adapter.collect(
        IntegrationConfig(
            "group/subgroup/project",
            datetime(2026, 1, 1, tzinfo=UTC),
            datetime(2026, 1, 1, 23, 59, tzinfo=UTC),
        ),
        "token-never-output",
    )

    assert result.status == "completed"
    assert [(record.kind, record.identifier) for record in result.evidence] == [
        ("issue", "7"),
        ("merge_request", "2"),
    ]
    merge_request = next(record for record in result.evidence if record.kind == "merge_request")
    assert merge_request.reviewers == ("reviewer",)
    assert merge_request.review_states == ("approved",)
    assert merge_request.last_reviewed_at == "2026-01-01T18:30:00Z"
    assert all("group%2Fsubgroup%2Fproject" in path for path in calls)
    assert "token-never-output" not in json.dumps(result.to_dict())


def test_gitlab_partial_approvals_or_issue_failures_are_visible(monkeypatch):
    adapter = GitLabAdapter()

    def collect_endpoint(path, _token):
        if "/merge_requests?" in path:
            return (
                [{"iid": 2, "state": "opened", "created_at": "2026-01-01T12:00:00Z"}],
                "completed",
                None,
            )
        return [], "partial", "issue failure with secret"

    monkeypatch.setattr(adapter, "_collect_endpoint", collect_endpoint)
    monkeypatch.setattr(
        adapter, "_collect_object", lambda *_args: ({}, "partial", "approval secret")
    )
    result = adapter.collect(IntegrationConfig("group/project"), "secret")
    assert result.status == "partial"
    assert result.message == "Some approval or issue details were unavailable."
    assert "secret" not in json.dumps(result.to_dict())


def test_gitlab_link_pagination_is_bounded_and_rejects_other_origins(monkeypatch):
    adapter = GitLabAdapter("https://gitlab.example.com")
    seen = []

    def request_json(url, token):
        seen.append(url)
        if len(seen) == 1:
            return [{"page": 1}], '<https://gitlab.example.com/api/v4/next?page=2>; rel="next"'
        return [{"page": 2}], ""

    monkeypatch.setattr(adapter, "_request_json_with_link", request_json)
    records, status, _ = adapter._collect_endpoint(
        "/api/v4/projects/group%2Fproject/issues", "secret"
    )
    assert status == "completed"
    assert [record["page"] for record in records] == [1, 2]
    assert len(seen) == 2

    monkeypatch.setattr(
        adapter,
        "_request_json_with_link",
        lambda *_args: ([{"page": 1}], '<https://attacker.example/steal>; rel="next"'),
    )
    _, status, message = adapter._collect_endpoint("/api/v4/projects/1/issues", "secret")
    assert status == "partial"
    assert "unexpected host" in message


def test_gitlab_http_errors_are_sanitized(monkeypatch):
    adapter = GitLabAdapter()
    for status_code, message_part in (
        (429, "rate limit"),
        (401, "denied access"),
        (404, "not found"),
        (503, "HTTP 503"),
    ):

        def urlopen(*_args, _status=status_code, **_kwargs):
            raise urllib.error.HTTPError(
                "https://gitlab.com", _status, "secret response body", {}, None
            )

        monkeypatch.setattr("codespyglass.integrations.gitlab.urllib.request.urlopen", urlopen)
        _, status, message = adapter._collect_endpoint("/api/v4/projects/1/issues", "super-secret")
        assert status == "partial"
        assert message_part in message
        assert "secret" not in message


def test_gitlab_token_is_sent_only_in_private_token_header(monkeypatch):
    captured = {}

    class Response:
        headers: ClassVar[dict[str, str]] = {}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit):
            return b"[]"

    def success(request, timeout, context):
        captured["token_header"] = request.get_header("Private-token")
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr("codespyglass.integrations.gitlab.urllib.request.urlopen", success)
    payload, _ = GitLabAdapter()._request_json_with_link(
        "https://gitlab.com/api/v4/projects/1/issues", "private-token"
    )
    assert payload == []
    assert captured["token_header"] == "private-token"
    assert "private-token" not in captured["url"]
    assert captured["timeout"] == 15
