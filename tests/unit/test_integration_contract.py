"""Shared safety contract checks for hosted-service HTTP error handling."""

import urllib.error

import pytest

from codescan.integrations.azure_boards import AzureBoardsAdapter
from codescan.integrations.azure_devops_git import AzureDevOpsGitAdapter
from codescan.integrations.azure_devops_tfvc import AzureDevOpsTfvcAdapter
from codescan.integrations.bitbucket import BitbucketCloudAdapter
from codescan.integrations.github import GitHubAdapter
from codescan.integrations.gitlab import GitLabAdapter
from codescan.integrations.jira import JiraCloudAdapter
from codescan.integrations.youtrack import YouTrackAdapter


@pytest.mark.parametrize(
    ("module", "invoke"),
    [
        (
            "codescan.integrations.github",
            lambda: GitHubAdapter()._collect_endpoint("owner/repo", "pulls", "secret-token"),
        ),
        (
            "codescan.integrations.gitlab",
            lambda: GitLabAdapter()._collect_endpoint("/api/v4/projects/1/issues", "secret-token"),
        ),
        (
            "codescan.integrations.jira",
            lambda: JiraCloudAdapter("https://example.atlassian.net")._get_json(
                "https://example.atlassian.net/rest/api/3/search/jql",
                "user@example.com",
                "secret-token",
            ),
        ),
        (
            "codescan.integrations.bitbucket",
            lambda: BitbucketCloudAdapter()._get_json(
                "https://api.bitbucket.org/2.0/repositories/workspace/repo/pullrequests",
                "secret-token",
            ),
        ),
        (
            "codescan.integrations.azure_devops_git",
            lambda: AzureDevOpsGitAdapter()._get_json(
                "https://dev.azure.com/org/project", "secret-token"
            ),
        ),
        (
            "codescan.integrations.azure_boards",
            lambda: AzureBoardsAdapter()._request_json(
                "https://dev.azure.com/org/project", "secret-token"
            ),
        ),
        (
            "codescan.integrations.azure_devops_tfvc",
            lambda: AzureDevOpsTfvcAdapter()._get_json(
                "https://dev.azure.com/org/project", "secret-token"
            ),
        ),
        (
            "codescan.integrations.youtrack",
            lambda: YouTrackAdapter("https://youtrack.example.com")._get_issues(
                "https://youtrack.example.com/api/issues", "secret-token"
            ),
        ),
    ],
    ids=("github", "gitlab", "jira", "bitbucket", "azure-git", "azure-boards", "tfvc", "youtrack"),
)
@pytest.mark.parametrize(
    ("status_code", "expected"),
    [(429, "rate limit"), (404, "not found")],
    ids=("rate-limited", "inaccessible-resource"),
)
def test_provider_http_failures_are_partial_sanitized_and_token_free(
    module, invoke, status_code, expected, monkeypatch
):
    def fail(*_args, **_kwargs):
        raise urllib.error.HTTPError(
            "https://provider.example/private", status_code, "secret response body", {}, None
        )

    monkeypatch.setattr(f"{module}.urllib.request.urlopen", fail)
    result = invoke()
    _, status, message = result
    assert status == "partial"
    assert expected in message.casefold()
    assert "secret" not in message.casefold()
