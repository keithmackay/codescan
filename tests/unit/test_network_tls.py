"""Native trust must accept explicitly trusted peers and reject invalid ones."""

from __future__ import annotations

import socket
import ssl
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from codespyglass.network_tls import client_tls_context


def test_native_context_keeps_peer_verification_without_global_injection() -> None:
    original = ssl.SSLContext
    context = client_tls_context()
    assert context.check_hostname
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
    assert ssl.SSLContext is original


def test_native_trust_enforces_certificate_and_hostname(tmp_path: Path) -> None:
    now = datetime.now(UTC)
    authority_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    authority_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "CodeSpyglass fixture CA")])
    authority = (
        x509.CertificateBuilder()
        .subject_name(authority_name)
        .issuer_name(authority_name)
        .public_key(authority_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(False, False, False, False, False, True, True, None, None), critical=True
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(authority_key.public_key()), critical=False
        )
        .sign(authority_key, hashes.SHA256())
    )
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "fixture.example")]))
        .issuer_name(authority_name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("fixture.example")]), critical=False
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(
            x509.KeyUsage(True, False, True, False, False, False, False, None, None), critical=True
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(authority_key.public_key()),
            critical=False,
        )
        .sign(authority_key, hashes.SHA256())
    )
    authority_pem = authority.public_bytes(serialization.Encoding.PEM)
    certificate_file, key_file = tmp_path / "fixture.pem", tmp_path / "fixture.key"
    certificate_file.write_bytes(
        certificate.public_bytes(serialization.Encoding.PEM) + authority_pem
    )
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(certificate_file, key_file)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(3)
    listener.settimeout(10)

    def serve() -> None:
        for _ in range(3):
            try:
                connection, _ = listener.accept()
                with connection:
                    try:
                        with server_context.wrap_socket(connection, server_side=True) as secure:
                            secure.sendall(b"ok")
                    except ssl.SSLError:
                        pass
            except OSError:
                return

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()

    def connect(context: ssl.SSLContext, hostname: str) -> bytes:
        with (
            socket.create_connection(listener.getsockname(), timeout=5) as raw,
            context.wrap_socket(raw, server_hostname=hostname) as secure,
        ):
            return secure.recv(2)

    try:
        with pytest.raises(ssl.SSLCertVerificationError):
            connect(client_tls_context(), "fixture.example")
        trusted = client_tls_context()
        trusted.load_verify_locations(cadata=authority_pem.decode("ascii"))
        assert connect(trusted, "fixture.example") == b"ok"
        with pytest.raises(ssl.SSLCertVerificationError):
            connect(trusted, "wrong.example")
    finally:
        listener.close()
        thread.join(timeout=5)
    assert not thread.is_alive()
