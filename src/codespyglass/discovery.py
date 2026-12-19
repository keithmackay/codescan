"""Safe local file discovery and deterministic extension-based language mapping."""

from __future__ import annotations

import os
from dataclasses import dataclass
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path

from codespyglass.languages.registry import PACK_IDS, language_for_suffix, manifest
from codespyglass.legacy_names import LEGACY_OUTPUT_FOLDER

IGNORED_DIRECTORIES = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "node_modules",
    "vendor",
    "dist",
    "build",
    "target",
    "codespyglass-output",
    # Default output folder written before the rename; old reports are not source.
    LEGACY_OUTPUT_FOLDER,
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
}


# Conventional CI and automation configuration admitted without --include-hidden.
# Each entry is (path components, whole_tree): whole_tree admits every non-hidden
# file below the components; otherwise the components name exactly one file. A
# convention matches at the scan root or below any non-hidden folder (so a nested
# project's own `.github/workflows` counts). Only the components listed here may
# be hidden: `.github/secret.txt`, `.github/workflows/.env`, `.env` or `.npmrc`
# stay excluded, and user excludes and default ignored folders still win.
CONVENTIONAL_CI_PATHS: tuple[tuple[tuple[str, ...], bool], ...] = (
    ((".github", "workflows"), True),
    ((".github", "actions"), True),
    ((".github", "dependabot.yml"), False),
    ((".github", "dependabot.yaml"), False),
    ((".gitlab-ci.yml",), False),
    ((".gitlab-ci.yaml",), False),
    ((".gitlab", "ci"), True),
    ((".circleci",), True),
    ((".buildkite",), True),
    ((".azure-pipelines",), True),
    ((".drone.yml",), False),
    ((".travis.yml",), False),
    ((".woodpecker.yml",), False),
    ((".woodpecker.yaml",), False),
    ((".woodpecker",), True),
)
CONVENTIONAL_CI_PATTERNS: tuple[str, ...] = tuple(
    "/".join(parts) + ("/**" if whole_tree else "") for parts, whole_tree in CONVENTIONAL_CI_PATHS
)


def _hidden(part: str) -> bool:
    return part.startswith(".")


def _convention_match(parts: tuple[str, ...], *, directory: bool) -> bool:
    for start in range(len(parts)):
        if start and _hidden(parts[start - 1]):
            return False  # a hidden ancestor outside the convention
        rest = parts[start:]
        for prefix, whole_tree in CONVENTIONAL_CI_PATHS:
            if directory and len(rest) < len(prefix) and rest == prefix[: len(rest)]:
                return True  # on the way to a conventional path
            if rest[: len(prefix)] != prefix:
                continue
            tail = rest[len(prefix) :]
            if not whole_tree:
                if not directory and not tail:
                    return True
                continue
            if any(_hidden(part) for part in tail):
                continue
            if directory or tail:
                return True
    return False


def is_conventional_ci_path(relative_path: str) -> bool:
    """Return whether a file path is conventional CI configuration admitted by default."""
    return _convention_match(tuple(relative_path.split("/")), directory=False)


def _hidden_path_admitted(relative_path: str, *, directory: bool) -> bool:
    parts = tuple(relative_path.split("/"))
    if not any(_hidden(part) for part in parts):
        return True
    return _convention_match(parts, directory=directory)


class DiscoveryLimitExceeded(ValueError):
    """File discovery stopped at a caller-supplied result limit."""


LANGUAGE_EXTENSIONS = {
    ".cs": "C#",
    ".java": "Java",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".c": "C/C++",
    ".h": "C/C++",
    ".cc": "C/C++",
    ".hh": "C/C++",
    ".cpp": "C/C++",
    ".hpp": "C/C++",
    ".cxx": "C/C++",
    ".hxx": "C/C++",
    ".go": "Go",
    ".py": "Python",
    ".php": "PHP",
    ".rb": "Ruby",
    ".sql": "SQL",
}
# Reviewed pack manifests are the single source of language-pack extension rules.
LANGUAGE_EXTENSIONS.update(
    {
        extension: manifest(key)["name"]
        for key in PACK_IDS
        if manifest(key)["detection"] == "filename_extension"
        for extension in manifest(key)["extensions"]
    }
)


@dataclass(frozen=True)
class DiscoveredFile:
    path: Path
    relative_path: str


def _matches_exclude(relative_path: str, pattern: str) -> bool:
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


def is_excluded_path(relative_path: str, patterns: tuple[str, ...]) -> bool:
    """Return whether a normalized relative path matches an exclude pattern."""
    return any(_matches_exclude(relative_path, pattern) for pattern in patterns if pattern)


def detect_language(filename: str | Path) -> str:
    selected = language_for_suffix(Path(filename).suffix)
    if selected is not None:
        return str(manifest(selected)["name"])
    return LANGUAGE_EXTENSIONS.get(Path(filename).suffix.lower(), "unknown")


def discover_files(
    root: Path,
    excludes: tuple[str, ...] = (),
    include_hidden: bool = False,
    exclude_paths: tuple[Path, ...] = (),
    *,
    max_files: int | None = None,
) -> list[DiscoveredFile]:
    root = root.resolve(strict=True)
    if max_files is not None and (type(max_files) is not int or max_files < 1):
        raise ValueError("max_files must be a positive integer")
    excluded_relative_paths: set[str] = set()
    for excluded_path in exclude_paths:
        try:
            excluded_relative_paths.add(
                excluded_path.resolve(strict=False).relative_to(root).as_posix()
            )
        except ValueError:
            continue
    found: list[DiscoveredFile] = []
    normalized_excludes = tuple(pattern for pattern in excludes if pattern)
    for current, directories, filenames in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        current_relative = current_path.relative_to(root).as_posix()
        directories[:] = sorted(
            name
            for name in directories
            if (
                name not in IGNORED_DIRECTORIES
                and not name.endswith(".egg-info")
                and (
                    include_hidden
                    or _hidden_path_admitted(
                        name if current_relative == "." else f"{current_relative}/{name}",
                        directory=True,
                    )
                )
                and not (current_path / name).is_symlink()
                and not any(
                    _matches_exclude(
                        name if current_relative == "." else f"{current_relative}/{name}",
                        pattern,
                    )
                    for pattern in normalized_excludes
                )
                and not any(
                    excluded == (name if current_relative == "." else f"{current_relative}/{name}")
                    or (
                        name if current_relative == "." else f"{current_relative}/{name}"
                    ).startswith(excluded + "/")
                    for excluded in excluded_relative_paths
                )
            )
        )
        for filename in sorted(filenames):
            path = current_path / filename
            relative = path.relative_to(root).as_posix()
            if not include_hidden and not _hidden_path_admitted(relative, directory=False):
                continue
            if is_excluded_path(relative, normalized_excludes):
                continue
            if any(
                relative == excluded or relative.startswith(excluded + "/")
                for excluded in excluded_relative_paths
            ):
                continue
            if path.is_symlink() or not path.is_file():
                continue
            found.append(DiscoveredFile(path=path, relative_path=relative))
            if max_files is not None and len(found) > max_files:
                raise DiscoveryLimitExceeded
    return sorted(found, key=lambda item: item.relative_path.casefold())


def admitted_by_convention(relative_path: str) -> bool:
    """Return whether a discovered hidden path was admitted only by the CI convention."""
    parts = relative_path.split("/")
    return any(_hidden(part) for part in parts) and is_conventional_ci_path(relative_path)


def count_excluded_conventional_ci_files(
    root: Path,
    excludes: tuple[str, ...],
    discovered: frozenset[str] | set[str],
    exclude_paths: tuple[Path, ...] = (),
) -> int:
    """Count conventional CI files that only a user exclude kept out of ``discovered``."""
    if not any(excludes):
        return 0
    return sum(
        1
        for entry in discover_files(root, include_hidden=False, exclude_paths=exclude_paths)
        if is_conventional_ci_path(entry.relative_path) and entry.relative_path not in discovered
    )
