"""Every outbound HTTPS request verifies against the operating system's trust roots.

OpenSSL's default CA bundle does not hold roots that an enterprise installs into
the system trust store (for example a TLS-inspection proxy), so a request made
without ``client_tls_context()`` fails there with CERTIFICATE_VERIFY_FAILED.
"""

from __future__ import annotations

import ast
import http.client
import ssl
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from codespyglass import developer_decoder, network_tls, optional_tools
from codespyglass.insights import hosted
from codespyglass.insights.hosted import (
    HostedError,
    HostedHttpError,
    _azure_request,
    _github_request,
    _post,
)
from codespyglass.network_tls import https_handler, tls_failure_message

SOURCE = Path(__file__).resolve().parents[2] / "src" / "codespyglass"
TOKEN = "tok-secret-123"


def _calls(tree: ast.AST, name: str) -> list[ast.Call]:
    def called(node: ast.expr) -> str | None:
        if isinstance(node, ast.Attribute):
            return node.attr
        if isinstance(node, ast.Name):
            return node.id
        return None

    return [
        node for node in ast.walk(tree) if isinstance(node, ast.Call) and called(node.func) == name
    ]


def _sources() -> list[tuple[Path, ast.AST]]:
    return [(path, ast.parse(path.read_text(encoding="utf-8"))) for path in SOURCE.rglob("*.py")]


def test_every_urlopen_call_passes_a_tls_context():
    calls = [(path, call) for path, tree in _sources() for call in _calls(tree, "urlopen")]
    assert calls, "the scan found no urlopen calls; the source path is wrong"
    missing = [
        f"{path.relative_to(SOURCE)}:{call.lineno}"
        for path, call in calls
        if not any(keyword.arg == "context" for keyword in call.keywords)
    ]
    assert not missing, f"urlopen without context=client_tls_context(): {missing}"


def test_every_opener_and_raw_https_connection_uses_the_system_trust_store():
    openers = [
        f"{path.relative_to(SOURCE)}:{call.lineno}"
        for path, tree in _sources()
        for call in _calls(tree, "build_opener")
        if not any(
            isinstance(argument, ast.Call)
            and isinstance(argument.func, ast.Name)
            and argument.func.id == "https_handler"
            for argument in call.args
        )
    ]
    assert not openers, f"build_opener without https_handler(): {openers}"
    connections = [
        f"{path.relative_to(SOURCE)}:{call.lineno}"
        for path, tree in _sources()
        for call in _calls(tree, "HTTPSConnection")
        if not any(keyword.arg == "context" for keyword in call.keywords)
    ]
    assert not connections, f"HTTPSConnection without a context: {connections}"


def test_https_handler_verifies_peers():
    context = https_handler()._context  # type: ignore[attr-defined]
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True


def test_default_openers_install_the_system_trust_store_handler(monkeypatch):
    built: list[tuple[object, ...]] = []
    monkeypatch.setattr(
        urllib.request, "build_opener", lambda *handlers: built.append(handlers) or object()
    )
    developer_decoder.GitHubCommitResolver(token="")
    assert any(isinstance(h, urllib.request.HTTPSHandler) for h in built[-1])

    def refuse(*_args, **_kwargs):
        raise urllib.error.URLError("offline")

    class _Opener:
        open = staticmethod(refuse)

    monkeypatch.setattr(
        urllib.request, "build_opener", lambda *handlers: built.append(handlers) or _Opener()
    )
    with pytest.raises(urllib.error.URLError):
        optional_tools._download_urllib(
            "https://github.com/x/y/releases/download/v1/z.tar.gz", Path("unused")
        )
    assert any(isinstance(h, urllib.request.HTTPSHandler) for h in built[-1])


def _cert_error() -> urllib.error.URLError:
    return urllib.error.URLError(
        ssl.SSLCertVerificationError(
            1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: secret.example.com"
        )
    )


@pytest.mark.parametrize("error", [_cert_error(), _cert_error().reason])
def test_certificate_failure_has_a_specific_sanitized_reason(error):
    message = tls_failure_message("GitHub API", error)
    assert message is not None
    assert message.startswith("GitHub API request failed: ")
    assert "trusted roots" in message and "TLS-inspection proxy" in message
    assert "secret" not in message


def test_other_tls_failures_and_non_tls_errors():
    handshake = urllib.error.URLError(ssl.SSLError(1, "secret handshake failure"))
    assert "TLS handshake" in (tls_failure_message("Jira API", handshake) or "")
    assert tls_failure_message("Jira API", urllib.error.URLError(TimeoutError())) is None
    assert tls_failure_message("Jira API", TimeoutError("timed out")) is None
    assert tls_failure_message("Jira API", ConnectionRefusedError()) is None


@pytest.fixture
def cert_failure(monkeypatch):
    seen: dict[str, object] = {}

    def fail(request, timeout, context):
        seen["context"] = context
        raise _cert_error()

    monkeypatch.setattr(hosted.urllib.request, "urlopen", fail)
    return seen


@pytest.mark.parametrize(
    ("call", "error", "service"),
    [
        (lambda: _post("query{}", {}, TOKEN), HostedError, "GitHub API"),
        (
            lambda: _github_request("GET", "https://api.github.com/repos/o/r", None, TOKEN),
            HostedHttpError,
            "GitHub API",
        ),
        (
            lambda: _azure_request(
                "GET", "https://dev.azure.com/o/p/_apis/x", None, f"Basic {TOKEN}"
            ),
            HostedHttpError,
            "Azure DevOps API",
        ),
    ],
)
def test_hosted_requests_verify_with_system_roots_and_report_tls_failures(
    cert_failure, call, error, service
):
    with pytest.raises(error) as raised:
        call()
    message = str(raised.value)
    assert isinstance(cert_failure["context"], ssl.SSLContext)
    assert message.startswith(f"{service} request failed: the server's TLS certificate")
    assert "timed out" not in message
    assert "secret" not in message and TOKEN not in message


@pytest.mark.parametrize("reason", [TimeoutError(), TimeoutError("timed out")])
def test_hosted_timeouts_are_still_reported_as_timeouts(monkeypatch, reason):
    def fail(request, timeout, context):
        raise urllib.error.URLError(reason)

    monkeypatch.setattr(hosted.urllib.request, "urlopen", fail)
    with pytest.raises(HostedError, match="failed or timed out"):
        _post("query{}", {}, TOKEN)


class _Ok:
    status = 200

    def __init__(self):
        self.headers: dict[str, str] = {}

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def read(self, _limit=-1):
        return b'{"data": {}}'


def _handshake_error() -> urllib.error.URLError:
    return urllib.error.URLError(ssl.SSLError(1, "[SSL: UNEXPECTED_EOF] secret.example"))


@pytest.fixture
def scripted(monkeypatch):
    """urlopen that raises or returns the scripted outcomes in order; sleeps are recorded."""
    state: dict[str, list[object]] = {"outcomes": [], "calls": [], "sleeps": []}

    def urlopen(request, timeout, context):
        assert isinstance(context, ssl.SSLContext)
        state["calls"].append(request.get_method())
        outcome = state["outcomes"].pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(network_tls, "_sleep", state["sleeps"].append)
    monkeypatch.setattr(network_tls, "_jitter", lambda: 0.0)
    return state


def _get() -> urllib.request.Request:
    return urllib.request.Request("https://api.example.test/x")


@pytest.mark.parametrize(
    "first",
    [
        _handshake_error(),
        ssl.SSLEOFError(8, "EOF occurred in violation of protocol"),
        ConnectionResetError(54, "Connection reset by peer"),
        http.client.RemoteDisconnected("Remote end closed connection without response"),
    ],
)
def test_one_transient_handshake_failure_is_retried_after_a_delay(scripted, first):
    response = _Ok()
    scripted["outcomes"] = [first, response]
    assert network_tls.urlopen_verified(_get(), timeout=30) is response
    assert scripted["calls"] == ["GET", "GET"]
    assert scripted["sleeps"] == [1.0]


def test_a_burst_of_three_handshake_failures_then_success_succeeds(scripted):
    response = _Ok()
    scripted["outcomes"] = [_handshake_error(), _handshake_error(), _handshake_error(), response]
    assert network_tls.urlopen_verified(_get(), timeout=30) is response
    assert scripted["calls"] == ["GET"] * 4
    assert scripted["sleeps"] == [1.0, 2.0, 4.0]


def test_persistent_handshake_failure_stops_at_the_attempt_cap(scripted):
    scripted["outcomes"] = [_handshake_error() for _ in range(network_tls.MAX_ATTEMPTS + 2)]
    with pytest.raises(urllib.error.URLError) as raised:
        network_tls.urlopen_verified(_get(), timeout=30)
    assert network_tls.MAX_ATTEMPTS == 4
    assert len(scripted["calls"]) == network_tls.MAX_ATTEMPTS
    assert len(scripted["sleeps"]) == network_tls.MAX_ATTEMPTS - 1
    assert network_tls.attempts_made(raised.value) == network_tls.MAX_ATTEMPTS
    message = network_tls.tls_failure_message("GitHub API", raised.value)
    assert message is not None
    assert "did not complete after 4 attempts" in message
    assert "secret" not in message


def test_persistent_connection_reset_reports_the_attempt_count(scripted):
    scripted["outcomes"] = [ConnectionResetError(54, "reset") for _ in range(4)]
    with pytest.raises(ConnectionResetError) as raised:
        network_tls.urlopen_verified(_get(), timeout=30)
    assert network_tls.tls_failure_message("GitHub API", raised.value) == (
        "GitHub API request failed: the connection to the server was reset after 4 attempts."
    )
    # A single unretried reset keeps the caller's generic message.
    assert network_tls.tls_failure_message("GitHub API", ConnectionResetError()) is None


@pytest.mark.parametrize("jitter", [0.0, 0.5, 0.999])
def test_backoff_doubles_with_bounded_jitter_and_a_cap(monkeypatch, jitter):
    monkeypatch.setattr(network_tls, "_jitter", lambda: jitter)
    delays = [network_tls.retry_delay(retry) for retry in range(1, 8)]
    for retry, delay in enumerate(delays, start=1):
        step = min(2 ** (retry - 1), network_tls.RETRY_MAX_DELAY_SECONDS)
        assert step <= delay <= min(step * 1.25, network_tls.RETRY_MAX_DELAY_SECONDS)
    assert max(delays) <= network_tls.RETRY_MAX_DELAY_SECONDS


def test_backoff_never_sleeps_past_the_remaining_time_limit(scripted, monkeypatch):
    # Attempts end at 0, 1.5 and 5.0 s of a 7 s limit: the 1 s and 2 s backoffs fit,
    # the 4 s one would end past the limit, so the third failure is raised.
    ticks = iter([0.0, 0.0, 1.5, 5.0])
    monkeypatch.setattr(network_tls, "_clock", lambda: next(ticks))
    scripted["outcomes"] = [_handshake_error() for _ in range(4)]
    with pytest.raises(urllib.error.URLError) as raised:
        network_tls.urlopen_verified(_get(), timeout=7)
    assert scripted["sleeps"] == [1.0, 2.0]
    assert len(scripted["calls"]) == 3
    assert network_tls.attempts_made(raised.value) == 3


@pytest.mark.parametrize(
    "error",
    [
        _cert_error(),
        urllib.error.HTTPError("https://api.example.test/x", 403, "Forbidden", {}, None),  # type: ignore[arg-type]
        urllib.error.URLError(TimeoutError("timed out")),
        TimeoutError("The handshake operation timed out"),
        ConnectionRefusedError(61, "refused"),
    ],
)
def test_certificate_http_and_timeout_failures_are_never_retried(scripted, error):
    scripted["outcomes"] = [error, _Ok()]
    with pytest.raises(OSError):
        network_tls.urlopen_verified(_get(), timeout=30)
    assert scripted["calls"] == ["GET"]
    assert scripted["sleeps"] == []


def test_only_idempotent_or_read_only_requests_are_retried(scripted):
    post = urllib.request.Request("https://api.example.test/x", data=b"{}", method="POST")
    scripted["outcomes"] = [_handshake_error(), _Ok()]
    with pytest.raises(urllib.error.URLError):
        network_tls.urlopen_verified(post, timeout=30)
    assert scripted["calls"] == ["POST"]
    scripted["outcomes"], scripted["calls"] = [_handshake_error(), _Ok()], []
    network_tls.urlopen_verified(post, timeout=30, read_only=True)
    assert scripted["calls"] == ["POST", "POST"]


def test_no_retry_once_the_first_attempt_used_the_time_limit(scripted, monkeypatch):
    ticks = iter([0.0, 29.0])
    monkeypatch.setattr(network_tls, "_clock", lambda: next(ticks))
    scripted["outcomes"] = [_handshake_error(), _Ok()]
    with pytest.raises(urllib.error.URLError):
        network_tls.urlopen_verified(_get(), timeout=30)
    assert scripted["calls"] == ["GET"]


def test_hosted_graphql_recovers_from_one_handshake_failure(scripted):
    scripted["outcomes"] = [_handshake_error(), _Ok()]
    assert _post("query{}", {}, TOKEN) == {"data": {}}
    assert scripted["calls"] == ["POST", "POST"]


def test_hosted_reports_the_handshake_reason_and_attempts_after_persistent_failure(scripted):
    scripted["outcomes"] = [_handshake_error() for _ in range(4)]
    with pytest.raises(HostedHttpError) as raised:
        _github_request("GET", "https://api.github.com/repos/o/r/deployments", None, TOKEN)
    assert str(raised.value).startswith("GitHub API request failed: the TLS handshake")
    assert "did not complete after 4 attempts" in str(raised.value)
    assert "secret" not in str(raised.value)
    assert len(scripted["calls"]) == 4
    assert len(scripted["sleeps"]) == 3


def test_hosted_certificate_failure_is_not_retried(scripted):
    scripted["outcomes"] = [_cert_error(), _Ok()]
    with pytest.raises(HostedHttpError, match="TLS certificate could not be verified"):
        _github_request("GET", "https://api.github.com/repos/o/r", None, TOKEN)
    assert scripted["calls"] == ["GET"]
    assert scripted["sleeps"] == []
