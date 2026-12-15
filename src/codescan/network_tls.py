"""Verified, per-connection TLS using the operating system's trusted roots.

Use the host's existing trust policy, including enterprise-installed authorities,
without injecting into ssl, changing trust stores or accepting invalid peers.
"""

from __future__ import annotations

import ssl

import truststore


def client_tls_context() -> ssl.SSLContext:
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    return context
