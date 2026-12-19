"""Relative-path glob matching shared by ``--exclude`` and ``--vendored``.

A pattern without ``/`` matches a path component at any depth; a pattern with
``/`` is anchored to the scan root; ``**`` spans zero or more directories.
Backslashes are normalized to ``/`` so patterns behave alike on every platform.
"""

from __future__ import annotations

from collections.abc import Iterable
from fnmatch import fnmatchcase
from functools import cache


def matches_glob(relative_path: str, pattern: str) -> bool:
    """Return whether one normalized relative path matches one pattern."""
    normalized = pattern.replace("\\", "/").strip("/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if not normalized:
        return False
    path_parts = relative_path.split("/")
    pattern_parts = normalized.split("/")
    if len(pattern_parts) == 1:
        return any(fnmatchcase(part, pattern_parts[0]) for part in path_parts)

    @cache
    def match(path_index: int, pattern_index: int) -> bool:
        if pattern_index == len(pattern_parts):
            return path_index == len(path_parts)
        if pattern_parts[pattern_index] == "**":
            return match(path_index, pattern_index + 1) or (
                path_index < len(path_parts) and match(path_index + 1, pattern_index)
            )
        return (
            path_index < len(path_parts)
            and fnmatchcase(path_parts[path_index], pattern_parts[pattern_index])
            and match(path_index + 1, pattern_index + 1)
        )

    return match(0, 0)


def matches_any_glob(relative_path: str, patterns: Iterable[str]) -> bool:
    """Return whether the path itself matches any non-empty pattern."""
    return any(matches_glob(relative_path, pattern) for pattern in patterns if pattern)


def matches_glob_subtree(relative_path: str, patterns: Iterable[str]) -> bool:
    """Return whether the path or one of its parent folders matches a pattern.

    Discovery skips the whole subtree of an excluded folder, so a folder pattern
    such as ``libs/upstream-sdk`` covers every file beneath it. This applies the same
    subtree meaning to a single file path.
    """
    selected = tuple(pattern for pattern in patterns if pattern)
    if not selected:
        return False
    parts = relative_path.replace("\\", "/").split("/")
    return any(
        matches_any_glob("/".join(parts[:index]), selected) for index in range(1, len(parts) + 1)
    )
