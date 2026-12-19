"""Blob-free fallback for local Git history readers on partial clones.

A partial clone (``git clone --filter=blob:none``) keeps every commit and tree
but fetches file contents on demand. CodeSpyglass never lets Git fetch
(``GIT_NO_LAZY_FETCH=1``), so diff output that needs file contents, such as
``--numstat``, fails. ``--raw --no-renames --no-abbrev`` compares tree entries
only, so commits, authors, dates and changed paths can still be measured; line
counts cannot.

Detection reads only local configuration. Nothing here touches the network.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Protocol

RAW_CHANGE_ARGS: tuple[str, ...] = ("--raw", "--no-renames", "--no-abbrev")
PARTIAL_CLONE_REASON = (
    "Partial clone without local file contents: commits, authors and changed paths were "
    "measured, but line counts are unavailable. Renamed files count as one deletion and one "
    "addition. Run `git fetch --refetch` or use a full clone to measure them."
)
UNREADABLE_HISTORY_REASON = "The selected local Git history could not be read."

# One raw diff record: ":<old mode> <new mode> <old oid> <new oid> <status>".
# With --no-renames there is no copy/rename score and exactly one path follows.
_RAW_META = re.compile(
    r":[0-7]{6} [0-7]{6} (?:[0-9a-f]{40}|[0-9a-f]{64}) (?:[0-9a-f]{40}|[0-9a-f]{64}) ([ACDMTUX])\Z"
)
# Options that only make sense for content diffs; the fallback re-adds --no-renames.
_CONTENT_DIFF_OPTIONS = frozenset(
    {"--numstat", "--shortstat", "--summary", "--find-renames", "--no-renames"}
)
_CONTENT_DIFF_PREFIXES = ("--find-renames=", "-M", "-l")
_FAILURE_CATEGORIES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("dubious ownership", "safe.directory"), "Git refused the repository's ownership"),
    (
        (
            "could not fetch",
            "lazy fetching disabled",
            "promisor",
            "missing blob",
            "missing tree",
            "bad object",
            "unable to read",
        ),
        "Git reported missing or unreadable objects",
    ),
    (("corrupt", "inflate", "loose object"), "Git reported corrupt objects"),
    (("permission denied",), "Git was denied permission to read the repository"),
    (("not a git repository",), "Git did not recognize the repository"),
    (("unknown revision", "bad revision", "ambiguous argument"), "Git could not resolve HEAD"),
)


class GitOutput(Protocol):
    """The part of a Git command result the fallback needs."""

    @property
    def returncode(self) -> int | None: ...

    @property
    def stdout(self) -> str: ...


class GitRunner(Protocol):
    def __call__(self, *args: str) -> GitOutput: ...


def raw_change_status(meta: str) -> str | None:
    """Return the one-letter status of a raw diff record, or None when malformed."""
    match = _RAW_META.fullmatch(meta)
    return match.group(1) if match else None


def parse_raw_line(line: str) -> tuple[str, str] | None:
    """Parse a newline-terminated ``--raw`` record into ``(status, path)``."""
    meta, separator, path = line.partition("\t")
    status = raw_change_status(meta)
    if not separator or status is None or not path:
        return None
    return status, path


def is_partial_clone(run: GitRunner) -> bool:
    """True when local configuration marks the repository as a partial clone."""
    marker = run("config", "--get", "extensions.partialClone")
    if marker.returncode == 0 and marker.stdout.strip():
        return True
    promisors = run("config", "--bool", "--get-regexp", r"^remote\..*\.promisor$")
    if promisors.returncode != 0:
        return False
    return any(line.rpartition(" ")[2].strip() == "true" for line in promisors.stdout.splitlines())


def raw_fallback_args(args: Sequence[str]) -> list[str]:
    """Replace content-diff options with the blob-free raw options, keeping the rest."""
    result: list[str] = []
    inserted = False
    for argument in args:
        if argument in _CONTENT_DIFF_OPTIONS or argument.startswith(_CONTENT_DIFF_PREFIXES):
            if not inserted:
                result.extend(RAW_CHANGE_ARGS)
                inserted = True
            continue
        result.append(argument)
    if not inserted:
        result.extend(RAW_CHANGE_ARGS)
    return result


def failure_category(stderr: str, returncode: int | None) -> str | None:
    """Map Git's error text to a fixed category; never echo paths or other raw text."""
    if returncode in (0, None):
        return None
    text = stderr.casefold()
    for needles, category in _FAILURE_CATEGORIES:
        if any(needle in text for needle in needles):
            return category
    return f"Git exited with status {returncode}"


def unreadable_reason(category: str | None) -> str:
    """The generic unreadable-history reason, qualified by a sanitized category."""
    if not category:
        return UNREADABLE_HISTORY_REASON
    return f"{UNREADABLE_HISTORY_REASON[:-1]} ({category})."
