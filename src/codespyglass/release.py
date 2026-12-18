"""Strict release contracts; authenticated metadata never supplies shell commands.

Development manifests are deliberately rejected by production verification defaults.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

SCHEMA_VERSION = "1.0"
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_ARTIFACT_BYTES = 2 * 1024 * 1024 * 1024
PLATFORMS = frozenset(
    {
        "windows-x86_64",
        "windows-aarch64",
        "macos-x86_64",
        "macos-aarch64",
        "linux-x86_64",
        "linux-aarch64",
        "linux-musl-x86_64",
        "linux-musl-aarch64",
    }
)
COMPONENT_IDS = frozenset(
    {
        "core",
        "uv",
        "python",
        "node",
        "website-tools",
        "chromium",
        "git",
        "osv",
        "gitleaks",
        "scc",
        "ruff",
        "bandit",
        "hadolint",
    }
)
PROFILES = frozenset({"core", "static", "website", "history"})
KINDS = frozenset({"application", "runtime", "tool", "browser", "package_lock"})
PROBES = frozenset(
    {
        "codespyglass_version",
        # Manifests published before the rename name the same probe this way.
        "codescan_version",
        "uv_version",
        "python_version",
        "node_version",
        "website_runtime",
        "chromium_version",
        "git_version",
        "native_tool_version",
    }
)
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,95}\Z")
_KEY_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_REVISION = re.compile(r"[a-f0-9]{40}\Z")


class ReleaseError(ValueError):
    """Only static messages cross the release boundary; untrusted values stay private."""


def _fields(value: object, names: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != names:
        raise ReleaseError("Release metadata fields do not match the contract.")
    return value


def _text(value: object, pattern: re.Pattern[str] = _VERSION) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ReleaseError("Release metadata contains an invalid public identifier.")
    return value


def _enum(value: object, allowed: frozenset[str] | set[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise ReleaseError("Release metadata contains an unsupported capability.")
    return value


def _integer(value: object, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ReleaseError("Release metadata contains an invalid bounded integer.")
    return value


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value):
        raise ReleaseError("Release timestamps must use whole-second UTC values.")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise ReleaseError("Release timestamps are invalid.") from None


def _relative(value: object) -> str:
    if not isinstance(value, str) or len(value) > 240:
        raise ReleaseError("Release entrypoint must be a safe relative path.")
    parts = value.split("/")
    if not parts or any(
        not re.fullmatch(r"[A-Za-z0-9_.-]+", part) or part in {".", ".."} for part in parts
    ):
        raise ReleaseError("Release entrypoint must be a safe relative path.")
    return value


def _url(value: object) -> str:
    if not isinstance(value, str) or len(value) > 2048 or any(ord(c) < 33 for c in value):
        raise ReleaseError("Release source must be an approved HTTPS artifact URL.")
    try:
        parsed = urlsplit(value)
        valid = (
            parsed.scheme == "https"
            and parsed.hostname
            and parsed.username is None
            and parsed.password is None
            and parsed.port in {None, 443}
            and not parsed.query
            and not parsed.fragment
            and parsed.path.startswith("/")
        )
    except ValueError:
        valid = False
    if not valid:
        raise ReleaseError("Release source must be an approved HTTPS artifact URL.")
    return value


def _strings(value: object, allowed: frozenset[str], maximum: int) -> tuple[str, ...]:
    if (
        not isinstance(value, list)
        or len(value) > maximum
        or not all(isinstance(item, str) and item in allowed for item in value)
        or len(value) != len(set(value))
    ):
        raise ReleaseError("Release metadata contains invalid or duplicate capabilities.")
    return tuple(value)


@dataclass(frozen=True)
class ComponentSpec:
    schema_version: str
    id: str
    version: str
    platform: str
    kind: str
    archive_format: str
    download_url: str
    sha256: str
    size_bytes: int
    entrypoint: str
    license: str
    dependencies: tuple[str, ...]
    network_mode: str
    readiness_probe: str

    @classmethod
    def from_dict(cls, value: object) -> ComponentSpec:
        row = _fields(value, set(cls.__dataclass_fields__))
        if row["schema_version"] != SCHEMA_VERSION:
            raise ReleaseError("Release component capability is unsupported.")
        return cls(
            SCHEMA_VERSION,
            _enum(row["id"], COMPONENT_IDS),
            _text(row["version"]),
            _enum(row["platform"], PLATFORMS | {"any"}),
            _enum(row["kind"], KINDS),
            _enum(row["archive_format"], {"zip", "tar.gz", "file", "wheel"}),
            _url(row["download_url"]),
            _text(row["sha256"], _DIGEST),
            _integer(row["size_bytes"], 1, MAX_ARTIFACT_BYTES),
            _relative(row["entrypoint"]),
            _text(row["license"]),
            _strings(row["dependencies"], COMPONENT_IDS, 16),
            _enum(row["network_mode"], {"none", "prepare_only", "analysis_opt_in"}),
            _enum(row["readiness_probe"], PROBES),
        )

    def to_dict(self) -> dict[str, Any]:
        row = asdict(self)
        row["dependencies"] = list(self.dependencies)
        return row


@dataclass(frozen=True)
class PlatformCapability:
    id: str
    status: str
    profiles: tuple[str, ...]

    @classmethod
    def from_dict(cls, value: object) -> PlatformCapability:
        row = _fields(value, {"id", "status", "profiles"})
        identifier = _enum(row["id"], PLATFORMS)
        status = _enum(row["status"], {"candidate", "verified", "unsupported"})
        profiles = _strings(row["profiles"], PROFILES, 4)
        if (row["status"] == "unsupported" and profiles) or (
            row["status"] == "verified" and not profiles
        ):
            raise ReleaseError("Release platform support is inconsistent.")
        return cls(identifier, status, profiles)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "status": self.status, "profiles": list(self.profiles)}


@dataclass(frozen=True)
class ReleaseManifest:
    schema_version: str
    release_id: str
    channel: str
    sequence: int
    created_at: str
    expires_at: str
    source_revision: str
    source_tree_sha256: str
    platforms: tuple[PlatformCapability, ...]
    components: tuple[ComponentSpec, ...]

    @classmethod
    def from_dict(cls, value: object) -> ReleaseManifest:
        row = _fields(value, set(cls.__dataclass_fields__))
        if row["schema_version"] != SCHEMA_VERSION:
            raise ReleaseError("Release version or channel is unsupported.")
        channel = _enum(row["channel"], {"development", "preview", "stable"})
        created, expires = _timestamp(row["created_at"]), _timestamp(row["expires_at"])
        if not created < expires <= created + timedelta(days=366):
            raise ReleaseError("Release validity interval is invalid.")
        if (
            not isinstance(row["platforms"], list)
            or not 1 <= len(row["platforms"]) <= 8
            or not isinstance(row["components"], list)
            or not 1 <= len(row["components"]) <= 128
        ):
            raise ReleaseError("Release capability lists are invalid.")
        platforms = tuple(PlatformCapability.from_dict(item) for item in row["platforms"])
        components = tuple(ComponentSpec.from_dict(item) for item in row["components"])
        if len({item.id for item in platforms}) != len(platforms) or len(
            {(item.id, item.platform) for item in components}
        ) != len(components):
            raise ReleaseError("Release capability identifiers are duplicated.")
        for component in components:
            if component.id in component.dependencies or any(
                not any(
                    other.id == dependency and other.platform in {component.platform, "any"}
                    for other in components
                )
                for dependency in component.dependencies
            ):
                raise ReleaseError("Release component dependencies are unavailable.")
        for platform_id in PLATFORMS:
            relevant = [item for item in components if item.platform in {platform_id, "any"}]
            if len({item.id for item in relevant}) != len(relevant):
                raise ReleaseError("Release components overlap for a platform.")
            graph = {item.id: item.dependencies for item in relevant}
            completed: set[str] = set()

            def visit(
                identifier: str,
                pending: frozenset[str],
                graph: dict[str, tuple[str, ...]],
                completed: set[str],
            ) -> None:
                if identifier in pending:
                    raise ReleaseError("Release component dependencies contain a cycle.")
                if identifier in completed:
                    return
                for dependency in graph.get(identifier, ()):
                    visit(dependency, pending | {identifier}, graph, completed)
                completed.add(identifier)

            for identifier in graph:
                visit(identifier, frozenset(), graph, completed)
        result = cls(
            SCHEMA_VERSION,
            _text(row["release_id"]),
            channel,
            _integer(row["sequence"], 1, 2**53 - 1),
            row["created_at"],
            row["expires_at"],
            _text(row["source_revision"], _REVISION),
            _text(row["source_tree_sha256"], _DIGEST),
            platforms,
            components,
        )
        for platform in platforms:
            if platform.status == "verified":
                required = {"core", "uv", "python"}
                if "website" in platform.profiles:
                    required |= {"node", "website-tools", "chromium"}
                if "history" in platform.profiles:
                    required.add("git")
                if any(
                    not any(
                        item.id == name and item.platform in {platform.id, "any"}
                        for item in components
                    )
                    for name in required
                ):
                    raise ReleaseError(
                        "Verified profiles require their reviewed component artifacts."
                    )
        return result

    def component(self, component_id: str, platform: str) -> ComponentSpec:
        matches = [
            item
            for item in self.components
            if item.id == component_id and item.platform in {platform, "any"}
        ]
        if len(matches) != 1:
            raise ReleaseError("No unique reviewed component matches this platform.")
        return matches[0]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "release_id": self.release_id,
            "channel": self.channel,
            "sequence": self.sequence,
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "source_revision": self.source_revision,
            "source_tree_sha256": self.source_tree_sha256,
            "platforms": [item.to_dict() for item in self.platforms],
            "components": [item.to_dict() for item in self.components],
        }


def canonical_manifest_bytes(manifest: ReleaseManifest) -> bytes:
    return json.dumps(
        manifest.to_dict(),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("ascii")


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ReleaseError("Release JSON contains duplicate fields.")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ReleaseError("Release JSON contains nonfinite values.")


def _parse(raw: bytes) -> object:
    if not raw or len(raw) > MAX_MANIFEST_BYTES:
        raise ReleaseError("Release metadata exceeds its size limit.")
    try:
        return json.loads(
            raw.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_reject_constant
        )
    except (UnicodeError, ValueError, RecursionError):
        raise ReleaseError("Release metadata is not valid bounded JSON.") from None


def _policy(
    manifest: ReleaseManifest,
    now: datetime,
    minimum_sequence: int,
    allow_development: bool,
    purpose: Literal["install", "cached", "rollback"],
) -> None:
    if now.tzinfo is None or now.utcoffset() != timedelta(0):
        raise ReleaseError("Release verification needs a UTC clock.")
    if purpose not in {"install", "cached", "rollback"}:
        raise ReleaseError("Release verification purpose is invalid.")
    if manifest.channel == "development" and not allow_development:
        raise ReleaseError("Development releases cannot authorize a production installation.")
    if purpose == "install":
        if _timestamp(manifest.expires_at) <= now:
            raise ReleaseError("New release metadata has expired.")
        if _timestamp(manifest.created_at) > now + timedelta(minutes=5):
            raise ReleaseError("Release metadata is newer than the verified clock.")
        if manifest.sequence < minimum_sequence:
            raise ReleaseError("New release metadata is older than the trusted sequence.")


def load_release_manifest(
    raw: bytes,
    expected_sha256: str,
    *,
    now: datetime | None = None,
    minimum_sequence: int = 0,
    allow_development: bool = False,
    purpose: Literal["install", "cached", "rollback"] = "install",
) -> ReleaseManifest:
    """Initial pinned metadata; cached/rollback requires a previously verified local receipt."""
    if not _DIGEST.fullmatch(expected_sha256) or not hmac.compare_digest(
        hashlib.sha256(raw).hexdigest(), expected_sha256
    ):
        raise ReleaseError("Release manifest digest verification failed.")
    manifest = ReleaseManifest.from_dict(_parse(raw))
    _policy(manifest, now or datetime.now(UTC), minimum_sequence, allow_development, purpose)
    return manifest


def verify_signed_manifest(
    raw: bytes,
    trusted_keys: Mapping[str, bytes],
    *,
    now: datetime | None = None,
    minimum_sequence: int = 0,
    allow_development: bool = False,
) -> ReleaseManifest:
    """Only pretrusted Ed25519 keys authorize updates; network metadata cannot add a key."""
    envelope = _fields(_parse(raw), {"signed", "signatures"})
    manifest = ReleaseManifest.from_dict(envelope["signed"])
    signatures = envelope["signatures"]
    if not isinstance(signatures, list) or not 1 <= len(signatures) <= 16:
        raise ReleaseError("Release signatures are invalid.")
    # Frozen bytes from the former product name: published signatures cover them.
    message = b"codescan-release-manifest-v1\x00" + canonical_manifest_bytes(manifest)
    verified = False
    for value in signatures:
        row = _fields(value, {"key_id", "signature"})
        key_id = _text(row["key_id"], _KEY_ID)
        if key_id not in trusted_keys:
            continue
        try:
            signature = base64.b64decode(row["signature"], validate=True)
            Ed25519PublicKey.from_public_bytes(trusted_keys[key_id]).verify(signature, message)
            verified = True
        except (ValueError, TypeError, InvalidSignature):
            continue
    if not verified:
        raise ReleaseError("Release signature verification failed.")
    _policy(manifest, now or datetime.now(UTC), minimum_sequence, allow_development, "install")
    return manifest
