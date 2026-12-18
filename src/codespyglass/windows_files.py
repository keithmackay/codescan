"""Bounded Windows source reads verified against the opened file handle.

The final normalized DOS/UNC handle path must equal the requested path. Leaf
reparse points are opened without traversal and rejected before any bytes read.
"""

from __future__ import annotations

import ctypes
import ntpath
import os
import stat
import sys
from pathlib import Path, PurePosixPath


def _normalize_windows_path(value: str) -> str:
    value = value.replace("/", "\\")
    if value[:8].upper() == "\\\\?\\UNC\\":
        value = "\\\\" + value[8:]
    elif value.startswith("\\\\?\\"):
        value = value[4:]
    drive, tail = ntpath.splitdrive(ntpath.normpath(value))
    # NTFS directories can be case-sensitive. Preserve component spelling;
    # caller-canonicalized roots and discovered relative names already have it.
    return (drive.upper() if len(drive) == 2 and drive[1] == ":" else drive) + tail


def _extended_path(value: str) -> str:
    if value.startswith("\\\\?\\"):
        return value
    if value.startswith("\\\\"):
        return "\\\\?\\UNC\\" + value[2:]
    return "\\\\?\\" + value


def _open_windows_file(path: Path) -> int:
    if sys.platform != "win32":
        raise OSError("Windows handle APIs are unavailable")
    import msvcrt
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
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    # GENERIC_READ, share read/write/delete, OPEN_EXISTING, OPEN_REPARSE_POINT.
    handle = create(_extended_path(str(path)), 0x80000000, 7, None, 3, 0x00200000, None)
    if handle is None or handle == ctypes.c_void_p(-1).value:
        # Keep the Windows error code: a missing file maps to FileNotFoundError,
        # which callers treat as "absent" rather than as an unsafe read.
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(int(handle), os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
    except BaseException:
        close(handle)
        raise
    # open_osfhandle transfers ownership to the CRT descriptor.
    return descriptor


def _final_windows_path(descriptor: int) -> str:
    if sys.platform != "win32":
        raise OSError("Windows handle APIs are unavailable")
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    final_path = kernel.GetFinalPathNameByHandleW
    final_path.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    final_path.restype = wintypes.DWORD
    buffer = ctypes.create_unicode_buffer(32768)
    size = final_path(msvcrt.get_osfhandle(descriptor), buffer, len(buffer), 0)
    if not size or size >= len(buffer):
        raise OSError("Source handle path could not be verified")
    return buffer.value


def read_windows_regular_file(root: Path, relative: str, max_bytes: int) -> bytes:
    """Read at most max_bytes+1, after regular-file and exact handle-path checks."""
    path = PurePosixPath(relative)
    if (
        not relative
        or not path.parts
        or path.is_absolute()
        or ".." in path.parts
        or "\\" in relative
        or ":" in relative
        or any(ord(character) < 32 for character in relative)
    ):
        raise OSError("Invalid source path")
    if type(max_bytes) is not int or max_bytes < 0:
        raise ValueError("Source read limit must be a nonnegative integer")
    if not root.is_absolute():
        raise OSError("Source root must be canonical and absolute")
    # The caller has already canonicalized the root. Resolving it again could
    # follow a replacement junction installed after inventory collection.
    requested = root / path
    descriptor = _open_windows_file(requested)
    try:
        stream = os.fdopen(descriptor, "rb")
    except BaseException:
        os.close(descriptor)
        raise
    with stream:
        metadata = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(metadata.st_mode)
            or int(getattr(metadata, "st_file_attributes", 0)) & 0x400
        ):
            raise OSError("Source is not a regular non-reparse file")
        final = _final_windows_path(stream.fileno())
        if _normalize_windows_path(final) != _normalize_windows_path(str(requested)):
            raise OSError("Source path traverses a link or changed during opening")
        return stream.read(max_bytes + 1)
