"""Private, versioned per-project assessment profiles.

Profiles are keyed by a one-way digest of the canonical local project path. The
path itself is never written to the settings file, and settings are always kept
outside the assessed project.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

from codespyglass.assessment_models import ProjectAssessmentProfile, parse_document
from codespyglass.contact_config import (
    ContactConfigError,
    _close_windows_handles,
    _existing_file,
    _posix_parent,
    _private_metadata,
    _windows_directory_handles,
    _windows_paths,
)
from codespyglass.project_preferences import ProjectPreferencesError, _config_base
from codespyglass.windows_files import read_windows_regular_file

MAX_PROFILE_BYTES = 64 * 1024
_SCHEMA_VERSION = "1.0"


class AssessmentStoreError(ValueError):
    """Static error without project paths or profile values."""

    def __init__(self, code: str) -> None:
        self.code = code
        messages = {
            "invalid_root": "Assessment profiles require an existing absolute project folder.",
            "unsafe_path": "Assessment profile storage must be private and outside the project folder, without links.",
            "unsafe_permissions": "Assessment profile storage must be owned by this user and private to this user.",
            "unreadable": "Saved assessment profile could not be read safely.",
            "too_large": "Saved assessment profile exceeds its size limit.",
            "malformed": "Saved assessment profile contains invalid JSON.",
            "unsupported_format": "Saved assessment profile has an unsupported format.",
            "invalid_profile": "Saved assessment profile does not match the supported contract.",
            "save_failed": "Assessment profile could not be saved safely.",
        }
        super().__init__(messages.get(code, messages["unreadable"]))


def assessment_profile_path(root: Path) -> Path:
    """Return the settings path without creating files or storing the root."""
    if not isinstance(root, Path) or not root.is_absolute():
        raise AssessmentStoreError("invalid_root")
    try:
        canonical_root = root.resolve(strict=True)
        if not canonical_root.is_dir():
            raise AssessmentStoreError("invalid_root")
        base = _config_base()
    except ProjectPreferencesError:
        raise AssessmentStoreError("unsafe_path") from None
    except (OSError, RuntimeError, ValueError):
        raise AssessmentStoreError("invalid_root") from None
    directory = base / "assessment-profiles"
    try:
        resolved_directory = directory.resolve(strict=False)
    except (OSError, RuntimeError):
        raise AssessmentStoreError("unsafe_path") from None
    if (
        canonical_root == resolved_directory
        or canonical_root in resolved_directory.parents
        or directory == canonical_root
        or directory.is_symlink()
    ):
        raise AssessmentStoreError("unsafe_path")
    identity = os.path.normcase(str(canonical_root))
    key = hashlib.sha256(os.fsencode(identity)).hexdigest()
    return directory / f"{key}.json"


def _encode_profile(profile: ProjectAssessmentProfile) -> bytes:
    if not isinstance(profile, ProjectAssessmentProfile):
        raise AssessmentStoreError("invalid_profile")
    try:
        content = (
            json.dumps(
                {"schema_version": _SCHEMA_VERSION, "profile": profile.to_dict()},
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            + "\n"
        ).encode("utf-8")
    except (TypeError, ValueError):
        raise AssessmentStoreError("invalid_profile") from None
    if len(content) > MAX_PROFILE_BYTES:
        raise AssessmentStoreError("too_large")
    return content


def save_assessment_profile(root: Path, profile: ProjectAssessmentProfile) -> Path:
    """Atomically save a selected project profile outside ``root``."""
    path = assessment_profile_path(root)
    content = _encode_profile(profile)
    temporary: str | None = None
    parent: int | None = None
    windows_handles: list[int] = []
    try:
        if sys.platform == "win32":
            _windows_paths(path, create=True)
            windows_handles = _windows_directory_handles(path)
            _existing_file(path)
            descriptor, temporary = tempfile.mkstemp(prefix=".assessment-", dir=path.parent)
        else:
            parent = _posix_parent(path, create=True)
            _existing_file(path, parent)
            temporary = ".assessment-" + secrets.token_hex(16)
            descriptor = os.open(
                temporary,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
                dir_fd=parent,
            )
            os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if parent is None:
            _windows_paths(path, create=False)
            _existing_file(path)
            os.replace(temporary, path)
        else:
            os.replace(temporary, path.name, src_dir_fd=parent, dst_dir_fd=parent)
            os.fsync(parent)
        temporary = None
    except ContactConfigError as exc:
        code = "unsafe_permissions" if exc.code == "unsafe_permissions" else "unsafe_path"
        raise AssessmentStoreError(code) from None
    except OSError:
        raise AssessmentStoreError("save_failed") from None
    finally:
        if temporary is not None:
            try:
                if parent is None:
                    Path(temporary).unlink(missing_ok=True)
                else:
                    os.unlink(temporary, dir_fd=parent)
            except OSError:
                pass
        if parent is not None:
            os.close(parent)
        _close_windows_handles(windows_handles)
    return path


def load_assessment_profile(root: Path) -> ProjectAssessmentProfile | None:
    """Load a profile; return ``None`` only when no profile exists."""
    path = assessment_profile_path(root)
    try:
        if sys.platform == "win32":
            _windows_paths(path, create=False)
            if not _existing_file(path):
                return None
            content = read_windows_regular_file(path.parent, path.name, MAX_PROFILE_BYTES)
        else:
            parent = _posix_parent(path, create=False)
            try:
                descriptor = os.open(
                    path.name,
                    os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                    dir_fd=parent,
                )
                with os.fdopen(descriptor, "rb") as stream:
                    metadata = os.fstat(stream.fileno())
                    _private_metadata(metadata)
                    if metadata.st_size > MAX_PROFILE_BYTES:
                        raise AssessmentStoreError("too_large")
                    content = stream.read(MAX_PROFILE_BYTES + 1)
            finally:
                os.close(parent)
    except FileNotFoundError:
        return None
    except AssessmentStoreError:
        raise
    except ContactConfigError as exc:
        code = "unsafe_permissions" if exc.code == "unsafe_permissions" else "unsafe_path"
        raise AssessmentStoreError(code) from None
    except OSError:
        raise AssessmentStoreError("unreadable") from None
    if len(content) > MAX_PROFILE_BYTES:
        raise AssessmentStoreError("too_large")
    try:
        value = parse_document(content, limit=MAX_PROFILE_BYTES)
    except (TypeError, ValueError):
        raise AssessmentStoreError("malformed") from None
    if (
        set(value) != {"schema_version", "profile"}
        or value["schema_version"] != _SCHEMA_VERSION
        or not isinstance(value["profile"], dict)
    ):
        raise AssessmentStoreError("unsupported_format")
    try:
        return ProjectAssessmentProfile.from_dict(value["profile"])
    except (TypeError, ValueError):
        raise AssessmentStoreError("invalid_profile") from None
