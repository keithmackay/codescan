import base64
import io
import urllib.error

import pytest

from codespyglass import credential_checks
from codespyglass.credential_checks import check_anthropic_api_key, check_azure_devops_token

SECRET = "PLANTED-check-secret-0123456789"
TARGET = ("my org", "Proj", "repo")


def _transport(status=None, error=None):
    calls = []

    def send(url, headers):
        calls.append((url, dict(headers)))
        if error is not None:
            raise error
        return status

    return send, calls


@pytest.mark.parametrize(
    "status,outcome",
    [(200, "accepted"), (401, "rejected"), (403, "rejected"), (404, "rejected"),
     (429, "unconfirmed"), (500, "unconfirmed"), (503, "unconfirmed")],
)  # fmt: skip
def test_azure_check_classifies_status_without_echoing_the_token(status, outcome):
    send, calls = _transport(status)
    result = check_azure_devops_token(TARGET, SECRET, send)
    assert result.outcome == outcome
    assert SECRET not in result.message
    url, headers = calls[0]
    assert url.startswith("https://dev.azure.com/my%20org/Proj/_apis/git/repositories/repo?")
    assert SECRET not in url
    assert headers["Authorization"] == "Basic " + base64.b64encode(f":{SECRET}".encode()).decode()


def test_network_failures_are_unconfirmed_not_rejected():
    send, _ = _transport(error=OSError("boom " + SECRET))
    result = check_azure_devops_token(TARGET, SECRET, send)
    assert result.outcome == "unconfirmed" and SECRET not in result.message
    result = check_anthropic_api_key(SECRET, send)
    assert result.outcome == "unconfirmed" and SECRET not in result.message


@pytest.mark.parametrize(
    "status,outcome",
    [(200, "accepted"), (401, "rejected"), (403, "rejected"), (429, "unconfirmed"),
     (529, "unconfirmed"), (400, "unconfirmed")],
)  # fmt: skip
def test_anthropic_check_lists_models_and_starts_no_model_request(status, outcome):
    send, calls = _transport(status)
    result = check_anthropic_api_key(SECRET, send)
    assert result.outcome == outcome and SECRET not in result.message
    url, headers = calls[0]
    assert url == "https://api.anthropic.com/v1/models?limit=1"
    assert headers["x-api-key"] == SECRET
    assert headers["anthropic-version"]


class _Response(io.BytesIO):
    def __init__(self, status, content_type, body=b"{}"):
        super().__init__(body)
        self.status = status
        self.headers = {"Content-Type": content_type}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.mark.parametrize(
    "status,content_type,expected",
    [(200, "application/json; charset=utf-8", 200), (200, "text/html", 401),
     (203, "text/html", 401)],
)  # fmt: skip
def test_http_status_treats_a_sign_in_page_as_unauthorized(
    monkeypatch, status, content_type, expected
):
    monkeypatch.setattr(
        credential_checks.urllib.request,
        "urlopen",
        lambda request, timeout, context: _Response(status, content_type),
    )
    assert credential_checks.http_status("https://example.invalid/", {}) == expected


def test_http_status_returns_error_codes_and_sanitizes_network_errors(monkeypatch):
    def http_error(request, timeout, context):
        raise urllib.error.HTTPError(request.full_url, 401, "no", {}, None)

    monkeypatch.setattr(credential_checks.urllib.request, "urlopen", http_error)
    assert credential_checks.http_status("https://example.invalid/", {"x-api-key": SECRET}) == 401

    def offline(request, timeout, context):
        raise urllib.error.URLError("offline " + SECRET)

    monkeypatch.setattr(credential_checks.urllib.request, "urlopen", offline)
    with pytest.raises(OSError) as raised:
        credential_checks.http_status("https://example.invalid/", {"x-api-key": SECRET})
    assert SECRET not in str(raised.value)
