"""Public policy and pinned transport fixtures; no arbitrary Internet traffic."""

import gc
import http.client
import io
import json
import socket
import sys
import threading
import time
from urllib.parse import urlsplit

import pytest

from codespyglass import web_targets as web


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/",
        "javascript:alert(1)",
        "https://user:password@example.com/",
        "https://@example.com/",
        "https://example.com/?key=secret",
        "https://example.com:8443/",
        "https://example.com\\@127.0.0.1/",
        "https://example.com/\r\nheader",
        "http://127.0.0.1/",
        "http://127.1/",
        "http://2130706433/",
        "http://0177.0.0.1/",
        "http://0x7f000001/",
        "http://0x7f.0.0.1/",
        "http://10.0.0.1/",
        "http://172.16.0.1/",
        "http://192.168.0.1/",
        "http://169.254.169.254/",
        "http://100.64.0.1/",
        "http://192.0.2.1/",
        "http://198.18.0.1/",
        "http://224.0.0.1/",
        "http://255.255.255.255/",
        "http://localhost/",
        "http://service.internal/",
        "http://printer.local/",
        "http://[::1]/",
        "http://[::ffff:8.8.8.8]/",
        "http://[64:ff9b::7f00:1]/",
        "http://[2002:7f00:1::]/",
        "http://[fec0::1]/",
        "http://[ff02::1]/",
        "http://[fe80::1%25eth0]/",
        "http://[2001:db8::1]/",
        "http://１２７。０。０。１/",
    ],
)
def test_rejects_nonpublic_ambiguous_credential_and_tracking_targets(url):
    with pytest.raises(web.PublicURLRejected) as result:
        web.normalize_public_url(url)
    assert url not in str(result.value)


def test_normalization_preserves_public_paths_but_strips_fragments_and_report_queries():
    assert (
        web.normalize_public_url("HTTPS://Example.COM.:443/a%2Fb#section")
        == "https://example.com/a%2Fb"
    )
    assert (
        web.normalize_public_url("https://bücher.example/über#part")
        == "https://xn--bcher-kva.example/%C3%BCber"
    )
    assert (
        web.normalize_public_url("https://[2606:4700:4700::1111]/")
        == "https://[2606:4700:4700::1111]/"
    )
    assert web.safe_url_label("https://example.com/a?token=secret#part") == "https://example.com/a"


def test_all_dns_answers_must_be_public_even_when_a_public_one_comes_first(monkeypatch):
    monkeypatch.setattr(web, "_dns_answers", lambda *a: ["8.8.8.8", "127.0.0.1"])
    with pytest.raises(web.PublicURLRejected, match="non_public_address"):
        web.resolve_public_target("https://example.com/")
    monkeypatch.setattr(
        web, "_dns_answers", lambda *a: ["8.8.8.8", "2606:4700:4700::1111", "8.8.8.8"]
    )
    assert web.resolve_public_target("https://example.com/").addresses == (
        "8.8.8.8",
        "2606:4700:4700::1111",
    )


def test_resolution_wait_is_bounded_and_resolver_errors_do_not_echo(monkeypatch):
    release = threading.Event()

    def blocked(*args, **kwargs):
        release.wait(1)
        return []

    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    started = time.monotonic()
    try:
        with pytest.raises(web.PublicURLRejected, match="dns_timeout"):
            web.resolve_public_target("https://example.com/", timeout=0.02)
        assert time.monotonic() - started < 0.5
    finally:
        release.set()


def test_connector_pins_numeric_address_after_dns_and_verifies_tls_hostname(monkeypatch):
    target = web.ResolvedTarget("https://example.com/", "https", "example.com", 443, ("8.8.8.8",))

    class Connection:
        def settimeout(self, timeout):
            pass

        def connect(self, address):
            self.address = address

        def getpeername(self):
            return ("8.8.8.8", 443)

    connection = Connection()
    monkeypatch.setattr(socket, "socket", lambda *a: connection)
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **kw: pytest.fail("DNS must not run again after pinning")
    )
    names = []

    class TLS:
        def wrap_socket(self, value, server_hostname):
            names.append(server_hostname)
            return value

    monkeypatch.setattr(web, "client_tls_context", lambda: TLS())
    assert web._connect_pinned(target, time.monotonic() + 1, tls=True) is connection
    assert connection.address == ("8.8.8.8", 443)
    assert names == ["example.com"]


@pytest.mark.parametrize(
    "failure,code",
    [
        (
            web.ssl.SSLCertVerificationError(1, "PRIVATE diagnostic"),
            "tls_certificate_verification_failed",
        ),
        (web.ssl.SSLError(1, "PRIVATE diagnostic"), "tls_handshake_failed"),
    ],
)
def test_tls_failures_close_peer_and_have_static_reasons(monkeypatch, failure, code):
    closed = []

    class Connection:
        def settimeout(self, value):
            pass

        def connect(self, value):
            pass

        def getpeername(self):
            return ("8.8.8.8", 443)

        def shutdown(self, *args):
            pass

        def close(self):
            closed.append(True)

    class TLS:
        def wrap_socket(self, value, server_hostname):
            raise failure

    monkeypatch.setattr(socket, "socket", lambda *a: Connection())
    monkeypatch.setattr(web, "client_tls_context", lambda: TLS())
    target = web.ResolvedTarget("https://example.com/", "https", "example.com", 443, ("8.8.8.8",))
    with pytest.raises(web.PublicURLRejected) as captured:
        web._connect_pinned(target, time.monotonic() + 1, tls=True)
    assert captured.value.code == code
    assert "PRIVATE" not in str(captured.value)
    assert closed == [True]


def test_connector_rejects_mismatched_opened_peer_and_closes_it(monkeypatch):
    closed = []

    class Connection:
        def settimeout(self, value):
            pass

        def connect(self, address):
            pass

        def getpeername(self):
            return ("127.0.0.1", 443)

        def shutdown(self, *args):
            pass

        def close(self):
            closed.append(True)

    monkeypatch.setattr(socket, "socket", lambda *a: Connection())
    target = web.ResolvedTarget("https://example.com/", "https", "example.com", 443, ("8.8.8.8",))
    with pytest.raises(web.PublicURLRejected, match="peer_address_mismatch"):
        web._connect_pinned(target, time.monotonic() + 1)
    assert closed == [True]


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), True])
def test_nonfinite_or_invalid_resolution_limits_fail_without_dns(monkeypatch, timeout):
    monkeypatch.setattr(
        web, "_dns_answers", lambda *a: pytest.fail("Invalid budgets must not start DNS")
    )
    with pytest.raises(ValueError, match="resolution limits"):
        web.resolve_public_target("https://example.com/", timeout=timeout)


class Wire:
    def __init__(self, response):
        self.response = response
        self.sent = b""

    def makefile(self, *a, **kw):
        return io.BytesIO(self.response)

    def sendall(self, block):
        self.sent += block

    def shutdown(self, *a):
        pass

    def close(self):
        pass


def test_readonly_response_cleanup_is_idempotent_even_when_underlying_reader_closed(monkeypatch):
    errors = []
    monkeypatch.setattr(
        sys, "unraisablehook", lambda value: errors.append(type(value.exc_value).__name__)
    )
    for reply in (
        b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK",
        b"HTTP/1.1 302 Found\r\nLocation: https://example.com/\r\n\r\n",
        b"broken response\r\n\r\n",
        b"HTTP/1.1 200 OK\r\nToo-Long: " + b"x" * 17000 + b"\r\n\r\n",
    ):
        response = http.client.HTTPResponse(Wire(reply))
        reader = web._HeaderReader(response.fp)
        response.fp = reader
        try:
            response.begin()
            reader.headers_done = True
            response.read(1)
        except (web.PublicURLRejected, http.client.HTTPException):
            pass
        reader.close()
        response.close()
        response.close()
        del response, reader
    gc.collect()
    assert errors == []


def test_fetch_revalidates_every_redirect_and_never_connects_private_location(monkeypatch):
    monkeypatch.setattr(web, "_dns_answers", lambda *a: ["8.8.8.8"])
    wires = [
        Wire(
            b"HTTP/1.1 302 Found\r\nLocation: https://second.example.com/next\r\nContent-Length: 0\r\n\r\n"
        ),
        Wire(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK"),
    ]
    seen = []

    def connect(target, deadline, **kw):
        seen.append(target.hostname)
        return wires[len(seen) - 1]

    monkeypatch.setattr(web, "_connect_pinned", connect)
    assert web.fetch_public_url("https://example.com/").body == b"OK"
    assert seen == ["example.com", "second.example.com"]
    seen.clear()
    wires[0] = Wire(
        b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1/\r\nContent-Length: 0\r\n\r\n"
    )
    with pytest.raises(web.PublicURLRejected, match="non_public_address"):
        web.fetch_public_url("https://example.com/")
    assert seen == ["example.com"]


@pytest.mark.parametrize(
    "reply,limit,reason",
    [
        (b"HTTP/1.1 200 OK\r\nContent-Length: 20\r\n\r\n" + b"x" * 20, 10, "response_limit"),
        (b"HTTP/1.1 200 OK\r\nHuge: " + b"x" * 17000 + b"\r\n\r\n", 100, "header_limit"),
        (b"HTTP/1.1 301 Found\r\nLocation: https://example.com/\r\n\r\n", 100, "redirect_limit"),
    ],
)
def test_fetch_header_body_and_redirect_limits(monkeypatch, reply, limit, reason):
    monkeypatch.setattr(web, "_dns_answers", lambda *a: ["8.8.8.8"])
    monkeypatch.setattr(web, "_connect_pinned", lambda *a, **kw: Wire(reply))
    with pytest.raises(web.PublicURLRejected, match=reason):
        web.fetch_public_url("https://example.com/", max_bytes=limit, max_redirects=0)


def test_fetch_rejects_truncated_declared_body_and_bounded_drip_response(monkeypatch):
    monkeypatch.setattr(web, "_dns_answers", lambda *a: ["8.8.8.8"])
    monkeypatch.setattr(
        web,
        "_connect_pinned",
        lambda *a, **kw: Wire(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n{}"),
    )
    with pytest.raises(web.PublicURLRejected, match="incomplete_response"):
        web.fetch_public_url("https://example.com/")
    client, server = socket.socketpair()

    def drip():
        try:
            server.recv(4096)
            server.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n")
            for _ in range(100):
                server.sendall(b"x")
                time.sleep(0.01)
        except OSError:
            pass
        finally:
            server.close()

    worker = threading.Thread(target=drip, daemon=True)
    worker.start()
    monkeypatch.setattr(web, "_connect_pinned", lambda *a, **kw: client)
    started = time.monotonic()
    with pytest.raises(web.PublicURLRejected):
        web.fetch_public_url("https://example.com/", timeout=0.05)
    assert time.monotonic() - started < 1
    worker.join(timeout=1)


def test_proxy_request_cap_stops_second_connection_before_upstream(monkeypatch):
    monkeypatch.setattr(web, "_dns_answers", lambda *a: ["8.8.8.8"])
    upstream = []

    def connect(*args, **kwargs):
        local, remote = socket.socketpair()
        upstream.append(remote)

        def answer():
            try:
                remote.recv(4096)
                remote.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
            finally:
                remote.close()

        threading.Thread(target=answer, daemon=True).start()
        return local

    monkeypatch.setattr(web, "_connect_pinned", connect)
    with web.PublicWebProxy(web.ProxyLimits(max_requests=1)) as proxy:
        assert b"200" in _client(proxy, b"GET http://example.com/ HTTP/1.1\r\n\r\n")
        assert b"403" in _client(proxy, b"GET http://example.com/ HTTP/1.1\r\n\r\n")
        assert proxy.stats()["reason_codes"]["request_limit"] == 1
    assert len(upstream) == 1


def _client(proxy, packet):
    parsed = urlsplit(proxy.url)
    connection = socket.create_connection((parsed.hostname, parsed.port), timeout=1)
    connection.sendall(packet)
    result = bytearray()
    while True:
        block = connection.recv(65536)
        if not block:
            break
        result.extend(block)
    connection.close()
    return bytes(result)


@pytest.mark.parametrize(
    "packet",
    [
        b"CONNECT 127.0.0.1:443 HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",
        b"GET http://169.254.169.254/latest/ HTTP/1.1\r\n\r\n",
        b"CONNECT example.com:8443 HTTP/1.1\r\n\r\n",
        b"POST http://example.com/ HTTP/1.1\r\nContent-Length: 0\r\n\r\n",
        b"GET http://example.com/ HTTP/1.1\r\nAuthorization: secret-token\r\n\r\n",
        b"GET http://example.com/ HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n",
        b"GET http://example.com/ HTTP/1.1\r\nContent-Length: 0\r\nContent-Length: 0\r\n\r\n",
    ],
)
def test_proxy_rejects_unsafe_targets_auth_smuggling_and_methods_before_connection(
    monkeypatch, packet
):
    monkeypatch.setattr(
        web, "_connect_pinned", lambda *a, **kw: pytest.fail("Rejected traffic must never connect")
    )
    with web.PublicWebProxy() as proxy:
        assert _client(proxy, packet).startswith(b"HTTP/1.1 403")
        assert proxy.stats()["blocked"] == 1
    assert not proxy.stats()["deadline_reached"]
    assert "secret-token" not in json.dumps(proxy.stats())


def test_real_proxy_forwarding_drops_hop_headers_and_preserves_only_safe_statistics(monkeypatch):
    monkeypatch.setattr(web, "_dns_answers", lambda *a: ["8.8.8.8"])
    sent = []

    def connect(*args, **kwargs):
        local, remote = socket.socketpair()

        def upstream():
            try:
                data = b""
                while b"\r\n\r\n" not in data:
                    data += remote.recv(4096)
                sent.append(data)
                remote.sendall(
                    b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nOK"
                )
            finally:
                remote.close()

        threading.Thread(target=upstream, daemon=True).start()
        return local

    monkeypatch.setattr(web, "_connect_pinned", connect)
    with web.PublicWebProxy() as proxy:
        response = _client(
            proxy,
            b"GET http://example.com/asset?token=secret-sentinel HTTP/1.1\r\nHost: wrong.example.com\r\nConnection: x-remove\r\nX-Remove: private-value\r\nReferer: https://example.com/?secret\r\n\r\n",
        )
        assert response.endswith(b"OK")
        stats = proxy.stats()
    assert b"Host: example.com\r\n" in sent[0]
    assert b"x-remove" not in sent[0].lower() and b"referer:" not in sent[0].lower()
    assert stats["requests"] == 1 and stats["blocked"] == 0 and stats["bytes_forwarded"] > 0
    assert all(
        secret not in json.dumps(stats)
        for secret in ("secret-sentinel", "private-value", "example.com")
    )


def test_proxy_tunnel_pins_public_authority_and_bounds_bytes_and_deadline(monkeypatch):
    monkeypatch.setattr(web, "_dns_answers", lambda *a: ["8.8.8.8"])
    peers = []

    def connect(*args, **kwargs):
        local, remote = socket.socketpair()
        peers.append(remote)
        return local

    monkeypatch.setattr(web, "_connect_pinned", connect)
    with web.PublicWebProxy(web.ProxyLimits(total_seconds=0.15, max_stream_bytes=2)) as proxy:
        parsed = urlsplit(proxy.url)
        client = socket.create_connection((parsed.hostname, parsed.port), timeout=1)
        client.sendall(b"CONNECT example.com:443 HTTP/1.1\r\n\r\n")
        assert b"200" in client.recv(4096)
        client.sendall(b"oversized")
        assert client.recv(4096) == b""
        assert proxy.stats()["reason_codes"]["byte_limit"] == 1
        client.close()
    for peer in peers:
        peer.close()
    with web.PublicWebProxy(web.ProxyLimits(total_seconds=0.04)) as proxy:
        parsed = urlsplit(proxy.url)
        client = socket.create_connection((parsed.hostname, parsed.port), timeout=1)
        client.sendall(b"CONNECT example.com:443 HTTP/1.1\r\n\r\n")
        assert b"200" in client.recv(4096)
        assert client.recv(4096) == b""
        assert proxy.stats()["deadline_reached"]
        client.close()
    for peer in peers:
        peer.close()


def test_proxy_deadline_is_recorded_before_the_client_sees_eof(monkeypatch):
    """A deadline-bound select timeout can fire before time.monotonic() reaches the deadline
    (coarse Windows clock); the deadline must still be recorded before the client is closed."""
    monkeypatch.setattr(web, "_dns_answers", lambda *a: ["8.8.8.8"])
    peers = []

    def connect(*args, **kwargs):
        local, remote = socket.socketpair()
        peers.append(remote)
        return local

    real_select = web.select.select

    def early_timeout(inputs, outputs, errors, timeout=None):
        # Only the tunnel waits on two sockets with no writers. On Windows the proxy's
        # accept loop also goes through select.select and must keep working.
        if len(inputs) == 2 and not outputs and timeout is not None and timeout < 5:
            return [], [], []
        return real_select(inputs, outputs, errors, timeout)

    monkeypatch.setattr(web, "_connect_pinned", connect)
    monkeypatch.setattr(web.select, "select", early_timeout)
    with web.PublicWebProxy(web.ProxyLimits(total_seconds=3)) as proxy:
        parsed = urlsplit(proxy.url)
        client = socket.create_connection((parsed.hostname, parsed.port), timeout=5)
        client.sendall(b"CONNECT example.com:443 HTTP/1.1\r\n\r\n")
        assert b"200" in client.recv(4096)
        assert client.recv(4096) == b""
        stats = proxy.stats()
        client.close()
    for peer in peers:
        peer.close()
    assert stats["deadline_reached"]
    assert stats["reason_codes"] == {"deadline_reached": 1}
