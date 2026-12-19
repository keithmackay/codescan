"""The scan's single definition of which files are in scope for dependency readers."""

from __future__ import annotations

from pathlib import Path

from codespyglass.discovery import DiscoveredFile, discover_files


def in_scope_paths(
    root: Path,
    excludes: tuple[str, ...] = (),
    include_hidden: bool = False,
    exclude_paths: tuple[Path, ...] = (),
) -> frozenset[str]:
    """Relative files the scan inventories, whatever their origin.

    OSV findings, the dependency inventory, declared licences and the lockfile graph
    all read only these files, so user excludes, ignored and hidden folders and the
    scan's own output apply to every dependency reader alike. Origin is never a reason
    to leave a manifest out: lockfiles in vendored (conventional or ``--vendored``) and
    generated folders stay in scope, and their records carry an origin label instead.
    """
    return frozenset(
        entry.relative_path
        for entry in discover_files(
            root, excludes=excludes, include_hidden=include_hidden, exclude_paths=exclude_paths
        )
    )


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
