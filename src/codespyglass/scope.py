"""The scan's single definition of which files are in scope for dependency readers."""

from __future__ import annotations

from pathlib import Path

from codespyglass.analyzers.inventory import FileInventory
from codespyglass.discovery import DiscoveredFile, discover_files
from codespyglass.file_classification import classify_file

_OUT_OF_SCOPE_CATEGORIES = {"generated_build", "third_party"}


def is_scope_category(relative_path: str) -> bool:
    """False for generated/build and third-party output, which no dependency reader uses.

    A folder the user declared vendored (``--vendored``) is third-party for code
    metrics but stays in dependency scope, so its lockfiles are still inventoried
    and checked for known advisories. Conventional third-party output such as
    ``third_party/`` or build output inside the vendored copy stays out.
    """
    probe = FileInventory(relative_path, "", 0, 0, 0, 0)
    selected = classify_file(probe)
    return selected.declared_vendored or selected.category not in _OUT_OF_SCOPE_CATEGORIES


def in_scope_paths(
    root: Path,
    excludes: tuple[str, ...] = (),
    include_hidden: bool = False,
    exclude_paths: tuple[Path, ...] = (),
) -> frozenset[str]:
    """Relative files the scan inventories, minus generated/build and third-party output.

    OSV findings, the dependency inventory, declared licences and the lockfile graph
    all read only these files, so user excludes, ignored and hidden folders, the
    scan's own output and build output apply to every dependency reader alike.
    """
    scope: set[str] = set()
    for entry in discover_files(
        root, excludes=excludes, include_hidden=include_hidden, exclude_paths=exclude_paths
    ):
        if is_scope_category(entry.relative_path):
            scope.add(entry.relative_path)
    return frozenset(scope)


def scoped_files(
    root: Path,
    scope_paths: frozenset[str] | None = None,
    *,
    excludes: tuple[str, ...] = (),
    include_hidden: bool = False,
    exclude_paths: tuple[Path, ...] = (),
) -> list[DiscoveredFile]:
    """In-scope files in the discovery order; ``scope_paths`` from the scan wins."""
    if scope_paths is None:
        scope_paths = in_scope_paths(root, excludes, include_hidden, exclude_paths)
    resolved = root.resolve(strict=True)
    return [
        DiscoveredFile(path=resolved / relative, relative_path=relative)
        for relative in sorted(scope_paths, key=str.casefold)
    ]
