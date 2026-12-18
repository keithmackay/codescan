"""Private, versioned local storage for an explicitly supplied report contact.

This is user configuration, never a developer-identity lookup or target file.
POSIX uses directory-relative, no-follow operations and private permissions.
Windows uses the user's configuration directory and inherited account ACLs;
POSIX mode bits are not a claim about Windows ACL enforcement.
"""

from __future__ import annotations

import ctypes
import json
import os
import secrets
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

from codespyglass.project_preferences import ProjectPreferencesError, _config_base
from codespyglass.run_contact import (
    RunContact,
    RunContactError,
    parse_run_contact,
    run_contact_to_dict,
)
from codespyglass.windows_files import read_windows_regular_file

MAX_CONTACT_CONFIG_BYTES = 16 * 1024
_MESSAGES = {
    "invalid_path": "Contact configuration requires an absolute local file path.",
    "unsafe_path": "Contact configuration must be a regular private file outside the scan folder, without links.",
    "unsafe_permissions": "Contact configuration must be owned by the current user and private to that user.",
    "unreadable": "Saved contact configuration could not be read.",
    "too_large": "Saved contact configuration exceeds the size limit.",
    "malformed": "Saved contact configuration contains invalid JSON.",
    "unsupported_format": "Saved contact configuration has an unsupported format.",
    "invalid_contact": "Saved contact configuration does not contain a valid complete contact.",
    "save_failed": "Contact configuration could not be saved.",
}


class ContactConfigError(ValueError):
    """A static error; neither the message nor code includes contact values."""

    def __init__(self, code: str) -> None:
        self.code = code if code in _MESSAGES else "unreadable"
        super().__init__(_MESSAGES[self.code])


def _selected_path(path: Path | None, target: Path | None) -> Path:
    try:
        selected = path if path is not None else _config_base() / "contact" / "contact.json"
        if (
            not isinstance(selected, Path)
            or not selected.is_absolute()
            or not selected.name
            or ".." in selected.parts
        ):
            raise ContactConfigError("invalid_path")
        if target is not None and selected.resolve().is_relative_to(target.resolve()):
            raise ContactConfigError("unsafe_path")
        return selected
    except ProjectPreferencesError:
        raise ContactConfigError("invalid_path") from None
    except (OSError, RuntimeError, ValueError) as error:
        if isinstance(error, ContactConfigError):
            raise
        raise ContactConfigError("invalid_path") from None


def contact_config_path(*, target: Path | None = None) -> Path:
    """Return the native user-config location without reading or creating it."""
    return _selected_path(None, target)


def _private_metadata(metadata: os.stat_result, *, directory: bool = False) -> None:
    if not (stat.S_ISDIR(metadata.st_mode) if directory else stat.S_ISREG(metadata.st_mode)):
        raise ContactConfigError("unsafe_path")
    if not directory and metadata.st_nlink != 1:
        raise ContactConfigError("unsafe_path")
    if int(getattr(metadata, "st_file_attributes", 0)) & 0x400:
        raise ContactConfigError("unsafe_path")
    if sys.platform != "win32" and (
        metadata.st_uid != os.geteuid() or stat.S_IMODE(metadata.st_mode) & 0o077
    ):
        raise ContactConfigError("unsafe_permissions")


def _posix_parent(path: Path, *, create: bool) -> int:
    if sys.platform == "win32":
        raise ContactConfigError("unsafe_path")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    descriptor = os.open(path.anchor, flags)
    try:
        for component in path.parent.parts[1:]:
            try:
                child = os.open(component, flags, dir_fd=descriptor)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(component, mode=0o700, dir_fd=descriptor)
                except FileExistsError:
                    pass
                child = os.open(component, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        metadata = os.fstat(descriptor)
        _private_metadata(metadata, directory=True)
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _windows_paths(path: Path, *, create: bool) -> None:
    # Recheck after creation and before replacement. Reads additionally verify
    # the exact opened Windows handle path, including intervening junctions.
    for candidate in reversed((path.parent, *path.parent.parents)):
        try:
            metadata = candidate.lstat()
        except FileNotFoundError:
            if not create:
                raise
            candidate.mkdir(mode=0o700)
            metadata = candidate.lstat()
        if (
            stat.S_ISLNK(metadata.st_mode)
            or int(getattr(metadata, "st_file_attributes", 0)) & 0x400
        ):
            raise ContactConfigError("unsafe_path")
        if not stat.S_ISDIR(metadata.st_mode):
            raise ContactConfigError("unsafe_path")


def _windows_directory_handles(path: Path) -> list[int]:
    """Hold each parent without delete-sharing while creating/replacing PII."""
    if sys.platform != "win32":
        raise ContactConfigError("unsafe_path")
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    create.restype = wintypes.HANDLE
    information = kernel.GetFileInformationByHandle
    information.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    information.restype = wintypes.BOOL
    handles: list[int] = []
    try:
        for candidate in reversed((path.parent, *path.parent.parents)):
            # FILE_LIST_DIRECTORY | FILE_READ_ATTRIBUTES, share read/write but NOT
            # delete. Windows checks sharing only against handles with data
            # access, so a metadata-only (0) handle would not block a rename.
            # Backup semantics and OPEN_REPARSE_POINT avoid following a link.
            handle = create(str(candidate), 0x0081, 3, None, 3, 0x02200000, None)
            if handle is None or handle == ctypes.c_void_p(-1).value:
                raise ContactConfigError("unsafe_path")
            handles.append(int(handle))
            # BY_HANDLE_FILE_INFORMATION is 52 bytes; its first DWORD holds
            # attributes, including DIRECTORY and REPARSE_POINT.
            metadata = ctypes.create_string_buffer(52)
            if not information(handle, metadata):
                raise ContactConfigError("unsafe_path")
            attributes = int.from_bytes(metadata.raw[:4], "little")
            if not attributes & 0x10 or attributes & 0x400:
                raise ContactConfigError("unsafe_path")
        return handles
    except BaseException:
        _close_windows_handles(handles)
        raise


def _close_windows_handles(handles: list[int]) -> None:
    if sys.platform == "win32":
        from ctypes import wintypes

        close = ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle
        close.argtypes = [wintypes.HANDLE]
        close.restype = wintypes.BOOL
        for handle in reversed(handles):
            close(handle)


def _existing_file(path: Path, descriptor: int | None = None) -> bool:
    try:
        metadata = (
            path.lstat()
            if descriptor is None
            else os.stat(path.name, dir_fd=descriptor, follow_symlinks=False)
        )
    except FileNotFoundError:
        return False
    _private_metadata(metadata)
    return True


def _duplicate_free(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("Duplicate configuration field")
        value[key] = item
    return value


def load_saved_contact(
    *, path: Path | None = None, target: Path | None = None
) -> RunContact | None:
    """Return None only when missing; malformed or unsafe storage raises clearly."""
    selected = _selected_path(path, target)
    try:
        if sys.platform == "win32":
            _windows_paths(selected, create=False)
            if not _existing_file(selected):
                return None
            content = read_windows_regular_file(
                selected.parent, selected.name, MAX_CONTACT_CONFIG_BYTES
            )
        else:
            parent = _posix_parent(selected, create=False)
            try:
                descriptor = os.open(
                    selected.name,
                    os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                    dir_fd=parent,
                )
                with os.fdopen(descriptor, "rb") as stream:
                    metadata = os.fstat(stream.fileno())
                    _private_metadata(metadata)
                    if metadata.st_size > MAX_CONTACT_CONFIG_BYTES:
                        raise ContactConfigError("too_large")
                    content = stream.read(MAX_CONTACT_CONFIG_BYTES + 1)
            finally:
                os.close(parent)
    except FileNotFoundError:
        return None
    except ContactConfigError:
        raise
    except OSError:
        raise ContactConfigError("unreadable") from None
    if len(content) > MAX_CONTACT_CONFIG_BYTES:
        raise ContactConfigError("too_large")
    try:
        value = json.loads(content.decode("utf-8"), object_pairs_hook=_duplicate_free)
    except (UnicodeError, ValueError, RecursionError):
        raise ContactConfigError("malformed") from None
    if (
        not isinstance(value, dict)
        or set(value) != {"schema_version", "contact"}
        or value["schema_version"] != "1.0"
        or not isinstance(value["contact"], dict)
        or not {"name", "email"}.issubset(value["contact"])
        or set(value["contact"]) - {"name", "email", "phone"}
    ):
        raise ContactConfigError("unsupported_format")
    try:
        contact = parse_run_contact(value["contact"])
        if contact is None:
            raise ContactConfigError("invalid_contact")
        return contact
    except RunContactError:
        raise ContactConfigError("invalid_contact") from None


def save_saved_contact(
    contact: RunContact, *, path: Path | None = None, target: Path | None = None
) -> None:
    """Atomically replace validated contact storage; never append or keep backups."""
    try:
        validated = parse_run_contact(contact)
        if validated is None:
            raise ContactConfigError("invalid_contact")
        content = (
            json.dumps(
                {"schema_version": "1.0", "contact": run_contact_to_dict(validated)},
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        ).encode("utf-8")
    except RunContactError:
        raise ContactConfigError("invalid_contact") from None
    selected = _selected_path(path, target)
    temporary: str | None = None
    parent: int | None = None
    windows_handles: list[int] = []
    try:
        if sys.platform == "win32":
            _windows_paths(selected, create=True)
            windows_handles = _windows_directory_handles(selected)
            _existing_file(selected)
            descriptor, temporary = tempfile.mkstemp(prefix=".contact-", dir=selected.parent)
        else:
            parent = _posix_parent(selected, create=True)
            _existing_file(selected, parent)
            temporary = ".contact-" + secrets.token_hex(16)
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
            _windows_paths(selected, create=False)
            _existing_file(selected)
            os.replace(temporary, selected)
        else:
            os.replace(temporary, selected.name, src_dir_fd=parent, dst_dir_fd=parent)
        temporary = None
        if parent is not None:
            os.fsync(parent)
    except ContactConfigError:
        raise
    except OSError:
        raise ContactConfigError("save_failed") from None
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
