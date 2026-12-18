"""Bounded deterministic identity for a repository's discovered file inputs.

This records only a count, byte total and digest. Relative names, content hashes
and verified file metadata are consumed into the digest and never returned or
serialized. File identity includes device/inode and modification/change times,
so metadata-only edits and same-byte replacements invalidate later comparisons.
Detection remains limited by the filesystem's identity/timestamp semantics and
resolution. This traversal is not an atomic or tamper-proof filesystem snapshot.
On Windows, ctime can represent creation time rather than metadata change time;
same-file edits restored with the original mtime may therefore remain undetected.
Same-byte replacements are distinguished when the filesystem supplies new IDs.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO, ClassVar

from codespyglass.discovery import DiscoveredFile, DiscoveryLimitExceeded, discover_files
from codespyglass.windows_files import (
    _final_windows_path,
    _normalize_windows_path,
    _open_windows_file,
)

MAX_INPUT_FILES = 100_000
MAX_INPUT_BYTES = 4 * 1024 * 1024 * 1024
HASH_CHUNK_BYTES = 1024 * 1024
_SCHEMA_VERSION = "1.0"
# Frozen bytes from the former product name: recorded snapshot digests depend on them.
_DOMAIN = b"codescan-repository-input-snapshot-v2\0"
_MAX_IDENTITY_BYTES = 512


class AssessmentInputError(ValueError):
    """Sanitized snapshot failure with a stable reason code."""

    _MESSAGES: ClassVar[dict[str, str]] = {
        "invalid_root": "Input snapshot requires an existing absolute project folder.",
        "invalid_options": "Input snapshot options are invalid or exceed the supported limits.",
        "discovery_failed": "Project files could not be listed safely for input verification.",
        "file_limit": "Project input exceeds the supported file-count limit.",
        "byte_limit": "Project input exceeds the supported total-byte limit.",
        "unsafe_file": "A project input is not a regular file or traverses a link.",
        "input_changed": "A project input changed or was replaced during identity capture.",
        "read_failed": "A project input could not be read for identity capture.",
    }

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(self._MESSAGES.get(code, self._MESSAGES["read_failed"]))


@dataclass(frozen=True)
class AssessmentInputSnapshot:
    """Serializable summary containing no path, filename or source strings."""

    file_count: int
    total_bytes: int
    sha256: str
    schema_version: str = _SCHEMA_VERSION

    def __post_init__(self) -> None:
        import re

        if (
            self.schema_version != _SCHEMA_VERSION
            or type(self.file_count) is not int
            or not 0 <= self.file_count <= MAX_INPUT_FILES
            or type(self.total_bytes) is not int
            or not 0 <= self.total_bytes <= MAX_INPUT_BYTES
            or not isinstance(self.sha256, str)
            or not re.fullmatch(r"[a-f0-9]{64}", self.sha256)
        ):
            raise ValueError("Invalid repository input snapshot summary.")

    def to_dict(self) -> dict[str, str | int]:
        return {
            "schema_version": self.schema_version,
            "file_count": self.file_count,
            "total_bytes": self.total_bytes,
            "sha256": self.sha256,
        }


def _validate_options(
    excludes: tuple[str, ...], include_hidden: bool, max_files: int, max_total_bytes: int
) -> tuple[str, ...]:
    if (
        type(include_hidden) is not bool
        or not isinstance(excludes, tuple)
        or len(excludes) > 1000
        or any(
            not isinstance(item, str)
            or not item
            or len(item) > 1000
            or not item.isprintable()
            or item.startswith(("/", "\\"))
            or ".." in item.replace("\\", "/").split("/")
            for item in excludes
        )
        or len(set(excludes)) != len(excludes)
        or type(max_files) is not int
        or not 1 <= max_files <= MAX_INPUT_FILES
        or type(max_total_bytes) is not int
        or not 1 <= max_total_bytes <= MAX_INPUT_BYTES
    ):
        raise AssessmentInputError("invalid_options")
    # Exclusion order has no semantic effect; canonicalize it into the digest.
    return tuple(sorted(item.replace("\\", "/") for item in excludes))


def _identity(metadata: os.stat_result) -> tuple[int, int, int, int, int, int, int]:
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_mode,
        metadata.st_nlink,
        metadata.st_size,
        metadata.st_mtime_ns,
        metadata.st_ctime_ns,
    )


def _same_windows_file(path_metadata: os.stat_result, handle_metadata: os.stat_result) -> bool:
    """Compare a path stat with a handle stat on Windows by file object only.

    Since Python 3.12, os.lstat on Windows may read directory-entry metadata
    (GetFileInformationByName) while os.fstat reads the open handle. Size and
    timestamps from the two sources can disagree right after a write, so only
    the volume, file ID and file type are compared across them. Content and
    metadata changes during the read are still caught by comparing handle stats.
    """
    return (
        path_metadata.st_dev == handle_metadata.st_dev
        and path_metadata.st_ino == handle_metadata.st_ino
        and stat.S_IFMT(path_metadata.st_mode) == stat.S_IFMT(handle_metadata.st_mode)
    )


def _encoded_identity(metadata: os.stat_result) -> bytes:
    """Encode verified native fields without fixed-width Windows ID assumptions.

    Access time is intentionally excluded: reading an unchanged input may update
    it. Directory identity is used for capture checks, but never as a digest
    contribution, so unrelated excluded directory entries do not alter identity.
    """
    identity = _identity(metadata)
    if any(type(value) is not int or value.bit_length() > 256 for value in identity):
        raise AssessmentInputError("unsafe_file")
    encoded = json.dumps(identity, separators=(",", ":")).encode("ascii")
    if len(encoded) > _MAX_IDENTITY_BYTES:
        raise AssessmentInputError("unsafe_file")
    return encoded


def _regular(metadata: os.stat_result) -> None:
    _regular_kind(metadata)
    if metadata.st_nlink != 1:
        raise AssessmentInputError("unsafe_file")


def _regular_kind(metadata: os.stat_result) -> None:
    if (
        not stat.S_ISREG(metadata.st_mode)
        or int(getattr(metadata, "st_file_attributes", 0)) & 0x400
    ):
        raise AssessmentInputError("unsafe_file")


def _root_descriptor(root: Path) -> tuple[int | None, os.stat_result]:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        before = root.lstat()
        if (
            not stat.S_ISDIR(before.st_mode)
            or int(getattr(before, "st_file_attributes", 0)) & 0x400
        ):
            raise AssessmentInputError("unsafe_file")
        if sys.platform == "win32":
            return None, before
        flags |= os.O_NOFOLLOW
        descriptor = os.open(root, flags)
        opened = os.fstat(descriptor)
        if not stat.S_ISDIR(opened.st_mode) or _identity(opened) != _identity(before):
            os.close(descriptor)
            raise AssessmentInputError("input_changed")
        return descriptor, opened
    except AssessmentInputError:
        raise
    except OSError:
        raise AssessmentInputError("invalid_root") from None


def _relative_parts(relative: str) -> tuple[str, ...]:
    path = PurePosixPath(relative)
    if (
        not relative
        or len(relative) > 4096
        or not relative.isprintable()
        or "\\" in relative
        or ":" in relative
        or path.is_absolute()
        or path.as_posix() != relative
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise AssessmentInputError("unsafe_file")
    return path.parts


def _open_parent(root_fd: int, parts: tuple[str, ...]) -> tuple[int, tuple[tuple[int, ...], ...]]:
    if sys.platform == "win32":
        raise AssessmentInputError("unsafe_file")
    descriptor = os.dup(root_fd)
    identities: list[tuple[int, ...]] = []
    try:
        for part in parts[:-1]:
            flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
            flags |= os.O_NOFOLLOW
            try:
                child = os.open(part, flags, dir_fd=descriptor)
            except OSError as error:
                if error.errno == errno.ELOOP:
                    raise AssessmentInputError("unsafe_file") from None
                raise AssessmentInputError("input_changed") from None
            metadata = os.fstat(child)
            if (
                not stat.S_ISDIR(metadata.st_mode)
                or int(getattr(metadata, "st_file_attributes", 0)) & 0x400
            ):
                os.close(child)
                raise AssessmentInputError("unsafe_file")
            identities.append(_identity(metadata))
            os.close(descriptor)
            descriptor = child
        return descriptor, tuple(identities)
    except BaseException:
        os.close(descriptor)
        raise


def _stream_digest(stream: BinaryIO, remaining_bytes: int) -> tuple[bytes, int]:
    digest = hashlib.sha256()
    total = 0
    while True:
        chunk = stream.read(min(HASH_CHUNK_BYTES, remaining_bytes - total + 1))
        if not chunk:
            return digest.digest(), total
        total += len(chunk)
        if total > remaining_bytes:
            raise AssessmentInputError("byte_limit")
        digest.update(chunk)


def _hash_one(
    root_fd: int | None, root: Path, item: DiscoveredFile, remaining_bytes: int
) -> tuple[bytes, int, bytes, bytes]:
    parts = _relative_parts(item.relative_path)
    if sys.platform == "win32":
        return _hash_one_windows(root, item, parts, remaining_bytes)
    if root_fd is None:
        raise AssessmentInputError("unsafe_file")
    parent, parent_identity = _open_parent(root_fd, parts)
    descriptor: int | None = None
    try:
        before_path = os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)
        _regular(before_path)
        if before_path.st_size > remaining_bytes:
            raise AssessmentInputError("byte_limit")
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | os.O_NOFOLLOW
        try:
            descriptor = os.open(parts[-1], flags, dir_fd=parent)
        except OSError as error:
            if error.errno == errno.ELOOP:
                raise AssessmentInputError("unsafe_file") from None
            raise AssessmentInputError("input_changed") from None
        opened = os.fstat(descriptor)
        _regular(opened)
        if _identity(opened) != _identity(before_path):
            raise AssessmentInputError("input_changed")
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = None
            digest, size = _stream_digest(stream, remaining_bytes)
            after_open = os.fstat(stream.fileno())
            _regular_kind(after_open)
        if size != opened.st_size or _identity(after_open) != _identity(opened):
            raise AssessmentInputError("input_changed")
        parent_after, parent_after_identity = _open_parent(root_fd, parts)
        try:
            after_path = os.stat(parts[-1], dir_fd=parent_after, follow_symlinks=False)
            _regular(after_path)
            if parent_after_identity != parent_identity or _identity(after_path) != _identity(
                opened
            ):
                raise AssessmentInputError("input_changed")
        finally:
            os.close(parent_after)
        try:
            path_after = (root / item.relative_path).lstat()
        except OSError:
            raise AssessmentInputError("input_changed") from None
        if _identity(path_after) != _identity(opened):
            raise AssessmentInputError("input_changed")
        relative_bytes = os.fsencode(item.relative_path)
        if len(relative_bytes) > 0xFFFFFFFF:
            raise AssessmentInputError("unsafe_file")
        return digest, size, relative_bytes, _encoded_identity(opened)
    except AssessmentInputError:
        raise
    except OSError:
        raise AssessmentInputError("read_failed") from None
    finally:
        if descriptor is not None:
            os.close(descriptor)
        os.close(parent)


def _hash_one_windows(
    root: Path, item: DiscoveredFile, parts: tuple[str, ...], remaining_bytes: int
) -> tuple[bytes, int, bytes, bytes]:
    requested = root.joinpath(*parts)
    try:
        before = requested.lstat()
        _regular(before)
        descriptor = _open_windows_file(requested)
    except AssessmentInputError:
        raise
    except OSError:
        raise AssessmentInputError("input_changed") from None
    try:
        opened = os.fstat(descriptor)
        _regular(opened)
        if not _same_windows_file(before, opened) or _normalize_windows_path(
            _final_windows_path(descriptor)
        ) != _normalize_windows_path(str(requested)):
            raise AssessmentInputError("input_changed")
        if opened.st_size > remaining_bytes:
            raise AssessmentInputError("byte_limit")
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = -1
            digest, size = _stream_digest(stream, remaining_bytes)
            after_open = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(after_open.st_mode) or _identity(after_open) != _identity(opened)
            ) or _normalize_windows_path(
                _final_windows_path(stream.fileno())
            ) != _normalize_windows_path(str(requested)):
                raise AssessmentInputError("input_changed")
        after = requested.lstat()
        _regular(after)
        if not _same_windows_file(after, opened) or size != opened.st_size:
            raise AssessmentInputError("input_changed")
        relative_bytes = os.fsencode(item.relative_path)
        if len(relative_bytes) > 0xFFFFFFFF:
            raise AssessmentInputError("unsafe_file")
        return digest, size, relative_bytes, _encoded_identity(opened)
    except AssessmentInputError:
        raise
    except OSError:
        raise AssessmentInputError("input_changed") from None
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def create_input_snapshot(
    root: Path,
    *,
    excludes: tuple[str, ...] = (),
    include_hidden: bool = False,
    max_files: int = MAX_INPUT_FILES,
    max_total_bytes: int = MAX_INPUT_BYTES,
) -> AssessmentInputSnapshot:
    """Hash the selected file set without returning any file names or contents.

    Defaults are capped at 100,000 discovered files and 4 GiB of content.
    Callers may lower either limit for a smaller execution budget, but cannot
    raise the safety caps. File reads stream in chunks of at most 1 MiB.
    """
    normalized_excludes = _validate_options(excludes, include_hidden, max_files, max_total_bytes)
    if not isinstance(root, Path) or not root.is_absolute():
        raise AssessmentInputError("invalid_root")
    try:
        canonical_root = root.resolve(strict=True)
        if not canonical_root.is_dir():
            raise AssessmentInputError("invalid_root")
        files = discover_files(
            canonical_root,
            tuple(excludes),
            include_hidden,
            max_files=max_files,
        )
    except DiscoveryLimitExceeded:
        raise AssessmentInputError("file_limit") from None
    except AssessmentInputError:
        raise
    except (OSError, RuntimeError, ValueError):
        raise AssessmentInputError("discovery_failed") from None
    if len(files) > max_files:
        raise AssessmentInputError("file_limit")
    files = sorted(files, key=lambda row: os.fsencode(row.relative_path))
    root_fd, root_opened = _root_descriptor(canonical_root)
    options = json.dumps(
        {"excludes": normalized_excludes, "include_hidden": include_hidden},
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    digest = hashlib.sha256()
    digest.update(_DOMAIN)
    digest.update(len(options).to_bytes(4, "big"))
    digest.update(options)
    total_bytes = 0
    try:
        for item in files:
            content_digest, size, relative_bytes, file_identity = _hash_one(
                root_fd, canonical_root, item, max_total_bytes - total_bytes
            )
            total_bytes += size
            digest.update(len(relative_bytes).to_bytes(4, "big"))
            digest.update(relative_bytes)
            digest.update(size.to_bytes(8, "big"))
            digest.update(len(file_identity).to_bytes(4, "big"))
            digest.update(file_identity)
            digest.update(content_digest)
        # Catch additions/removals inside the selected inventory after hashing;
        # discover_files supplies the same hidden/exclude policy both times.
        try:
            after_files = discover_files(
                canonical_root,
                tuple(excludes),
                include_hidden,
                max_files=max_files,
            )
        except DiscoveryLimitExceeded:
            raise AssessmentInputError("input_changed") from None
        except (OSError, RuntimeError, ValueError):
            raise AssessmentInputError("input_changed") from None
        before_paths = tuple(os.fsencode(row.relative_path) for row in files)
        after_paths = tuple(
            os.fsencode(row.relative_path)
            for row in sorted(after_files, key=lambda row: os.fsencode(row.relative_path))
        )
        if after_paths != before_paths:
            raise AssessmentInputError("input_changed")
        if root_fd is not None and _identity(os.fstat(root_fd)) != _identity(root_opened):
            raise AssessmentInputError("input_changed")
        try:
            root_after = canonical_root.lstat()
        except OSError:
            raise AssessmentInputError("input_changed") from None
        if _identity(root_after) != _identity(root_opened):
            raise AssessmentInputError("input_changed")
    finally:
        if root_fd is not None:
            os.close(root_fd)
    digest.update(len(files).to_bytes(8, "big"))
    digest.update(total_bytes.to_bytes(8, "big"))
    return AssessmentInputSnapshot(len(files), total_bytes, digest.hexdigest())
