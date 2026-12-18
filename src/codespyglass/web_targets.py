"""Public-only web targets, pinned HTTP fetches and a bounded local proxy.

The proxy checks each HTTP/CONNECT authority and pins its numeric peer address.
It does not decrypt CONNECT traffic or provide an operating-system sandbox.
Browser request interception and proxy-forcing flags remain required defenses.
"""

from __future__ import annotations

import http.client
import io
import ipaddress
import math
import queue
import re
import select
import socket
import socketserver
import ssl
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Self, cast
from urllib.parse import urljoin, urlsplit, urlunsplit

from codespyglass.network_tls import client_tls_context

POLICY_VERSION = "1.0"
MAX_URL_CHARS = 8_192
MAX_HEADER_BYTES = 16_384
_DNS_SLOTS = threading.BoundedSemaphore(8)
_SPECIAL = tuple(
    ipaddress.ip_network(value)
    for value in (
        "192.0.0.0/24",
        "64:ff9b::/96",
        "64:ff9b:1::/48",
        "2001::/23",
        "2002::/16",
        "fec0::/10",
    )
)
_HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
_NUMERIC_HOST = re.compile(r"(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+))*\Z", re.IGNORECASE)
_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+\Z")
_HOP_HEADERS = frozenset(
    {
        "connection",
        "proxy-connection",
        "keep-alive",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
        "proxy-authenticate",
        "proxy-authorization",
    }
)
_AUTH_HEADERS = frozenset({"authorization", "proxy-authorization", "x-api-key", "x-auth-token"})


class PublicURLRejected(ValueError):
    """Static reason codes only: URLs, credentials and DNS errors are not echoed."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__("Public web request rejected: " + code)


def _public_address(value: str) -> str:
    if "%" in value:
        raise PublicURLRejected("invalid_address")
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        raise PublicURLRejected("invalid_address") from None
    if (
        not address.is_global
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or address.is_loopback
        or address.is_link_local
        or isinstance(address, ipaddress.IPv6Address)
        and address.ipv4_mapped is not None
        or any(address.version == network.version and address in network for network in _SPECIAL)
    ):
        raise PublicURLRejected("non_public_address")
    return str(address)


def normalize_public_url(raw: str, *, allow_query: bool = False) -> str:
    """Validate URL syntax, reject supplied credentials and strip fragments.

    Initial user targets reject queries by default. Browser subresource queries
    can be necessary for public assets; callers must never log their values.
    DNS and numeric-peer checks happen separately immediately before connecting.
    """
    if not isinstance(raw, str) or not raw or len(raw) > MAX_URL_CHARS:
        raise PublicURLRejected("invalid_url")
    if any(ord(char) <= 32 or 127 <= ord(char) <= 159 for char in raw) or "\\" in raw:
        raise PublicURLRejected("invalid_url")
    try:
        parts = urlsplit(raw)
        if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
            raise PublicURLRejected("unsupported_scheme")
        if parts.username is not None or parts.password is not None:
            raise PublicURLRejected("credentials_not_supported")
        host = parts.hostname
        port = parts.port
    except ValueError as exc:
        if isinstance(exc, PublicURLRejected):
            raise
        raise PublicURLRejected("invalid_url") from None
    if not host or "%" in host:
        raise PublicURLRejected("invalid_host")
    if not allow_query and "?" in raw.split("#", 1)[0]:
        raise PublicURLRejected("query_not_supported")
    scheme = parts.scheme.lower()
    expected_port = 443 if scheme == "https" else 80
    if port not in (None, expected_port):
        raise PublicURLRejected("unsupported_port")
    host = host.rstrip(".").lower()
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        host = _public_address(host)
        authority = "[" + host + "]" if literal.version == 6 else host
    else:
        if _NUMERIC_HOST.fullmatch(host):
            raise PublicURLRejected("ambiguous_address")
        try:
            host = host.encode("idna").decode("ascii").lower()
        except UnicodeError:
            raise PublicURLRejected("invalid_host") from None
        if _NUMERIC_HOST.fullmatch(host):
            # IDNA can map full-width numeric characters into a private literal.
            # Only the canonical literal branch above accepts numeric hosts.
            raise PublicURLRejected("ambiguous_address")
        if (
            len(host) > 253
            or "." not in host
            or any(not _HOST_LABEL.fullmatch(label) for label in host.split("."))
            or host == "localhost"
            or host.endswith((".localhost", ".local", ".internal", ".home.arpa"))
        ):
            raise PublicURLRejected("invalid_host")
        authority = host
    path = parts.path or "/"
    # HTTP request lines are ASCII. Preserve existing escapes and encode only
    # Unicode path/query characters, rather than decoding ambiguous delimiters.
    from urllib.parse import quote

    path = quote(path, safe="/%:@!$&'()*+,;=-._~")
    query = quote(parts.query, safe="%/:@!$&'()*+,;=?-._~") if allow_query else ""
    return urlunsplit((scheme, authority, path, query, ""))


def safe_url_label(raw: str) -> str:
    """No credentials, query, fragment or unvalidated string in report labels."""
    try:
        normalized = normalize_public_url(raw, allow_query=True)
    except PublicURLRejected:
        return "URL unavailable"
    parts = urlsplit(normalized)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


@dataclass(frozen=True)
class ResolvedTarget:
    url: str
    scheme: str
    hostname: str
    port: int
    addresses: tuple[str, ...]


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise PublicURLRejected("deadline_reached")
    return remaining


def _dns_answers(host: str, port: int, timeout: float) -> list[str]:
    """Bound waiting and resolver-thread growth without non-daemon DNS workers."""
    if not _DNS_SLOTS.acquire(timeout=timeout):
        raise PublicURLRejected("dns_capacity")
    result: queue.Queue[list[str] | None] = queue.Queue(maxsize=1)

    def worker() -> None:
        try:
            entries = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            result.put(
                [
                    str(entry[4][0])
                    for entry in entries
                    if entry[0] in (socket.AF_INET, socket.AF_INET6)
                ]
            )
        except (OSError, UnicodeError):
            result.put(None)
        finally:
            _DNS_SLOTS.release()

    threading.Thread(target=worker, daemon=True, name="codespyglass-web-dns").start()
    try:
        answers = result.get(timeout=timeout)
    except queue.Empty:
        raise PublicURLRejected("dns_timeout") from None
    if not answers or len(answers) > 64:
        raise PublicURLRejected("dns_unavailable")
    return answers


def resolve_public_target(
    raw: str, *, allow_query: bool = False, timeout: float = 5.0, deadline: float | None = None
) -> ResolvedTarget:
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, int | float)
        or not math.isfinite(timeout)
        or not 0 < timeout <= 30
        or deadline is not None
        and not math.isfinite(deadline)
    ):
        raise ValueError("Unsupported public resolution limits")
    url = normalize_public_url(raw, allow_query=allow_query)
    parts = urlsplit(url)
    host = parts.hostname
    assert host is not None
    port = 443 if parts.scheme == "https" else 80
    stop = (
        min(time.monotonic() + timeout, deadline)
        if deadline is not None
        else time.monotonic() + timeout
    )
    try:
        ipaddress.ip_address(host)
        answers = [host]
    except ValueError:
        answers = _dns_answers(host, port, _remaining(stop))
    # Reject the entire answer set if any address is unsafe; do not pick only the
    # public answer from a mixed public/private DNS response.
    addresses = tuple(dict.fromkeys(_public_address(answer) for answer in answers))
    return ResolvedTarget(url, parts.scheme, host, port, addresses)


def _close_socket(connection: socket.socket) -> None:
    try:
        connection.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    connection.close()


def _finish_rejected_client(connection: socket.socket, deadline: float) -> None:
    """Send FIN, then briefly read and discard unread request bytes.

    Closing a socket with unread input sends a reset, and macOS then drops the
    403 the client has not read yet. The drain is capped in time and bytes.
    """
    connection.shutdown(socket.SHUT_WR)
    wait = min(1.0, deadline - time.monotonic())
    if wait <= 0:
        return
    connection.settimeout(wait)
    remaining = 65_536
    while remaining > 0:
        block = connection.recv(remaining)
        if not block:
            return
        remaining -= len(block)


def _connect_pinned(target: ResolvedTarget, deadline: float, *, tls: bool = False) -> socket.socket:
    for address in target.addresses:
        numeric = _public_address(address)
        connection = socket.socket(
            socket.AF_INET6 if ":" in numeric else socket.AF_INET, socket.SOCK_STREAM
        )
        try:
            connection.settimeout(min(10.0, _remaining(deadline)))
            connection.connect((numeric, target.port))
            if ipaddress.ip_address(connection.getpeername()[0]) != ipaddress.ip_address(numeric):
                raise PublicURLRejected("peer_address_mismatch")
            if tls:
                connection.settimeout(min(10.0, _remaining(deadline)))
                connection = client_tls_context().wrap_socket(
                    connection, server_hostname=target.hostname
                )
            return connection
        except PublicURLRejected:
            _close_socket(connection)
            raise
        except ssl.SSLCertVerificationError:
            _close_socket(connection)
            raise PublicURLRejected("tls_certificate_verification_failed") from None
        except ssl.SSLError:
            _close_socket(connection)
            raise PublicURLRejected("tls_handshake_failed") from None
        except OSError:
            _close_socket(connection)
    raise PublicURLRejected("connection_unavailable")


class _HeaderReader(io.BufferedIOBase):
    def __init__(self, source: BinaryIO) -> None:
        super().__init__()
        self.source = source
        self.header_bytes = 0
        self.headers_done = False

    def readline(self, size: int | None = -1) -> bytes:
        size = -1 if size is None else size
        result = self.source.readline(
            size
            if self.headers_done
            else min(size if size >= 0 else MAX_HEADER_BYTES + 1, MAX_HEADER_BYTES + 1)
        )
        if not self.headers_done:
            self.header_bytes += len(result)
            if self.header_bytes > MAX_HEADER_BYTES:
                raise PublicURLRejected("header_limit")
        return result

    def read(self, size: int | None = -1) -> bytes:
        return self.source.read(-1 if size is None else size)

    def flush(self) -> None:
        # HTTPResponse.close flushes fp even on read failures. This adapter is
        # read-only; flushing a previously closed underlying file is invalid.
        return None

    def close(self) -> None:
        try:
            super().close()
        finally:
            self.source.close()


@dataclass(frozen=True)
class PublicResponse:
    url: str
    status: int
    headers: dict[str, str]
    body: bytes


def fetch_public_url(
    raw: str,
    *,
    allow_query: bool = False,
    timeout: float = 30.0,
    max_bytes: int = 4 * 1024 * 1024,
    max_redirects: int = 4,
) -> PublicResponse:
    """GET with fresh DNS checks and numeric pinning on every redirect hop."""
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, int | float)
        or not math.isfinite(timeout)
        or not 0 < timeout <= 120
        or type(max_bytes) is not int
        or not 0 < max_bytes <= 16 * 1024 * 1024
        or type(max_redirects) is not int
        or not 0 <= max_redirects <= 8
    ):
        raise ValueError("Unsupported public fetch limits")
    deadline = time.monotonic() + timeout
    current = raw
    for hop in range(max_redirects + 1):
        target = resolve_public_target(current, allow_query=allow_query, deadline=deadline)
        connection = _connect_pinned(target, deadline, tls=target.scheme == "https")
        timer: threading.Timer | None = None
        response: http.client.HTTPResponse | None = None
        try:
            timer = threading.Timer(_remaining(deadline), _close_socket, args=(connection,))
            timer.daemon = True
            timer.start()
            response = http.client.HTTPResponse(connection)
            assert response.fp is not None
            reader = _HeaderReader(response.fp)
            # HTTPResponse consumes only this wrapper's read/readline/close methods.
            response.fp = cast("io.BufferedReader[Any]", reader)
            parts = urlsplit(target.url)
            path = parts.path + ("?" + parts.query if parts.query else "")
            host = "[" + target.hostname + "]" if ":" in target.hostname else target.hostname
            connection.sendall(
                (
                    "GET "
                    + path
                    + " HTTP/1.1\r\nHost: "
                    + host
                    + "\r\nAccept: application/json\r\nAccept-Encoding: identity\r\nConnection: close\r\nUser-Agent: CodeSpyglass-Web/1.0\r\n\r\n"
                ).encode("ascii")
            )
            response.begin()
            reader.headers_done = True
            headers = {key.lower(): value for key, value in response.getheaders()}
            if response.status in {301, 302, 303, 307, 308}:
                if hop >= max_redirects or not headers.get("location"):
                    raise PublicURLRejected("redirect_limit")
                current = normalize_public_url(
                    urljoin(target.url, headers["location"]), allow_query=allow_query
                )
                continue
            body = response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise PublicURLRejected("response_limit")
            _remaining(deadline)
            if response.length is not None and response.length > 0:
                raise PublicURLRejected("incomplete_response")
            return PublicResponse(target.url, response.status, headers, body)
        except (OSError, http.client.HTTPException):
            raise PublicURLRejected("response_unavailable") from None
        finally:
            if timer is not None:
                timer.cancel()
            try:
                if response is not None:
                    response.close()
            finally:
                _close_socket(connection)
    raise PublicURLRejected("redirect_limit")


@dataclass(frozen=True)
class ProxyLimits:
    total_seconds: float = 120.0
    max_connections: int = 512
    max_requests: int = 512
    concurrency: int = 32
    max_total_bytes: int = 128 * 1024 * 1024
    max_stream_bytes: int = 16 * 1024 * 1024

    def __post_init__(self) -> None:
        if (
            not 0 < self.total_seconds <= 600
            or any(
                type(value) is not int or value <= 0
                for value in (
                    self.max_connections,
                    self.max_requests,
                    self.concurrency,
                    self.max_total_bytes,
                    self.max_stream_bytes,
                )
            )
            or self.concurrency > 64
            or self.max_connections > 4096
            or self.max_requests > 4096
            or self.max_total_bytes > 512 * 1024 * 1024
            or self.max_stream_bytes > 64 * 1024 * 1024
        ):
            raise ValueError("Unsupported public proxy limits")


@dataclass
class _ProxyBudget:
    limits: ProxyLimits
    deadline: float = field(init=False)
    lock: threading.Lock = field(default_factory=threading.Lock)
    sockets: set[socket.socket] = field(default_factory=set)
    reasons: Counter[str] = field(default_factory=Counter)
    connections: int = 0
    requests: int = 0
    active: int = 0
    forwarded: int = 0
    stopped: bool = False
    expired: bool = False

    def __post_init__(self) -> None:
        self.deadline = time.monotonic() + self.limits.total_seconds

    def deny(self, code: str) -> None:
        with self.lock:
            self.reasons[code] += 1
            if code == "deadline_reached":
                # Recorded before any socket is closed, so a closed connection implies the flag.
                self.expired = True

    def admit(self, connection: socket.socket) -> bool:
        with self.lock:
            if self.stopped or time.monotonic() >= self.deadline:
                self.reasons["deadline_reached"] += 1
                self.expired = True
                return False
            if (
                self.connections >= self.limits.max_connections
                or self.active >= self.limits.concurrency
            ):
                self.reasons["connection_limit"] += 1
                return False
            self.connections += 1
            self.active += 1
            self.sockets.add(connection)
            return True

    def request(self) -> None:
        with self.lock:
            if self.requests >= self.limits.max_requests:
                raise PublicURLRejected("request_limit")
            self.requests += 1

    def forward(self, amount: int, stream_bytes: int) -> None:
        with self.lock:
            if self.stopped or time.monotonic() >= self.deadline:
                raise PublicURLRejected("deadline_reached")
            if (
                stream_bytes > self.limits.max_stream_bytes
                or self.forwarded + amount > self.limits.max_total_bytes
            ):
                raise PublicURLRejected("byte_limit")
            self.forwarded += amount

    def stop(self, *, expired: bool = False) -> None:
        with self.lock:
            self.stopped = True
            self.expired = self.expired or expired
            connections = list(self.sockets)
        for connection in connections:
            _close_socket(connection)


def _read_proxy_request(
    connection: socket.socket, deadline: float
) -> tuple[str, str, dict[str, str]]:
    data = b""
    while b"\r\n\r\n" not in data:
        connection.settimeout(min(10.0, _remaining(deadline)))
        block = connection.recv(min(4096, MAX_HEADER_BYTES + 1 - len(data)))
        if not block:
            raise PublicURLRejected("invalid_request")
        data += block
        if len(data) > MAX_HEADER_BYTES:
            raise PublicURLRejected("header_limit")
    head, tail = data.split(b"\r\n\r\n", 1)
    if tail:
        raise PublicURLRejected("request_body_not_supported")
    try:
        lines = head.decode("iso-8859-1").split("\r\n")
        method, target, version = lines[0].split(" ")
        target.encode("ascii")
    except (ValueError, UnicodeError):
        raise PublicURLRejected("invalid_request") from None
    if version not in {"HTTP/1.0", "HTTP/1.1"} or method not in {
        "GET",
        "HEAD",
        "OPTIONS",
        "CONNECT",
    }:
        raise PublicURLRejected("method_not_supported")
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" not in line or line.startswith((" ", "\t")):
            raise PublicURLRejected("invalid_header")
        name, value = line.split(":", 1)
        name, value = name.lower(), value.strip(" ")
        if (
            not _HEADER_NAME.fullmatch(name)
            or name in headers
            or any(ord(char) < 32 or ord(char) == 127 for char in value)
        ):
            raise PublicURLRejected("invalid_header")
        headers[name] = value
    if _AUTH_HEADERS.intersection(headers):
        raise PublicURLRejected("credentials_not_supported")
    if (
        "transfer-encoding" in headers
        or headers.get("content-length", "0") != "0"
        or "upgrade" in headers
    ):
        raise PublicURLRejected("request_body_not_supported")
    return method, target, headers


class _ProxyHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        server = self.server
        assert isinstance(server, _ProxyServer)
        budget = server.budget
        client = self.request
        remote: socket.socket | None = None
        established = False
        try:
            budget.request()
            method, requested, headers = _read_proxy_request(client, budget.deadline)
            if method == "CONNECT":
                if "/" in requested or "?" in requested or "#" in requested or "@" in requested:
                    raise PublicURLRejected("invalid_connect")
                target = resolve_public_target(
                    "https://" + requested + "/", deadline=budget.deadline
                )
            else:
                target = resolve_public_target(
                    requested, allow_query=True, deadline=budget.deadline
                )
                if target.scheme != "http":
                    raise PublicURLRejected("https_requires_connect")
            remote = _connect_pinned(
                target, budget.deadline, tls=method != "CONNECT" and target.scheme == "https"
            )
            with budget.lock:
                budget.sockets.add(remote)
            stream_bytes = 0
            if method == "CONNECT":
                client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                established = True
            else:
                parts = urlsplit(target.url)
                path = parts.path + ("?" + parts.query if parts.query else "")
                host = "[" + target.hostname + "]" if ":" in target.hostname else target.hostname
                forbidden = (
                    _HOP_HEADERS
                    | _AUTH_HEADERS
                    | {"host", "content-length", "referer"}
                    | {item.strip().lower() for item in headers.get("connection", "").split(",")}
                )
                forwarded = [
                    method + " " + path + " HTTP/1.1",
                    "Host: " + host,
                    "Connection: close",
                ]
                forwarded.extend(
                    name + ": " + value for name, value in headers.items() if name not in forbidden
                )
                packet = ("\r\n".join(forwarded) + "\r\n\r\n").encode("iso-8859-1")
                stream_bytes = len(packet)
                budget.forward(len(packet), stream_bytes)
                remote.sendall(packet)
                established = True
            inputs = [client, remote] if method == "CONNECT" else [remote]
            while inputs:
                remaining = _remaining(budget.deadline)
                timeout = min(10.0, remaining)
                readable, _, _ = select.select(inputs, [], [], timeout)
                if not readable:
                    # A wait bounded by the deadline may end before time.monotonic() reaches it
                    # (coarse clocks), so classify by what bounded the wait, not by the clock.
                    raise PublicURLRejected(
                        "deadline_reached" if remaining <= 10.0 else "stream_timeout"
                    )
                for source in readable:
                    source.settimeout(min(10.0, _remaining(budget.deadline)))
                    block = source.recv(65_536)
                    if not block:
                        return
                    stream_bytes += len(block)
                    budget.forward(len(block), stream_bytes)
                    destination = remote if source is client else client
                    destination.settimeout(min(10.0, _remaining(budget.deadline)))
                    destination.sendall(block)
        except PublicURLRejected as exc:
            budget.deny(exc.code)
            if not established:
                try:
                    client.sendall(
                        b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                    )
                    _finish_rejected_client(client, budget.deadline)
                except OSError:
                    pass
        except (OSError, ValueError):
            budget.deny("connection_unavailable")
        finally:
            _close_socket(client)
            if remote is not None:
                _close_socket(remote)
            with budget.lock:
                budget.active -= 1
                budget.sockets.discard(client)
                if remote is not None:
                    budget.sockets.discard(remote)


class _ProxyServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    block_on_close = False
    allow_reuse_address = False

    def __init__(self, budget: _ProxyBudget) -> None:
        self.budget = budget
        super().__init__(("127.0.0.1", 0), _ProxyHandler)

    def verify_request(
        self, request: socket.socket | tuple[bytes, socket.socket], client_address: Any
    ) -> bool:
        return isinstance(request, socket.socket) and self.budget.admit(request)

    def handle_error(self, request: Any, client_address: Any) -> None:
        # socketserver's default traceback may include untrusted request data.
        self.budget.deny("proxy_internal_error")


class PublicWebProxy:
    """Ephemeral loopback-only forward proxy; no production private-target bypass."""

    def __init__(self, limits: ProxyLimits | None = None) -> None:
        self.limits = limits or ProxyLimits()
        self._budget: _ProxyBudget | None = None
        self._server: _ProxyServer | None = None
        self._thread: threading.Thread | None = None
        self._timer: threading.Timer | None = None

    @property
    def url(self) -> str:
        if self._server is None:
            raise RuntimeError("Public web proxy is not running")
        return "http://127.0.0.1:" + str(self._server.server_address[1])

    def __enter__(self) -> Self:
        if self._server is not None:
            raise RuntimeError("Public web proxy is already running")
        self._budget = _ProxyBudget(self.limits)
        self._server = _ProxyServer(self._budget)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
            name="codespyglass-public-proxy",
        )
        self._thread.start()

        def expire() -> None:
            if self._budget is not None:
                self._budget.stop(expired=True)

        self._timer = threading.Timer(self.limits.total_seconds, expire)
        self._timer.daemon = True
        self._timer.start()
        return self

    def stats(self) -> dict[str, Any]:
        if self._budget is None:
            return {
                "policy_version": POLICY_VERSION,
                "connections": 0,
                "requests": 0,
                "bytes_forwarded": 0,
                "blocked": 0,
                "reason_codes": {},
            }
        with self._budget.lock:
            return {
                "policy_version": POLICY_VERSION,
                "connections": self._budget.connections,
                "requests": self._budget.requests,
                "bytes_forwarded": self._budget.forwarded,
                "blocked": sum(self._budget.reasons.values()),
                "reason_codes": dict(sorted(self._budget.reasons.items())),
                "deadline_reached": self._budget.expired
                or time.monotonic() >= self._budget.deadline,
            }

    def close(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        if self._budget is not None:
            self._budget.stop()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=1)

    def __exit__(self, *args: object) -> None:
        self.close()
