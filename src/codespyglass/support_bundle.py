"""Strictly allowlisted local support previews; never uploads or archives a run.

Only public application identifiers, enumerated outcomes and bounded durations
are exported. Private target exclusions travel in memory, outside the mapping.
POSIX output uses private, directory-relative no-follow writes. Windows reuses
the private configuration writer's held-directory/reparse-point protections;
mode bits alone do not establish Windows ACL isolation.
"""

from __future__ import annotations

import html
import io
import json
import os
import platform
import secrets
import stat
import sys
import uuid
import zipfile
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from codespyglass import __version__
from codespyglass.assessment_models import (
    ERROR_CODES,
    NATIVE_TOOL_IDS,
    STAGE_STATES,
    VERSION,
    WEB_TOOL_IDS,
    AssessmentPlan,
    StageResult,
    now_utc,
    object_fields,
    string_tuple,
    validate_time,
)
from codespyglass.contact_config import (
    ContactConfigError,
    _close_windows_handles,
    _posix_parent,
    _windows_directory_handles,
    _windows_paths,
)
from codespyglass.legacy_names import LEGACY_COMPONENT_ID, LEGACY_RESULTS_VERSION_KEY

MAX_SUPPORT_STAGES = 1000
MAX_DURATION_MS = 366 * 24 * 60 * 60 * 1000
PUBLIC_STAGE_KINDS = (
    "repository",
    "native",
    "website",
    "prepare",
    "publication",
    "bootstrap",
    "other",
)
PUBLIC_COMPONENT_IDS = ("codespyglass", *NATIVE_TOOL_IDS, *WEB_TOOL_IDS)
OS_FAMILIES = ("windows", "macos", "linux", "other")
ARCHITECTURES = ("x86_64", "arm64", "x86", "arm", "other")
_FILENAMES = ("support.json", "support.html", "support.zip")
_MESSAGES = {
    "invalid_input": "Support information contains invalid or unsupported fields.",
    "invalid_output": "Choose a new absolute support folder outside every assessed project.",
    "unsafe_output": "Support output requires an owned private folder without links.",
    "exists": "The support destination already exists; choose a new folder.",
    "write_failed": "The local support package could not be saved.",
}


class SupportBundleError(ValueError):
    """Static errors never contain user input, paths or underlying exceptions."""

    def __init__(self, code: str) -> None:
        self.code = code if code in _MESSAGES else "invalid_input"
        super().__init__(_MESSAGES[self.code])


class _SupportPayload(dict[str, Any]):
    """Mapping serialization deliberately excludes target-root context."""

    def __init__(self, value: dict[str, Any], targets: tuple[Path, ...]) -> None:
        super().__init__(value)
        self._targets = targets


def _public_kind(identifier: str) -> str:
    for kind in PUBLIC_STAGE_KINDS[:-1]:
        if identifier == kind or identifier.startswith((kind + "-", kind + "_")):
            return kind
    return "other"


def _environment() -> dict[str, str]:
    family = {"win32": "windows", "darwin": "macos", "linux": "linux"}.get(sys.platform, "other")
    architecture = {
        "x86_64": "x86_64",
        "amd64": "x86_64",
        "aarch64": "arm64",
        "arm64": "arm64",
        "i386": "x86",
        "i686": "x86",
        "x86": "x86",
        "armv7l": "arm",
        "armv6l": "arm",
    }.get(platform.machine().lower(), "other")
    return {"os_family": family, "architecture": architecture}


def _current_names(value: object) -> object:
    """Read a bundle saved before the rename under the current key and component id."""
    if not isinstance(value, dict) or LEGACY_RESULTS_VERSION_KEY not in value:
        return value
    if "codespyglass_version" in value:
        raise ValueError
    renamed = {
        ("codespyglass_version" if key == LEGACY_RESULTS_VERSION_KEY else key): item
        for key, item in value.items()
    }
    if isinstance(renamed.get("component_ids"), list):
        renamed["component_ids"] = sorted(
            "codespyglass" if item == LEGACY_COMPONENT_ID else item
            for item in renamed["component_ids"]
        )
    return renamed


def validate_support_bundle(value: object) -> dict[str, Any]:
    """Validate and copy the complete outgoing allowlist; no freeform strings."""
    try:
        value = _current_names(value)
        row = object_fields(
            value,
            {
                "schema_version",
                "package_id",
                "created_at",
                "codespyglass_version",
                "assessment_schema_version",
                "environment",
                "component_ids",
                "stages",
            },
        )
        if (
            row["schema_version"] != VERSION
            or row["assessment_schema_version"] != VERSION
            or row["codespyglass_version"] != __version__
            or not isinstance(row["package_id"], str)
        ):
            raise ValueError
        identifier = uuid.UUID(row["package_id"])
        if identifier.version != 4 or str(identifier) != row["package_id"]:
            raise ValueError
        created = validate_time(row["created_at"])
        environment = object_fields(row["environment"], {"os_family", "architecture"})
        if (
            environment["os_family"] not in OS_FAMILIES
            or environment["architecture"] not in ARCHITECTURES
        ):
            raise ValueError
        components = string_tuple(row["component_ids"], allowed=PUBLIC_COMPONENT_IDS)
        if "codespyglass" not in components:
            raise ValueError
        if not isinstance(row["stages"], list) or len(row["stages"]) > MAX_SUPPORT_STAGES:
            raise ValueError
        stages = []
        for item in row["stages"]:
            stage = object_fields(item, {"kind", "state", "attempt", "duration_ms", "error_code"})
            if (
                stage["kind"] not in PUBLIC_STAGE_KINDS
                or stage["state"] not in STAGE_STATES
                or type(stage["attempt"]) is not int
                or not 1 <= stage["attempt"] <= 100
                or type(stage["duration_ms"]) is not int
                or not 0 <= stage["duration_ms"] <= MAX_DURATION_MS
                or stage["error_code"] is not None
                and stage["error_code"] not in ERROR_CODES
            ):
                raise ValueError
            stages.append(dict(stage))
        return {
            "schema_version": VERSION,
            "package_id": str(identifier),
            "created_at": created,
            "codespyglass_version": __version__,
            "assessment_schema_version": VERSION,
            "environment": dict(environment),
            "component_ids": list(components),
            "stages": stages,
        }
    except (ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        raise SupportBundleError("invalid_input") from None


def build_support_bundle(
    plan: AssessmentPlan | dict[str, Any],
    stages: Iterable[StageResult | dict[str, Any]],
    *,
    codespyglass_version: str,
) -> dict[str, Any]:
    """Build a fresh package from typed contracts, excluding target information."""
    try:
        validated = AssessmentPlan.from_dict(
            plan.to_dict() if isinstance(plan, AssessmentPlan) else plan
        )
        normalized = []
        for index, source in enumerate(stages):
            if index >= MAX_SUPPORT_STAGES:
                raise ValueError
            stage = StageResult.from_dict(
                source.to_dict() if isinstance(source, StageResult) else source
            )
            elapsed = datetime.fromisoformat(stage.finished_at) - datetime.fromisoformat(
                stage.started_at
            )
            duration = (
                elapsed.days * 86_400_000 + elapsed.seconds * 1000 + elapsed.microseconds // 1000
            )
            normalized.append(
                {
                    "kind": _public_kind(stage.id),
                    "state": stage.state,
                    "attempt": stage.attempt,
                    "duration_ms": duration,
                    "error_code": stage.error_code,
                }
            )
        components = {"codespyglass"}
        if "extras" in validated.profile.sections:
            components.update(validated.profile.selected_tools)
        if "website" in validated.profile.sections:
            for site in validated.profile.websites:
                components.update(site.tools)
        payload = validate_support_bundle(
            {
                "schema_version": VERSION,
                "package_id": str(uuid.uuid4()),
                "created_at": now_utc(),
                "codespyglass_version": codespyglass_version,
                "assessment_schema_version": VERSION,
                "environment": _environment(),
                "component_ids": sorted(components),
                "stages": normalized,
            }
        )
        targets = (validated.root.resolve(),) if validated.root is not None else ()
        return _SupportPayload(payload, targets)
    except (ValueError, TypeError, AttributeError, OSError, RuntimeError, OverflowError):
        raise SupportBundleError("invalid_input") from None


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode()


def render_support_preview(payload: object) -> str:
    """An offline preview shows exactly the JSON exported, without hidden fields."""
    content = _json_bytes(validate_support_bundle(payload)).decode()
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>CodeSpyglass support package preview</title><body><main>"
        "<h1>Support package preview</h1><p>This local package has not been sent. "
        "The complete outgoing field manifest and values appear below.</p>"
        '<pre style="white-space:pre-wrap;overflow-wrap:anywhere">'
        + html.escape(content)
        + "</pre></main></body></html>\n"
    )


def _archive(files: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in ("support.json", "support.html"):
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | 0o600) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, files[name])
    return output.getvalue()


def _output_path(payload: object, output: Path, targets: Iterable[Path] | None) -> Path:
    if (
        not isinstance(output, Path)
        or not output.is_absolute()
        or not output.name
        or ".." in output.parts
    ):
        raise SupportBundleError("invalid_output")
    known = list(payload._targets) if isinstance(payload, _SupportPayload) else []
    if targets is None and not isinstance(payload, _SupportPayload):
        raise SupportBundleError("invalid_output")
    try:
        if targets is not None:
            known.extend(targets)
        if any(
            not isinstance(target, Path)
            or not target.is_absolute()
            or output.resolve().is_relative_to(target.resolve())
            for target in known
        ):
            raise SupportBundleError("invalid_output")
    except (OSError, RuntimeError, TypeError, ValueError) as error:
        if isinstance(error, SupportBundleError):
            raise
        raise SupportBundleError("invalid_output") from None
    return output


def _open_posix_file(directory: int, name: str) -> int:
    if sys.platform == "win32":
        raise SupportBundleError("unsafe_output")
    descriptor = os.open(
        name,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
        0o600,
        dir_fd=directory,
    )
    try:
        os.fchmod(descriptor, 0o600)
    except OSError:
        os.close(descriptor)
        raise
    return descriptor


def write_support_bundle(
    payload: object, output: Path, *, targets: Iterable[Path] | None = None
) -> Path:
    """Atomically publish a new private folder and return its fixed-name ZIP.

    A reloaded plain mapping requires an explicit ``targets`` context, even an
    empty tuple for a bootstrap/site-only run. It never rediscovers a repository
    or reads arbitrary files to decide what to export. No destination overwrite.
    """
    normalized = validate_support_bundle(payload)
    selected = _output_path(payload, output, targets)
    files = {
        "support.json": _json_bytes(normalized),
        "support.html": render_support_preview(normalized).encode(),
    }
    files["support.zip"] = _archive(files)
    staging = ".support-" + secrets.token_hex(16)
    parent: int | None = None
    directory: int | None = None
    handles: list[int] = []
    staged = False
    try:
        if sys.platform == "win32":
            _windows_paths(selected, create=False)
            handles = _windows_directory_handles(selected)
            if selected.exists() or selected.is_symlink():
                raise SupportBundleError("exists")
            stage_path = selected.parent / staging
            stage_path.mkdir(mode=0o700)
        else:
            parent = _posix_parent(selected, create=False)
            try:
                os.stat(selected.name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise SupportBundleError("exists")
            os.mkdir(staging, mode=0o700, dir_fd=parent)
            staged = True
            directory = os.open(
                staging, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent
            )
        staged = True
        for name in _FILENAMES:
            if directory is None:
                descriptor = os.open(
                    selected.parent / staging / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
                )
            else:
                descriptor = _open_posix_file(directory, name)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(files[name])
                stream.flush()
                os.fsync(stream.fileno())
        if directory is None:
            _windows_paths(selected, create=False)
            if selected.exists() or selected.is_symlink():
                raise SupportBundleError("exists")
            os.rename(selected.parent / staging, selected)
        else:
            os.fsync(directory)
            try:
                os.stat(selected.name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise SupportBundleError("exists")
            os.rename(staging, selected.name, src_dir_fd=parent, dst_dir_fd=parent)
        staged = False
        if parent is not None:
            os.fsync(parent)
        return selected / "support.zip"
    except ContactConfigError:
        raise SupportBundleError("unsafe_output") from None
    except OSError:
        raise SupportBundleError("write_failed") from None
    finally:
        if staged:
            for name in _FILENAMES:
                try:
                    if directory is None:
                        (selected.parent / staging / name).unlink(missing_ok=True)
                    else:
                        os.unlink(name, dir_fd=directory)
                except OSError:
                    pass
            try:
                if parent is None:
                    (selected.parent / staging).rmdir()
                else:
                    os.rmdir(staging, dir_fd=parent)
            except OSError:
                pass
        if directory is not None:
            os.close(directory)
        if parent is not None:
            os.close(parent)
        _close_windows_handles(handles)
