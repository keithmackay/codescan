"""Bounded, read-only commit evidence for delivery-work analysis.

Commit IDs are retained only in this private normalized layer. Callers must not
render them in the public report by default. Classification and work-item links
are deliberately outside this collector: no purpose is inferred from commit
subjects, paths, authors, or conventional-commit prefixes.
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar, Literal

from codespyglass.git_partial_clone import unreadable_reason
from codespyglass.repository_activity import (
    GIT_TIMEOUT_SECONDS,
    HISTORY_COMMIT_LIMIT,
    MAX_GIT_OUTPUT_BYTES,
    TOTAL_TIMEOUT_SECONDS,
    _git,
)

DeliveryHistoryState = Literal["completed", "partial", "unavailable"]
_OID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
_REPOSITORY_ID = re.compile(r"[a-f0-9]{64}\Z")
# Frozen bytes from the former product name: saved repository ids depend on them.
_DOMAIN = b"codescan-delivery-repository-v1\0"
_UNAVAILABLE_REPOSITORY_ID = hashlib.sha256(_DOMAIN + b"unavailable").hexdigest()


@dataclass(frozen=True)
class CommitObservation:
    """Private Git facts required for deduplication, time buckets, and diff scope."""

    repository_id: str
    object_format: str
    oid: str
    parents: tuple[str, ...]
    committed_at: str
    changed_path_count: int

    _FIELDS: ClassVar[frozenset[str]] = frozenset(
        {"repository_id", "object_format", "oid", "parents", "committed_at", "changed_path_count"}
    )

    def __post_init__(self) -> None:
        if (
            not _REPOSITORY_ID.fullmatch(self.repository_id)
            or self.object_format not in {"sha1", "sha256"}
            or not _OID.fullmatch(self.oid)
            or len(self.oid) != (40 if self.object_format == "sha1" else 64)
            or not isinstance(self.parents, tuple)
            or any(
                not isinstance(parent, str)
                or not _OID.fullmatch(parent)
                or len(parent) != (40 if self.object_format == "sha1" else 64)
                for parent in self.parents
            )
            or type(self.changed_path_count) is not int
            or self.changed_path_count < 1
        ):
            raise ValueError("Invalid private delivery commit observation.")
        try:
            stamp = datetime.fromisoformat(self.committed_at)
        except (ValueError, TypeError):
            raise ValueError("Invalid delivery commit timestamp.") from None
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError("Delivery commit timestamp must include a UTC offset.")
        normalized = stamp.astimezone(UTC).isoformat().replace("+00:00", "Z")
        object.__setattr__(self, "committed_at", normalized)


@dataclass(frozen=True)
class DeliveryHistory:
    """One pinned local HEAD observation with explicit omissions and exclusions."""

    repository_id: str
    object_format: str
    status: DeliveryHistoryState
    commits: tuple[CommitObservation, ...]
    excluded_merges: int
    excluded_empty: int
    omitted_commits: int
    reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        if (
            not _REPOSITORY_ID.fullmatch(self.repository_id)
            or self.object_format not in {"sha1", "sha256", "unknown"}
            or self.status not in {"completed", "partial", "unavailable"}
            or not isinstance(self.commits, tuple)
            or any(
                not isinstance(commit, CommitObservation)
                or commit.repository_id != self.repository_id
                or commit.object_format != self.object_format
                for commit in self.commits
            )
            or any(
                type(value) is not int or value < 0
                for value in (self.excluded_merges, self.excluded_empty, self.omitted_commits)
            )
            or not isinstance(self.reasons, tuple)
            or any(not isinstance(reason, str) or not reason for reason in self.reasons)
            or (self.status == "completed" and self.reasons)
            or (self.status == "unavailable" and self.commits)
        ):
            raise ValueError("Invalid delivery history collection.")


def _result(
    root: Path, *args: str, deadline: float, output_limit: int = MAX_GIT_OUTPUT_BYTES
) -> tuple[str | None, str | None]:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None, "The delivery history time limit was reached."
    result = _git(
        root,
        *args,
        timeout=min(GIT_TIMEOUT_SECONDS, remaining),
        max_output_bytes=output_limit,
    )
    if result.reason:
        return None, result.reason
    if result.returncode != 0:
        return None, unreadable_reason(result.category)
    return result.stdout, None


def _unavailable(reason: str) -> DeliveryHistory:
    return DeliveryHistory(
        _UNAVAILABLE_REPOSITORY_ID,
        "unknown",
        "unavailable",
        (),
        0,
        0,
        0,
        (reason,),
    )


def _repository_identity(root: Path, deadline: float) -> tuple[str | None, str]:
    top, reason = _result(root, "rev-parse", "--show-toplevel", deadline=deadline)
    if reason or top is None:
        return None, "This folder is not an available local Git worktree."
    try:
        if Path(top.strip()).resolve(strict=True) != root:
            return None, "The selected folder is not the exact Git worktree root."
    except (OSError, ValueError, RuntimeError):
        return None, "The selected folder is not the exact Git worktree root."

    common, reason = _result(root, "rev-parse", "--git-common-dir", deadline=deadline)
    if reason or common is None or not common.strip():
        return None, "The Git common directory could not be verified."
    common_path = Path(common.strip())
    if not common_path.is_absolute():
        common_path = root / common_path
    try:
        canonical = common_path.resolve(strict=True)
        if not canonical.is_dir():
            return None, "The Git common directory could not be verified."
        identity = canonical.stat()
        if not identity:
            return None, "The Git common directory could not be verified."
        # Hash the canonical identity, not the returned path string. The digest
        # is stable across worktrees sharing a common Git directory.
        material = f"{canonical}\0{identity.st_dev}\0{identity.st_ino}".encode()
    except (OSError, ValueError, RuntimeError, UnicodeError):
        return None, "The Git common directory could not be verified."

    object_format, reason = _result(root, "rev-parse", "--show-object-format", deadline=deadline)
    if reason or object_format is None or object_format.strip() not in {"sha1", "sha256"}:
        return None, "The Git object format is unsupported or unavailable."
    return hashlib.sha256(_DOMAIN + material).hexdigest(), object_format.strip()


def _timestamp(seconds: str) -> str | None:
    if not re.fullmatch(r"-?[0-9]{1,16}", seconds):
        return None
    try:
        return datetime.fromtimestamp(int(seconds), tz=UTC).isoformat().replace("+00:00", "Z")
    except (OverflowError, OSError, ValueError):
        return None


def collect_delivery_history(
    root: Path, *, max_commits: int = HISTORY_COMMIT_LIMIT
) -> DeliveryHistory:
    """Collect non-merge, non-empty commits reachable from a locally pinned HEAD.

    History is read-only and local-only. The returned records contain no
    author, message, remote, root, common-directory, or changed-path strings.
    A shallow history, cap, malformed object, interrupted capture, or budget
    limit is explicitly partial.
    """
    if type(max_commits) is not int or not 1 <= max_commits <= HISTORY_COMMIT_LIMIT:
        raise ValueError(f"max_commits must be between 1 and {HISTORY_COMMIT_LIMIT}.")
    try:
        selected_root = root.resolve(strict=True)
        if not selected_root.is_dir() or (selected_root / ".git").is_symlink():
            return _unavailable("The selected folder is not an available local Git worktree.")
    except (OSError, ValueError, RuntimeError):
        return _unavailable("The selected folder is not an available local Git worktree.")

    deadline = time.monotonic() + TOTAL_TIMEOUT_SECONDS
    identity = _repository_identity(selected_root, deadline)
    repository_id, object_format = identity
    if repository_id is None:
        return _unavailable(object_format)

    reasons: list[str] = []
    head_text, reason = _result(selected_root, "rev-parse", "--verify", "HEAD", deadline=deadline)
    if reason or head_text is None:
        return _unavailable("The selected local HEAD could not be pinned.")
    head = head_text.strip().lower()
    oid_length = 40 if object_format == "sha1" else 64
    if len(head) != oid_length or not _OID.fullmatch(head):
        return _unavailable("The selected local HEAD was malformed.")

    shallow_text, shallow_reason = _result(
        selected_root, "rev-parse", "--is-shallow-repository", deadline=deadline
    )
    if shallow_reason or shallow_text is None or shallow_text.strip() not in {"true", "false"}:
        reasons.append("The repository shallow-history state could not be established.")
        shallow = None
    else:
        shallow = shallow_text.strip() == "true"
        if shallow:
            reasons.append("History is shallow; older commits may be unavailable.")

    count_text, count_reason = _result(
        selected_root, "rev-list", "--count", head, deadline=deadline, output_limit=1024
    )
    reachable_count: int | None = None
    if count_reason or count_text is None or not re.fullmatch(r"[0-9]{1,20}\s*", count_text):
        reasons.append("The complete reachable-commit count could not be established.")
    else:
        reachable_count = int(count_text.strip())

    history_text, history_reason = _result(
        selected_root,
        "rev-list",
        "--timestamp",
        "--parents",
        "--topo-order",
        f"--max-count={max_commits}",
        head,
        deadline=deadline,
    )
    if history_reason or history_text is None:
        return DeliveryHistory(
            repository_id,
            object_format,
            "unavailable",
            (),
            0,
            0,
            reachable_count or 0,
            (*reasons, history_reason or "The selected local history could not be read."),
        )

    if reachable_count is None:
        # Bound the claim to omissions observed beyond the requested prefix.
        probe_text, probe_reason = _result(
            selected_root,
            "rev-list",
            "--timestamp",
            "--parents",
            "--topo-order",
            f"--max-count={max_commits + 1}",
            head,
            deadline=deadline,
        )
        if (
            probe_text is not None
            and probe_reason is None
            and len(probe_text.splitlines()) > max_commits
        ):
            omitted = 1
        else:
            omitted = 0
            if probe_reason:
                reasons.append("Whether history was truncated could not be established.")
    else:
        omitted = max(0, reachable_count - max_commits)
        if omitted:
            reasons.append("The configured commit limit was reached; the history is partial.")

    history_lines = history_text.splitlines()
    if reachable_count is not None and len(history_lines) < min(reachable_count, max_commits):
        missing = min(reachable_count, max_commits) - len(history_lines)
        omitted += missing
        reasons.append("Some reachable commit metadata was not returned by Git.")
    commits: list[CommitObservation] = []
    excluded_merges = 0
    excluded_empty = 0
    for line_index, line in enumerate(history_lines):
        if time.monotonic() >= deadline:
            omitted += len(history_lines) - line_index
            reasons.append(
                "The delivery history time limit was reached before collection completed."
            )
            break
        fields = line.split()
        if len(fields) < 2:
            omitted += 1
            reasons.append("Malformed commit metadata was omitted.")
            continue
        committed_at = _timestamp(fields[0])
        oid = fields[1].lower()
        parents = tuple(parent.lower() for parent in fields[2:])
        if (
            committed_at is None
            or len(oid) != oid_length
            or not _OID.fullmatch(oid)
            or any(len(parent) != oid_length or not _OID.fullmatch(parent) for parent in parents)
        ):
            omitted += 1
            reasons.append("Malformed commit metadata was omitted.")
            continue
        if len(parents) > 1:
            excluded_merges += 1
            continue
        changed_text, changed_reason = _result(
            selected_root,
            "diff-tree",
            "--root",
            "--no-commit-id",
            "-r",
            "--name-only",
            "-z",
            "--no-renames",
            "--no-ext-diff",
            "--no-textconv",
            oid,
            deadline=deadline,
        )
        if changed_reason or changed_text is None:
            omitted += 1
            reasons.append("A commit change summary could not be read and was omitted.")
            continue
        changed_paths = [item for item in changed_text.split("\0") if item]
        if not changed_paths:
            excluded_empty += 1
            continue
        try:
            commits.append(
                CommitObservation(
                    repository_id, object_format, oid, parents, committed_at, len(changed_paths)
                )
            )
        except ValueError:
            omitted += 1
            reasons.append("Malformed commit metadata was omitted.")

    head_after, after_reason = _result(
        selected_root, "rev-parse", "--verify", "HEAD", deadline=deadline
    )
    if after_reason or head_after is None or head_after.strip().lower() != head:
        reasons.append(
            "The checked-out HEAD changed during collection; evidence remains pinned to its captured value."
        )
    status: DeliveryHistoryState = "partial" if reasons else "completed"
    return DeliveryHistory(
        repository_id,
        object_format,
        status,
        tuple(commits),
        excluded_merges,
        excluded_empty,
        omitted,
        tuple(dict.fromkeys(reasons)),
    )
