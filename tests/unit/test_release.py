"""Release metadata is authenticated and validated before it can authorize code."""

import base64
import hashlib
import json
from copy import deepcopy
from datetime import UTC, datetime

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from codespyglass.release import (
    ComponentSpec,
    ReleaseError,
    ReleaseManifest,
    canonical_manifest_bytes,
    load_release_manifest,
    verify_signed_manifest,
)

NOW = datetime(2026, 12, 10, tzinfo=UTC)


@pytest.fixture
def component():
    return {
        "schema_version": "1.0",
        "id": "core",
        "version": "0.1.0-dev.1",
        "platform": "any",
        "kind": "application",
        "archive_format": "zip",
        "download_url": "https://github.com/keithmackay/codespyglass/releases/download/0.1.0-dev.1/core.zip",
        "sha256": hashlib.sha256(b"authored inert fixture").hexdigest(),
        "size_bytes": 22,
        "entrypoint": "codespyglass.sh",
        "license": "LicenseRef-CodeSpyglass-Proprietary",
        "dependencies": [],
        "network_mode": "prepare_only",
        "readiness_probe": "codespyglass_version",
    }


@pytest.fixture
def manifest(component):
    return {
        "schema_version": "1.0",
        "release_id": "0.1.0-dev.1",
        "channel": "development",
        "sequence": 1,
        "created_at": "2026-12-09T00:00:00Z",
        "expires_at": "2027-01-09T00:00:00Z",
        "source_revision": "a" * 40,
        "source_tree_sha256": "b" * 64,
        "platforms": [{"id": "linux-x86_64", "status": "candidate", "profiles": ["core"]}],
        "components": [component],
    }


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def test_manifest_roundtrip_and_pinned_initial_load(manifest):
    raw = encode(manifest)
    result = load_release_manifest(
        raw, hashlib.sha256(raw).hexdigest(), now=NOW, allow_development=True
    )
    assert result.to_dict() == manifest
    assert result.component("core", "linux-x86_64").entrypoint == "codespyglass.sh"
    assert canonical_manifest_bytes(result) == raw
    assert ComponentSpec.from_dict(manifest["components"][0]).id == "core"


def test_development_metadata_cannot_authorize_a_production_install(manifest):
    raw = encode(manifest)
    with pytest.raises(ReleaseError, match="Development releases"):
        load_release_manifest(raw, hashlib.sha256(raw).hexdigest(), now=NOW)


def test_invalid_initial_digest_is_rejected_before_json_parsing():
    with pytest.raises(ReleaseError, match="digest"):
        load_release_manifest(b"PRIVATE_MALFORMED_SOURCE", "0" * 64, now=NOW)


@pytest.mark.parametrize(
    "change",
    [
        lambda x: x.update(secret="PRIVATE_MARKER"),
        lambda x: x.update(sequence=True),
        lambda x: x.update(source_revision="PRIVATE_MARKER"),
        lambda x: x.update(created_at="2026-12-09T00:00:00+01:00"),
        lambda x: x.update(expires_at="2026-12-01T00:00:00Z"),
        lambda x: x["components"][0].update(
            download_url="https://user:PRIVATE_MARKER@example.invalid/a"
        ),
        lambda x: x["components"][0].update(
            download_url="https://example.invalid/a?key=PRIVATE_MARKER"
        ),
        lambda x: x["components"][0].update(entrypoint="../private"),
        lambda x: x["components"][0].update(entrypoint="C:/private"),
        lambda x: x["components"][0].update(dependencies=["missing"]),
        lambda x: x["components"].append(deepcopy(x["components"][0])),
    ],
)
def test_invalid_metadata_has_static_secret_free_errors(manifest, change):
    change(manifest)
    with pytest.raises(ReleaseError) as error:
        ReleaseManifest.from_dict(manifest)
    assert "PRIVATE_MARKER" not in str(error.value)


@pytest.mark.parametrize(
    "raw", [b'{"schema_version":"1.0","schema_version":"other"}', b'{"number":NaN}', b"[]"]
)
def test_ambiguous_or_nonobject_json_is_rejected(raw):
    with pytest.raises(ReleaseError):
        load_release_manifest(raw, hashlib.sha256(raw).hexdigest(), now=NOW, allow_development=True)


def test_new_network_metadata_cannot_be_expired_or_replayed(manifest):
    raw = encode(manifest)
    digest = hashlib.sha256(raw).hexdigest()
    with pytest.raises(ReleaseError, match="expired"):
        load_release_manifest(
            raw, digest, now=datetime(2027, 2, 1, tzinfo=UTC), allow_development=True
        )
    with pytest.raises(ReleaseError, match="older"):
        load_release_manifest(raw, digest, now=NOW, minimum_sequence=2, allow_development=True)
    # A pinned, already verified local installation remains usable offline after expiry.
    assert (
        load_release_manifest(
            raw,
            digest,
            now=datetime(2027, 2, 1, tzinfo=UTC),
            purpose="cached",
            allow_development=True,
        ).release_id
        == manifest["release_id"]
    )


def test_signed_update_requires_an_existing_trusted_key_and_exact_content(manifest):
    key = Ed25519PrivateKey.generate()  # Ephemeral fixture; no key is persisted or published.
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    message = b"codescan-release-manifest-v1\x00" + encode(manifest)
    envelope = {
        "signed": manifest,
        "signatures": [
            {"key_id": "test-key", "signature": base64.b64encode(key.sign(message)).decode()}
        ],
    }
    assert (
        verify_signed_manifest(
            encode(envelope), {"test-key": public}, now=NOW, allow_development=True
        ).release_id
        == manifest["release_id"]
    )
    envelope["signed"]["sequence"] = 2
    with pytest.raises(ReleaseError, match="signature"):
        verify_signed_manifest(
            encode(envelope), {"test-key": public}, now=NOW, allow_development=True
        )
    with pytest.raises(ReleaseError):
        verify_signed_manifest(encode(envelope), {}, now=NOW, allow_development=True)


def test_component_cycles_and_overlapping_platforms_are_rejected(manifest):
    other = deepcopy(manifest["components"][0])
    other["id"] = "uv"
    other["dependencies"] = ["core"]
    manifest["components"][0]["dependencies"] = ["uv"]
    manifest["components"].append(other)
    with pytest.raises(ReleaseError, match="cycle"):
        ReleaseManifest.from_dict(manifest)
    other["id"] = "core"
    other["dependencies"] = []
    other["platform"] = "linux-x86_64"
    manifest["components"][0]["dependencies"] = []
    with pytest.raises(ReleaseError, match="overlap"):
        ReleaseManifest.from_dict(manifest)


def test_nonstring_capability_and_oversized_integer_have_static_errors(manifest):
    manifest["components"][0]["id"] = ["PRIVATE_MARKER"]
    with pytest.raises(ReleaseError) as error:
        ReleaseManifest.from_dict(manifest)
    assert "PRIVATE_MARKER" not in str(error.value)
    raw = b'{"number":' + b"1" * 5000 + b"}"
    with pytest.raises(ReleaseError):
        load_release_manifest(raw, hashlib.sha256(raw).hexdigest(), now=NOW, allow_development=True)
