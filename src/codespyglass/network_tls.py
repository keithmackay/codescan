"""Verified, per-connection TLS using the operating system's trusted roots.

Use the host's existing trust policy, including enterprise-installed authorities,
without injecting into ssl, changing trust stores or accepting invalid peers.
"""

from __future__ import annotations

import random
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

import truststore


def client_tls_context() -> ssl.SSLContext:
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    return context


_CERTIFICATE_UNVERIFIED = (
    "the server's TLS certificate could not be verified against this computer's trusted "
    "roots (a TLS-inspection proxy may need its root certificate installed in the system "
    "trust store)."
)
_HANDSHAKE_FAILED = (
    "the TLS handshake with the server did not complete{after} (check the network's TLS "
    "configuration and any TLS-inspection proxy)."
)
_CONNECTION_RESET = "the connection to the server was reset{after}."

# Set on the exception urlopen_verified finally raises, so callers can say how many
# attempts were made without parsing messages.
_ATTEMPTS_ATTRIBUTE = "codespyglass_attempts"


def attempts_made(error: BaseException) -> int:
    """How many attempts ``urlopen_verified`` made before raising ``error`` (1 if unknown)."""
    attempts = getattr(error, _ATTEMPTS_ATTRIBUTE, 1)
    return attempts if isinstance(attempts, int) and attempts > 0 else 1


def _after(error: BaseException) -> str:
    attempts = attempts_made(error)
    return f" after {attempts} attempts" if attempts > 1 else ""


def tls_failure_message(service: str, error: BaseException) -> str | None:
    """A sanitized reason when ``error`` is a TLS failure, else None.

    ``urllib`` wraps handshake errors in ``URLError``; the raw ``ssl`` error is
    accepted too. The underlying message (which can name hosts) is never copied.
    A handshake failure, or a connection reset that was retried, says how many
    attempts were made.
    """
    reason = error.reason if isinstance(error, urllib.error.URLError) else error
    if isinstance(reason, ssl.SSLCertVerificationError):
        return f"{service} request failed: {_CERTIFICATE_UNVERIFIED}"
    if isinstance(reason, ssl.SSLError):
        return f"{service} request failed: {_HANDSHAKE_FAILED.format(after=_after(error))}"
    if isinstance(reason, ConnectionResetError) and attempts_made(error) > 1:
        return f"{service} request failed: {_CONNECTION_RESET.format(after=_after(error))}"
    return None


def https_handler() -> urllib.request.HTTPSHandler:
    """An opener handler that verifies peers against the operating system's roots."""
    return urllib.request.HTTPSHandler(context=client_tls_context())


MAX_ATTEMPTS = 4
RETRY_BASE_DELAY_SECONDS = 1.0
RETRY_MAX_DELAY_SECONDS = 8.0
_IDEMPOTENT_METHODS = frozenset({"GET", "HEAD"})
_sleep: Callable[[float], None] = time.sleep
_clock: Callable[[], float] = time.monotonic
_jitter: Callable[[], float] = random.random


def transient_connection_failure(error: BaseException) -> bool:
    """A TLS handshake failure or connection reset that a retry may clear.

    Certificate-verification failures, HTTP error responses and timeouts are not
    transient in this sense and are never retried.
    """
    if isinstance(error, urllib.error.HTTPError):
        return False
    reason = error.reason if isinstance(error, urllib.error.URLError) else error
    if isinstance(reason, ssl.SSLCertVerificationError):
        return False
    # http.client.RemoteDisconnected is a ConnectionResetError.
    return isinstance(reason, (ssl.SSLError, ConnectionResetError))


def retry_delay(retry: int) -> float:
    """The backoff before retry ``retry`` (1-based): 1 s, 2 s, 4 s, ... capped, with jitter.

    Jitter adds up to a quarter of the step, so a burst of clients does not retry in
    lockstep; the result never exceeds ``RETRY_MAX_DELAY_SECONDS``.
    """
    step = min(RETRY_BASE_DELAY_SECONDS * 2.0 ** (retry - 1), RETRY_MAX_DELAY_SECONDS)
    return min(step * (1 + 0.25 * _jitter()), RETRY_MAX_DELAY_SECONDS)


def urlopen_verified(
    request: urllib.request.Request, *, timeout: float, read_only: bool = False
) -> Any:
    """``urlopen`` with the OS trust store and bounded retries of transient failures.

    A TLS handshake failure or connection reset on GET/HEAD, or on a POST the caller
    marks ``read_only`` (a query such as GraphQL or WIQL), is retried up to
    ``MAX_ATTEMPTS`` attempts in all, with exponential backoff and jitter
    (``retry_delay``). A retry happens only while the request's time limit, counted
    from the first attempt, leaves room for the backoff; a sleep never runs past it.
    Anything else raises on the first failure. The raised error records how many
    attempts were made (``attempts_made``), which ``tls_failure_message`` reports.
    """
    retryable = read_only or request.get_method() in _IDEMPOTENT_METHODS
    started = _clock()
    attempt = 1
    while True:
        try:
            return urllib.request.urlopen(request, timeout=timeout, context=client_tls_context())
        except OSError as error:
            if not retryable or not transient_connection_failure(error):
                raise
            delay = retry_delay(attempt)
            if attempt >= MAX_ATTEMPTS or _clock() - started + delay >= timeout:
                setattr(error, _ATTEMPTS_ATTRIBUTE, attempt)
                raise
        _sleep(delay)
        attempt += 1
