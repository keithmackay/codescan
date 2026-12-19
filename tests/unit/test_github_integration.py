import json
import urllib.error
from datetime import UTC, datetime
from typing import ClassVar

from codespyglass.integrations.base import IntegrationConfig
from codespyglass.integrations.github import GitHubAdapter, collect_github


def test_github_adapter_is_opt_in_and_requires_explicit_repository():
    result = collect_github("org/repo", token=None)
    assert result.status == "skipped"
    assert result.capabilities.read_only is True
    assert "GITHUB_TOKEN" in result.message

    invalid = collect_github("org", token="secret")
    assert invalid.status == "failed"
    assert "explicit owner/repository" in invalid.message


def test_github_pagination_reviews_issues_and_window_are_normalized(monkeypatch):
    adapter = GitHubAdapter()
    calls = []

    def collect_endpoint(target, endpoint, token):
        calls.append(endpoint)
        if endpoint.startswith("pulls?"):
            return (
                [
                    {
                        "number": 1,
                        "state": "closed",
                        "created_at": "2025-12-31T23:00:00Z",
                        "user": {"login": "author"},
                    },
                    {
                        "number": 2,
                        "state": "open",
                        "created_at": "2026-01-01T12:00:00Z",
                        "user": {"login": "author"},
                    },
                ],
                "completed",
                None,
            )
        if endpoint == "pulls/2/reviews":
            return (
                [
                    {
                        "user": {"login": "reviewer"},
                        "state": "APPROVED",
                        "submitted_at": "2026-01-01T18:30:00Z",
                    }
                ],
                "completed",
                None,
            )
        if endpoint.startswith("issues?"):
            return (
                [
                    {"number": 2, "pull_request": {}, "created_at": "2026-01-01T12:00:00Z"},
                    {"number": 3, "state": "open", "created_at": "2026-01-01T18:00:00Z"},
                ],
                "completed",
                None,
            )
        raise AssertionError(endpoint)

    monkeypatch.setattr(adapter, "_collect_endpoint", collect_endpoint)
    result = adapter.collect(
        IntegrationConfig(
            "org/repo",
            datetime(2026, 1, 1, tzinfo=UTC),
            datetime(2026, 1, 1, 23, 59, tzinfo=UTC),
        ),
        "token-never-output",
    )

    assert result.status == "completed"
    assert [(item.kind, item.identifier) for item in result.evidence] == [
        ("issue", "3"),
        ("pull_request", "2"),
    ]
    pull_request = next(item for item in result.evidence if item.kind == "pull_request")
    assert pull_request.reviewers == ("reviewer",)
    assert pull_request.review_states == ("reviewer:APPROVED",)
    assert pull_request.last_reviewed_at == "2026-01-01T18:30:00Z"
    assert "token-never-output" not in json.dumps(result.to_dict())
    assert calls == [
        "pulls?state=all&sort=created&direction=asc",
        "pulls/2/reviews",
        "issues?state=all&sort=created&direction=asc",
    ]


def test_github_partial_review_and_issue_responses_remain_partial(monkeypatch):
    adapter = GitHubAdapter()

    def collect_endpoint(_target, endpoint, _token):
        if endpoint.startswith("pulls?"):
            return [{"number": 1, "created_at": "2026-01-01T00:00:00Z"}], "completed", None
        if endpoint == "pulls/1/reviews":
            return [], "partial", "review failure with secret"
        return [], "partial", "issue failure"

    monkeypatch.setattr(adapter, "_collect_endpoint", collect_endpoint)
    result = adapter.collect(IntegrationConfig("org/repo"), "secret")

    assert result.status == "partial"
    assert result.message == "Some issue or review details were unavailable."
    assert "secret" not in json.dumps(result.to_dict())


def test_github_rate_limit_permission_deleted_and_partial_pages(monkeypatch):
    adapter = GitHubAdapter()
    cases = [
        (403, {"X-RateLimit-Remaining": "0"}, "rate limit"),
        (403, {}, "denied access"),
        (404, {}, "not found or is not accessible"),
        (500, {}, "HTTP 500"),
    ]
    for status, headers, expected in cases:

        def urlopen(*_args, _status=status, _headers=headers, **_kwargs):
            raise urllib.error.HTTPError(
                "https://api.github.com", _status, "sensitive body", _headers, None
            )

        monkeypatch.setattr("codespyglass.integrations.github.urllib.request.urlopen", urlopen)
        _, result_status, message = adapter._collect_endpoint(
            "org/repo", "pulls?state=all", "secret"
        )
        assert result_status == "partial"
        assert expected in message
        assert "sensitive body" not in message

    class Response:
        headers: ClassVar[dict[str, str]] = {"Link": '<https://api.github.com/next>; rel="next"'}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit):
            return json.dumps([{}] * 100).encode()

    monkeypatch.setattr(
        "codespyglass.integrations.github.urllib.request.urlopen", lambda *_a, **_k: Response()
    )
    monkeypatch.setattr("codespyglass.integrations.github.MAX_PAGES", 1)
    _, result_status, message = adapter._collect_endpoint("org/repo", "pulls?state=all", "secret")
    assert result_status == "partial"
    assert "20-page limit" in message


def test_github_follows_link_pagination_until_no_next_header(monkeypatch):
    adapter = GitHubAdapter()
    seen_urls = []

    class Response:
        def __init__(self, page):
            self.headers = (
                {"Link": '<https://api.github.com/next>; rel="next"'} if page == 1 else {}
            )

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit):
            return json.dumps([{"page": len(seen_urls)}] * 100).encode()

    def urlopen(request, timeout, context):
        seen_urls.append(request.full_url)
        return Response(len(seen_urls))

    monkeypatch.setattr("codespyglass.integrations.github.urllib.request.urlopen", urlopen)
    records, status, message = adapter._collect_endpoint("org/repo", "pulls?state=all", "secret")
    assert status == "completed"
    assert message is None
    assert len(records) == 200
    assert len(seen_urls) == 2


def test_github_request_does_not_log_token_and_output_errors_are_sanitized(
    monkeypatch, tmp_path, capsys
):
    class Response:
        headers: ClassVar[dict[str, str]] = {}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit):
            return b"[]"

    captured = {}

    def urlopen(request, timeout, context):
        captured["authorization"] = request.get_header("Authorization")
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setenv("GITHUB_TOKEN", "private-token-value")
    monkeypatch.setattr("codespyglass.integrations.github.urllib.request.urlopen", urlopen)
    result = collect_github("org/repo")
    assert result.status == "completed"
    assert captured == {"authorization": "Bearer private-token-value", "timeout": 15}
    assert "private-token-value" not in json.dumps(result.to_dict())
