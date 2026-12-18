"""A stdlib-only pinned payload loader, embeddable before CodeSpyglass is installed.

Payload verification is separate from Python dependency and whole-workflow readiness.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import io
import json
import os
import re
import stat
import sys
import tempfile
import time
import uuid
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

MAX_BYTES = 64 * 1024 * 1024
MAX_FILES = 4096
MAX_METADATA = 2 * 1024 * 1024
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,95}\Z")


class BootstrapError(ValueError):
    """Public reason codes only; paths and raw child/provider values are omitted."""


def _relative(value: object) -> str:
    if not isinstance(value, str) or len(value) > 240 or not value:
        raise BootstrapError("unsafe_archive")
    reserved = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
    for part in value.split("/"):
        if (
            not re.fullmatch(r"[A-Za-z0-9_.-]+", part)
            or part in {".", ".."}
            or part.endswith(".")
            or part.split(".")[0].upper() in reserved
        ):
            raise BootstrapError("unsafe_archive")
    return value


def _read(path: Path, limit: int) -> bytes:
    if path.is_symlink():
        raise BootstrapError("unsafe_storage")
    metadata = path.lstat()
    if getattr(metadata, "st_file_attributes", 0) & 0x400:
        raise BootstrapError("unsafe_storage")
    descriptor = os.open(
        path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    )
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise BootstrapError("unsafe_storage")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise BootstrapError("size_limit")
    return data


def _storage(path: Path, *, create: bool) -> Path:
    if (
        not path.is_absolute()
        or any(ord(character) < 32 for character in str(path))
        or any(
            item.is_symlink() or getattr(item, "is_junction", lambda: False)()
            for item in (path, *path.parents)
        )
    ):
        raise BootstrapError("unsafe_storage")
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode):
        raise BootstrapError("unsafe_storage")
    if sys.platform != "win32" and (
        info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o022
    ):
        raise BootstrapError("unsafe_storage")
    return path


@contextmanager
def installation_lock(root: Path, *, timeout: float = 15) -> Iterator[None]:
    """Hold a real OS lock; abandoned lock files do not represent active ownership."""
    root = _storage(root, create=True)
    lock_path = root / ".install.lock"
    if lock_path.is_symlink() or getattr(lock_path, "is_junction", lambda: False)():
        raise BootstrapError("unsafe_storage")
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    locked = False
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or (
            sys.platform != "win32"
            and (info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o022)
        ):
            raise BootstrapError("unsafe_storage")
        if not info.st_size:
            os.write(descriptor, b"0")
        deadline = time.monotonic() + timeout
        while True:
            try:
                os.lseek(descriptor, 0, os.SEEK_SET)
                if sys.platform == "win32":
                    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise BootstrapError("installation_busy") from None
                time.sleep(0.05)
        yield
    finally:
        if locked:
            os.lseek(descriptor, 0, os.SEEK_SET)
            if sys.platform == "win32":
                msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def _pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in items:
        if key in result:
            raise BootstrapError("invalid_manifest")
        result[key] = value
    return result


def _json(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_METADATA:
        raise BootstrapError("size_limit")
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_pairs,
            parse_constant=lambda _: (_ for _ in ()).throw(BootstrapError("invalid_manifest")),
        )
    except (ValueError, UnicodeError, RecursionError):
        raise BootstrapError("invalid_manifest") from None
    if not isinstance(value, dict):
        raise BootstrapError("invalid_manifest")
    return value


def _manifest(
    raw: bytes,
    expected_sha256: str,
    release_id: str,
    *,
    allow_development: bool,
    cached: bool = False,
) -> tuple[str, int]:
    if not _DIGEST.fullmatch(expected_sha256) or not hmac.compare_digest(
        hashlib.sha256(raw).hexdigest(), expected_sha256
    ):
        raise BootstrapError("manifest_integrity")
    value = _json(raw)
    if value.get("schema_version") != "1.0" or value.get("release_id") != release_id:
        raise BootstrapError("invalid_manifest")
    if not isinstance(value.get("channel"), str) or value["channel"] not in {
        "development",
        "preview",
        "stable",
    }:
        raise BootstrapError("invalid_manifest")
    if value["channel"] == "development" and not allow_development:
        raise BootstrapError("development_release")
    if not cached:
        try:
            expires = datetime.fromisoformat(value["expires_at"])
            created = datetime.fromisoformat(value["created_at"])
            now = datetime.now(UTC)
            if (
                expires.tzinfo is None
                or created.tzinfo is None
                or not created <= now + timedelta(minutes=5)
                or expires <= now
            ):
                raise BootstrapError("manifest_expired")
        except (KeyError, ValueError, TypeError):
            raise BootstrapError("manifest_expired") from None
    components = value.get("components")
    if not isinstance(components, list):
        raise BootstrapError("invalid_manifest")
    candidates = [
        item
        for item in components
        if isinstance(item, dict) and item.get("id") == "core" and item.get("platform") == "any"
    ]
    if len(candidates) != 1:
        raise BootstrapError("unsupported_component")
    core = candidates[0]
    digest, size = core.get("sha256"), core.get("size_bytes")
    if (
        not isinstance(digest, str)
        or not _DIGEST.fullmatch(digest)
        or type(size) is not int
        or not 1 <= size <= MAX_BYTES
        or core.get("archive_format") != "zip"
    ):
        raise BootstrapError("invalid_manifest")
    return digest, size


def _extract(raw: bytes, destination: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    seen: set[str] = set()
    total = 0
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if len(archive.infolist()) > MAX_FILES:
            raise BootstrapError("size_limit")
        for info in archive.infolist():
            name = _relative(info.filename.removesuffix("/"))
            if name.casefold() in seen or name in {
                ".release-receipt.json",
                "release-manifest.json",
            }:
                raise BootstrapError("unsafe_archive")
            seen.add(name.casefold())
            kind = stat.S_IFMT(info.external_attr >> 16)
            if (
                kind not in ({0, stat.S_IFDIR} if info.is_dir() else {0, stat.S_IFREG})
                or info.flag_bits & 1
            ):
                raise BootstrapError("unsafe_archive")
            total += info.file_size
            if total > MAX_BYTES:
                raise BootstrapError("size_limit")
            target = destination / name
            if info.is_dir():
                target.mkdir(mode=0o700, parents=True, exist_ok=True)
                continue
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            content = archive.read(info)
            if len(content) != info.file_size:
                raise BootstrapError("invalid_archive")
            descriptor = os.open(
                target,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o700 if info.external_attr >> 16 & 0o111 else 0o600,
            )
            with os.fdopen(descriptor, "wb") as output:
                output.write(content)
            files[name] = hashlib.sha256(content).hexdigest()
    for required in ("install/bootstrap.sh", "install/bootstrap.ps1", "pyproject.toml", "uv.lock"):
        if required not in files:
            raise BootstrapError("incomplete_payload")
    return files


def verified_installation(
    root: Path, release_id: str, manifest_sha256: str, *, allow_development: bool = False
) -> Path | None:
    if not _IDENTIFIER.fullmatch(release_id):
        raise BootstrapError("invalid_manifest")
    _storage(root, create=True)
    app = root / release_id
    if not app.exists():
        return None
    _storage(app, create=False)
    try:
        manifest = _read(app / "release-manifest.json", MAX_METADATA)
        digest, _ = _manifest(
            manifest, manifest_sha256, release_id, allow_development=allow_development, cached=True
        )
        receipt = _json(_read(app / ".release-receipt.json", MAX_METADATA))
        if (
            set(receipt)
            != {
                "schema_version",
                "state",
                "release_id",
                "manifest_sha256",
                "archive_sha256",
                "files",
            }
            or receipt.get("schema_version") != "1.0"
            or receipt.get("state") != "payload_verified"
            or receipt.get("release_id") != release_id
            or receipt.get("manifest_sha256") != manifest_sha256
            or receipt.get("archive_sha256") != digest
        ):
            return None
        files = receipt["files"]
        if not isinstance(files, dict) or not 1 <= len(files) <= MAX_FILES:
            return None
        total = 0
        for name, expected in files.items():
            path = app / _relative(name)
            if any(
                parent.is_symlink() or getattr(parent, "is_junction", lambda: False)()
                for parent in path.parents
                if parent != root.parent
            ):
                return None
            content = _read(path, MAX_BYTES)
            total += len(content)
            if (
                total > MAX_BYTES
                or not isinstance(expected, str)
                or not _DIGEST.fullmatch(expected)
                or not hmac.compare_digest(hashlib.sha256(content).hexdigest(), expected)
            ):
                return None
        return app
    except (BootstrapError, OSError, ValueError):
        return None


def install_pinned_archive(
    archive_path: Path,
    manifest_path: Path,
    root: Path,
    *,
    release_id: str,
    manifest_sha256: str,
    allow_development: bool = False,
) -> Path:
    """Activate an exact pinned payload; existing settings/reports are never traversed."""
    if not _IDENTIFIER.fullmatch(release_id):
        raise BootstrapError("invalid_manifest")
    with installation_lock(root):
        current = verified_installation(
            root, release_id, manifest_sha256, allow_development=allow_development
        )
        if current is not None:
            return current
        manifest = _read(manifest_path, MAX_METADATA)
        digest, size = _manifest(
            manifest, manifest_sha256, release_id, allow_development=allow_development
        )
        archive = _read(archive_path, MAX_BYTES)
        if len(archive) != size or not hmac.compare_digest(
            hashlib.sha256(archive).hexdigest(), digest
        ):
            raise BootstrapError("artifact_integrity")
        app = root / release_id
        if app.exists():
            # Preserve damaged owned state. Never infer ownership from a directory name alone.
            receipt_path = app / ".release-receipt.json"
            prior = _json(_read(receipt_path, MAX_METADATA))
            if (
                prior.get("release_id") != release_id
                or prior.get("manifest_sha256") != manifest_sha256
            ):
                raise BootstrapError("unsafe_storage")
        with tempfile.TemporaryDirectory(prefix=".release-staging-", dir=root) as temporary:
            payload = Path(temporary) / "payload"
            payload.mkdir(mode=0o700)
            try:
                files = _extract(archive, payload)
            except (OSError, zipfile.BadZipFile, RuntimeError):
                raise BootstrapError("invalid_archive") from None
            receipt = {
                "schema_version": "1.0",
                "state": "payload_verified",
                "release_id": release_id,
                "manifest_sha256": manifest_sha256,
                "archive_sha256": digest,
                "files": files,
            }
            (payload / "release-manifest.json").write_bytes(manifest)
            (payload / ".release-receipt.json").write_text(
                json.dumps(receipt, sort_keys=True), encoding="utf-8"
            )
            os.chmod(payload / ".release-receipt.json", 0o600)
            if app.exists():
                os.replace(app, root / f".quarantine-{release_id}-{uuid.uuid4().hex}")
            os.replace(payload, app)
        return app


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify a pinned CodeSpyglass payload; no network or target execution."
    )
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--release-id", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--allow-development", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    try:
        if args.status:
            result = verified_installation(
                args.root,
                args.release_id,
                args.manifest_sha256,
                allow_development=args.allow_development,
            )
            if result is None:
                return 1
        else:
            if args.archive is None or args.manifest is None:
                parser.error("--manifest and --archive are required for installation")
            result = install_pinned_archive(
                args.archive,
                args.manifest,
                args.root,
                release_id=args.release_id,
                manifest_sha256=args.manifest_sha256,
                allow_development=args.allow_development,
            )
        print(result)
        return 0
    except (BootstrapError, OSError, ValueError) as exc:
        code = str(exc) if isinstance(exc, BootstrapError) else "storage_unavailable"
        print(
            f"CodeSpyglass payload setup: {code}. Retry or share this code; no source files were modified.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
