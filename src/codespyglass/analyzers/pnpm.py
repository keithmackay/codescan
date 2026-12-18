"""Bounded, inert pnpm lockfile inventory without running a package manager.

The supported v5/v6/v9 package-key forms follow pnpm's format documentation:
https://github.com/pnpm/spec/blob/master/lockfile/5.md
https://github.com/pnpm/pnpm/blob/main/pnpm/docs/lockfile-format.md
https://pnpm.io/lockfile
"""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from codespyglass.analyzers.dependencies import Dependency

MAX_LOCKFILE_BYTES = 20 * 1024 * 1024
MAX_YAML_NODES = 500_000
MAX_YAML_DEPTH = 64
MAX_DOCUMENTS = 2
MAX_PACKAGE_RECORDS = 100_000
MAX_COORDINATE_CHARS = 16_384
SUPPORTED_LOCKFILE_VERSIONS = frozenset(
    {"5", "5.0", "5.1", "5.2", "5.3", "5.4", "6", "6.0", "9", "9.0"}
)
_NAME_PART = r"[A-Za-z0-9][A-Za-z0-9._~-]*"
_PACKAGE_NAME = re.compile(rf"(?:@{_NAME_PART}/)?{_NAME_PART}\Z", re.ASCII)
_SEMVER = re.compile(
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-(?P<pre>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?\Z",
    re.ASCII,
)
_GROUPS = (
    "dependencies",
    "devDependencies",
    "optionalDependencies",
    "configDependencies",
    "packageManagerDependencies",
)


@dataclass
class _Frame:
    value: dict[str, Any] | list[Any]
    key: str | None = None


def _read_lockfile(path: Path) -> bytes:
    descriptor = os.open(
        path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    )
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("pnpm source is not a regular file")
        data = stream.read(MAX_LOCKFILE_BYTES + 1)
    if len(data) > MAX_LOCKFILE_BYTES or b"\x00" in data:
        raise ValueError("pnpm lockfile is binary or oversized")
    return data


def _documents(data: bytes) -> list[dict[str, Any]]:
    """Construct only plain containers/strings from a bounded YAML event stream."""
    yaml = import_module("yaml")
    frames: list[_Frame] = []
    roots: list[Any] = []
    count = 0
    documents = 0

    def attach(value: Any) -> None:
        if not frames:
            roots.append(value)
            return
        frame = frames[-1]
        if isinstance(frame.value, list):
            frame.value.append(value)
        elif frame.key is None:
            if not isinstance(value, str) or value == "<<" or value in frame.value:
                raise ValueError("pnpm mapping key is duplicate or unsupported")
            frame.key = value
        else:
            frame.value[frame.key] = value
            frame.key = None

    try:
        for event in yaml.parse(data.decode("utf-8-sig"), Loader=yaml.SafeLoader):
            kind = type(event).__name__
            if kind == "AliasEvent" or getattr(event, "anchor", None) is not None:
                raise ValueError("pnpm aliases and anchors are unsupported")
            if getattr(event, "tag", None) is not None:
                raise ValueError("pnpm explicit YAML tags are unsupported")
            if kind == "DocumentStartEvent":
                documents += 1
                if documents > MAX_DOCUMENTS:
                    raise ValueError("pnpm document count limit exceeded")
            elif kind in {"MappingStartEvent", "SequenceStartEvent", "ScalarEvent"}:
                count += 1
                if count > MAX_YAML_NODES or len(frames) > MAX_YAML_DEPTH:
                    raise ValueError("pnpm YAML complexity limit exceeded")
                if kind == "ScalarEvent":
                    attach(str(event.value))
                else:
                    container: dict[str, Any] | list[Any] = (
                        {} if kind == "MappingStartEvent" else []
                    )
                    attach(container)
                    frames.append(_Frame(container))
            elif kind in {"MappingEndEvent", "SequenceEndEvent"}:
                frame = frames.pop()
                if frame.key is not None:
                    raise ValueError("pnpm mapping value is unavailable")
        if not roots or any(not isinstance(root, dict) for root in roots):
            raise ValueError("pnpm lockfile requires mapping documents")
    except Exception:  # noqa: BLE001 - third-party YAML diagnostics may expose source literals
        raise ValueError("pnpm YAML is malformed, unsafe or exceeds limits") from None
    return roots


def _mapping(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TypeError("pnpm section requires a mapping")
    return value


def _name(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 214 or not _PACKAGE_NAME.fullmatch(value):
        raise ValueError("pnpm package name is unavailable or unsupported")
    return value


def _version(value: str) -> bool:
    parsed = _SEMVER.fullmatch(value)
    return parsed is not None and not any(
        part.isdigit() and len(part) > 1 and part.startswith("0")
        for part in (parsed["pre"] or "").split(".")
    )


def _without_context(value: str, major: int) -> str:
    if len(value) > MAX_COORDINATE_CHARS:
        raise ValueError("pnpm coordinate length limit exceeded")
    start = value.find("(")
    if start >= 0:
        depth = 0
        for character in value[start:]:
            if character == "(":
                depth += 1
            elif character == ")":
                depth -= 1
            elif depth == 0:
                raise ValueError("pnpm peer-context suffix is malformed")
            if depth < 0 or depth > MAX_YAML_DEPTH:
                raise ValueError("pnpm peer-context nesting is unsupported")
        if depth:
            raise ValueError("pnpm peer-context suffix is incomplete")
        value = value[:start]
    if major == 5 and "_" in value:
        value, suffix = value.split("_", 1)
        if not suffix:
            raise ValueError("pnpm peer-context suffix is empty")
    if "/variants/" in value:
        value, variant = value.split("/variants/", 1)
        if not variant or "/" in variant:
            raise ValueError("pnpm platform variant is malformed")
    return value


def _non_registry_kind(value: str) -> str | None:
    lower = value.casefold()
    for prefix in ("workspace:", "link:", "file:", "directory:", "runtime:"):
        if lower.startswith(prefix):
            return prefix[:-1]
    if lower.startswith(("git:", "git+", "git@", "github:", "gitlab:", "bitbucket:", "ssh:")):
        return "git"
    if lower.startswith(("http:", "https:", "ftp:", "tarball:")):
        return "tarball"
    return None


def _key_coordinate(key: str, major: int) -> tuple[str, str, str]:
    if not isinstance(key, str) or not key or len(key) > MAX_COORDINATE_CHARS:
        raise ValueError("pnpm package key is malformed or oversized")
    standalone = _non_registry_kind(key)
    if standalone:
        return "non-registry-package", standalone + ":non-registry", "non_registry"
    key = key.removeprefix("/")
    first, slash, remainder = key.partition("/")
    if (
        slash
        and not first.startswith("@")
        and "@" not in first
        and ("." in first or ":" in first or first == "localhost")
        and ("/" in remainder if major == 5 else "@" in remainder)
    ):
        try:
            name, _, _ = _key_coordinate(remainder, major)
        except ValueError:
            name = "non-registry-package"
        return name, "registry:non-registry", "non_registry"
    name_pattern = rf"(?P<name>(?:@{_NAME_PART}/)?{_NAME_PART})"
    separator = "/" if major == 5 else "@"
    match = re.fullmatch(name_pattern + re.escape(separator) + r"(?P<version>.+)", key)
    if match is None:
        # Older files encode a nondefault registry host in the package key.
        first, separator, remainder = key.partition("/")
        if separator and ("." in first or ":" in first or first == "localhost"):
            try:
                name, _, _ = _key_coordinate(remainder, major)
            except ValueError:
                name = "non-registry-package"
            return name, "registry:non-registry", "non_registry"
        raise ValueError("pnpm package key format is unsupported")
    name = _name(match["name"])
    raw_version = match["version"]
    non_registry = _non_registry_kind(raw_version)
    if non_registry:
        return name, non_registry + ":non-registry", "non_registry"
    version = _without_context(raw_version, major)
    if _version(version):
        return name, version, "resolved"
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*:.+", version):
        return name, "registry:non-registry", "non_registry"
    raise ValueError("pnpm registry version is not an exact supported SemVer")


def _package_coordinate(
    key: str, details: dict[str, Any], major: int
) -> tuple[tuple[str, str, str], tuple[str, str, str]]:
    identity = _key_coordinate(key, major)
    name, version, kind = identity
    if "name" in details:
        explicit_name = _name(details["name"])
        if kind == "resolved" and explicit_name != name:
            raise ValueError("pnpm package identity is inconsistent")
        name = explicit_name
    if "version" in details and not isinstance(details["version"], str):
        raise ValueError("pnpm package version must be a string")
    if kind == "resolved" and details.get("version", version) != version:
        raise ValueError("pnpm package version is inconsistent")
    resolution = _mapping(details.get("resolution", {}))
    if "integrity" in resolution and not isinstance(resolution["integrity"], str):
        raise ValueError("pnpm package integrity must be a string")
    non_registry = None
    if "tarball" in resolution:
        if not isinstance(resolution["tarball"], str):
            raise ValueError("pnpm tarball reference must be a string")
        non_registry = "tarball"
    elif "repo" in resolution or resolution.get("type") == "git":
        non_registry = "git"
    elif "directory" in resolution or resolution.get("type") == "directory":
        non_registry = "file"
    elif any(field in resolution for field in ("type", "url", "registry")) or "id" in details:
        non_registry = "custom"
    elif resolution.get("revision", "0") != "0":
        non_registry = "registry-revision"
    if non_registry:
        version, kind = non_registry + ":non-registry", "non_registry"
    return identity, (name, version, kind)


def _references(document: dict[str, Any]) -> Iterator[tuple[str, str]]:
    containers = [document]
    if "importers" in document:
        containers.extend(_mapping(value) for value in _mapping(document["importers"]).values())
    for section in ("packages", "snapshots"):
        containers.extend(_mapping(value) for value in _mapping(document.get(section, {})).values())
    for container in containers:
        for group in _GROUPS:
            if group not in container:
                continue
            for name, value in _mapping(container[group]).items():
                _name(name)
                if isinstance(value, dict):
                    if "specifier" in value and not isinstance(value["specifier"], str):
                        raise ValueError("pnpm dependency specifier must be a string")
                    value = value.get("version")
                if not isinstance(value, str) or not value:
                    raise ValueError("pnpm resolved reference must be a string")
                yield name, value


def parse_pnpm_lock(path: Path, relative: str) -> list[Dependency]:
    """Read supported pnpm v5/v6/v9 inventories; never resolve or fetch packages."""
    from codespyglass.analyzers.dependencies import Dependency

    documents = _documents(_read_lockfile(path))
    found: set[Dependency] = set()
    records = 0
    for document in documents:
        lock_version = document.get("lockfileVersion")
        if not isinstance(lock_version, str) or lock_version not in SUPPORTED_LOCKFILE_VERSIONS:
            raise ValueError("pnpm lockfile version is unavailable or unsupported")
        major = int(lock_version.split(".", 1)[0])
        if len(documents) > 1 and major != 9:
            raise ValueError("pnpm multi-document layout is unsupported for this version")
        if not any(key in document for key in ("packages", "importers", "specifiers", *_GROUPS)):
            raise ValueError("pnpm lockfile has no supported inventory sections")
        for key in (
            "settings",
            "specifiers",
            "catalogs",
            "overrides",
            "patchedDependencies",
            "time",
        ):
            if key in document:
                _mapping(document[key])
        packages = _mapping(document.get("packages", {}))
        snapshots = _mapping(document.get("snapshots", {}))
        records += len(packages) + len(snapshots)
        if records > MAX_PACKAGE_RECORDS:
            raise ValueError("pnpm package record limit exceeded")
        identities: set[tuple[str, str, str]] = set()
        for key, value in packages.items():
            identity, coordinate = _package_coordinate(key, _mapping(value), major)
            identities.add(identity)
            found.add(Dependency("npm", *coordinate[:2], relative, coordinate[2]))
        for key, value in snapshots.items():
            _mapping(value)
            identity = _key_coordinate(key, major)
            if identity[2] == "resolved" and identity not in identities:
                raise ValueError("pnpm snapshot has no package metadata")
        for name, reference in _references(document):
            records += 1
            if records > MAX_PACKAGE_RECORDS:
                raise ValueError("pnpm reference record limit exceeded")
            non_registry = _non_registry_kind(reference)
            if non_registry:
                found.add(
                    Dependency(
                        "npm", name, non_registry + ":non-registry", relative, "non_registry"
                    )
                )
                continue
            npm_alias = reference.startswith("npm:")
            reference = reference.removeprefix("npm:")
            version = _without_context(reference, major)
            identity = (
                (name, version, "resolved")
                if _version(version)
                else _key_coordinate(reference, 6 if npm_alias else major)
            )
            if identity[2] == "resolved":
                if identity not in identities:
                    raise ValueError("pnpm dependency reference has no package metadata")
            else:
                found.add(Dependency("npm", identity[0], identity[1], relative, "non_registry"))
    return sorted(found)
