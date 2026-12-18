"""Verified, per-connection TLS using the operating system's trusted roots.

Use the host's existing trust policy, including enterprise-installed authorities,
without injecting into ssl, changing trust stores or accepting invalid peers.
"""

from __future__ import annotations

import ssl
import urllib.error
import urllib.request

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
    "the TLS handshake with the server did not complete (check the network's TLS "
    "configuration and any TLS-inspection proxy)."
)


def tls_failure_message(service: str, error: BaseException) -> str | None:
    """A sanitized reason when ``error`` is a TLS failure, else None.

    ``urllib`` wraps handshake errors in ``URLError``; the raw ``ssl`` error is
    accepted too. The underlying message (which can name hosts) is never copied.
    """
    reason = error.reason if isinstance(error, urllib.error.URLError) else error
    if isinstance(reason, ssl.SSLCertVerificationError):
        return f"{service} request failed: {_CERTIFICATE_UNVERIFIED}"
    if isinstance(reason, ssl.SSLError):
        return f"{service} request failed: {_HANDSHAKE_FAILED}"
    return None


def https_handler() -> urllib.request.HTTPSHandler:
    """An opener handler that verifies peers against the operating system's roots."""
    return urllib.request.HTTPSHandler(context=client_tls_context())
