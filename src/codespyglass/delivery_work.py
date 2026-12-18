"""Offline quarterly work-purpose classification over read-only Git evidence.

The classifier never guesses work purpose from commit wording. A commit is
Unknown until a reviewed, append-only overlay assigns it to one of the three
purpose categories. Git history is evidence of activity, not effort or value.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from codespyglass.delivery_git import CommitObservation, DeliveryHistory

WorkCategory = Literal["Innovation", "KTLO", "Maintenance", "Unknown"]
PURPOSE_CATEGORIES: tuple[WorkCategory, ...] = (
    "Innovation",
    "KTLO",
    "Maintenance",
    "Unknown",
)
OVERLAY_VERSION = "1.0"
_CATEGORY_SET = frozenset(PURPOSE_CATEGORIES)


class DeliveryWorkError(ValueError):
    """A fixed safe error for invalid local delivery-work evidence."""


@dataclass(frozen=True)
class ClassificationEvent:
    """One immutable human-reviewed classification decision."""

    event_id: str
    repository_id: str
    object_format: str
    commit_oid: str
    category: WorkCategory
    reviewer: str
    rationale: str
    decided_at: str
    supersedes: str | None = None
    taxonomy_version: str = "1.0"
    confidence: str = "reviewed"

    def __post_init__(self) -> None:
        if not isinstance(self.event_id, str) or not re.fullmatch(r"[a-f0-9]{32}", self.event_id):
            raise DeliveryWorkError("Classification event ID is invalid.")
        if not isinstance(self.repository_id, str) or not re.fullmatch(
            r"[a-f0-9]{64}", self.repository_id
        ):
            raise DeliveryWorkError("Repository identity is invalid.")
        if not isinstance(self.object_format, str):
            raise DeliveryWorkError("Commit identity is invalid.")
        oid_length = (
            40 if self.object_format == "sha1" else 64 if self.object_format == "sha256" else 0
        )
        if (
            not oid_length
            or not isinstance(self.commit_oid, str)
            or not re.fullmatch(rf"[a-f0-9]{{{oid_length}}}", self.commit_oid)
        ):
            raise DeliveryWorkError("Commit identity is invalid.")
        if not isinstance(self.category, str) or self.category not in _CATEGORY_SET:
            raise DeliveryWorkError("Classification category is invalid.")
        # Unknown is a reviewed withdrawal/retraction of the preceding label.
        if (
            not isinstance(self.reviewer, str)
            or not self.reviewer.isprintable()
            or not 1 <= len(self.reviewer.strip()) <= 120
        ):
            raise DeliveryWorkError("Reviewer is required and must be at most 120 characters.")
        if (
            not isinstance(self.rationale, str)
            or not self.rationale.isprintable()
            or not 8 <= len(self.rationale.strip()) <= 1000
        ):
            raise DeliveryWorkError("A rationale of 8–1,000 characters is required.")
        if not isinstance(self.decided_at, str):
            raise DeliveryWorkError("Decision time must be a UTC timestamp.")
        try:
            parsed = datetime.fromisoformat(self.decided_at)
        except ValueError as exc:
            raise DeliveryWorkError("Decision time must be a UTC timestamp.") from exc
        offset = parsed.utcoffset()
        if offset is None or offset.total_seconds() != 0:
            raise DeliveryWorkError("Decision time must be a UTC timestamp.")
        if self.supersedes is not None and (
            not isinstance(self.supersedes, str)
            or not re.fullmatch(r"[a-f0-9]{32}", self.supersedes)
        ):
            raise DeliveryWorkError("Superseded event ID is invalid.")
        if self.taxonomy_version != "1.0" or self.confidence != "reviewed":
            raise DeliveryWorkError("Classification decision version or confidence is unsupported.")

    @classmethod
    def from_dict(cls, value: object) -> ClassificationEvent:
        keys = {
            "event_id",
            "repository_id",
            "object_format",
            "commit_oid",
            "category",
            "reviewer",
            "rationale",
            "decided_at",
            "supersedes",
            "taxonomy_version",
            "confidence",
        }
        if not isinstance(value, dict) or set(value) != keys:
            raise DeliveryWorkError("Classification overlay has an invalid event shape.")
        return cls(**value)

    def to_dict(self) -> dict[str, str | None]:
        return {
            "event_id": self.event_id,
            "repository_id": self.repository_id,
            "object_format": self.object_format,
            "commit_oid": self.commit_oid,
            "category": self.category,
            "reviewer": self.reviewer,
            "rationale": self.rationale,
            "decided_at": self.decided_at,
            "supersedes": self.supersedes,
            "taxonomy_version": self.taxonomy_version,
            "confidence": self.confidence,
        }


def parse_overlay(
    payload: str | bytes, *, max_bytes: int = 16 * 1024 * 1024
) -> tuple[ClassificationEvent, ...]:
    """Parse strict append-only overlay JSON; no unknown or duplicate event IDs."""
    if not isinstance(payload, (str, bytes)):
        raise DeliveryWorkError("Classification overlay is invalid.")
    try:
        raw = payload.encode("utf-8") if isinstance(payload, str) else payload
    except UnicodeError as exc:
        raise DeliveryWorkError("Classification overlay is not valid UTF-8.") from exc
    if len(raw) > max_bytes:
        raise DeliveryWorkError("Classification overlay exceeds its size limit.")
    try:

        def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
            result: dict[str, object] = {}
            for key, item in pairs:
                if key in result:
                    raise DeliveryWorkError("Classification overlay contains duplicate JSON keys.")
                result[key] = item
            return result

        value = json.loads(
            raw,
            object_pairs_hook=unique_object,
            parse_constant=lambda _: (_ for _ in ()).throw(
                DeliveryWorkError("Classification overlay contains an invalid number.")
            ),
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise DeliveryWorkError("Classification overlay is invalid JSON.") from exc
    if not isinstance(value, dict) or set(value) != {"schema_version", "events"}:
        raise DeliveryWorkError("Classification overlay has an invalid top-level shape.")
    if value["schema_version"] != OVERLAY_VERSION or not isinstance(value["events"], list):
        raise DeliveryWorkError("Classification overlay version is unsupported.")
    if len(value["events"]) > 100_000:
        raise DeliveryWorkError("Classification overlay contains too many events.")
    events = tuple(ClassificationEvent.from_dict(item) for item in value["events"])
    by_id: dict[str, ClassificationEvent] = {}
    latest: dict[tuple[str, str, str], str] = {}
    for event in events:
        if event.event_id in by_id:
            raise DeliveryWorkError("Classification overlay repeats an event ID.")
        key = (event.repository_id, event.object_format, event.commit_oid)
        previous = latest.get(key)
        if event.supersedes != previous:
            raise DeliveryWorkError(
                "Classification history must append and supersede the prior decision."
            )
        by_id[event.event_id] = event
        latest[key] = event.event_id
    return events


def latest_decisions(
    events: tuple[ClassificationEvent, ...],
) -> dict[tuple[str, str, str], ClassificationEvent]:
    latest: dict[tuple[str, str, str], ClassificationEvent] = {}
    for event in events:
        latest[(event.repository_id, event.object_format, event.commit_oid)] = event
    return latest


def create_classification_event(
    commit: CommitObservation,
    category: WorkCategory,
    reviewer: str,
    rationale: str,
    *,
    supersedes: str | None = None,
    decided_at: datetime | None = None,
) -> ClassificationEvent:
    """Create a reviewed event; the default clock is captured once in UTC."""
    timestamp = (decided_at or datetime.now(UTC)).astimezone(UTC)
    return ClassificationEvent(
        secrets.token_hex(16),
        commit.repository_id,
        commit.object_format,
        commit.oid,
        category,
        reviewer,
        rationale,
        timestamp.isoformat().replace("+00:00", "Z"),
        supersedes,
    )


def default_overlay_path(repository_id: str) -> Path:
    """Return the user-local overlay path; the target tree is never used."""
    if not re.fullmatch(r"[a-f0-9]{64}", repository_id):
        raise DeliveryWorkError("Repository identity is invalid.")
    from codespyglass.project_preferences import ProjectPreferencesError, _config_base

    try:
        return _config_base() / "delivery-work" / f"{repository_id}.json"
    except ProjectPreferencesError as exc:
        raise DeliveryWorkError("The local classification store is unavailable.") from exc


def _validate_store_path(path: Path, target: Path | None) -> Path:
    if not isinstance(path, Path) or not path.is_absolute() or ".." in path.parts:
        raise DeliveryWorkError("The classification overlay path must be absolute.")
    try:
        resolved_target = target.resolve(strict=True) if target else None
        resolved_parent = path.parent.resolve(strict=False)
        if resolved_target is not None and (
            path.resolve(strict=False) == resolved_target
            or path.resolve(strict=False).is_relative_to(resolved_target)
        ):
            raise DeliveryWorkError("Store classification overlays outside the project folder.")
        if resolved_parent == Path(path.anchor):
            raise DeliveryWorkError(
                "Choose a dedicated private folder for the classification overlay."
            )
        return path
    except (OSError, RuntimeError, ValueError) as exc:
        if isinstance(exc, DeliveryWorkError):
            raise
        raise DeliveryWorkError("The classification overlay path could not be resolved.") from None


def load_classification_overlay(
    repository_id: str, *, path: Path | None = None, target: Path | None = None
) -> tuple[ClassificationEvent, ...]:
    selected = _validate_store_path(path or default_overlay_path(repository_id), target)
    try:
        if sys.platform == "win32":
            from codespyglass.contact_config import _windows_paths
            from codespyglass.windows_files import read_windows_regular_file

            _windows_paths(selected, create=False)
            try:
                content = read_windows_regular_file(
                    selected.parent, selected.name, 16 * 1024 * 1024
                )
            except FileNotFoundError:
                return ()
        else:
            from codespyglass.contact_config import _posix_parent, _private_metadata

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
                    if metadata.st_size > 16 * 1024 * 1024:
                        raise DeliveryWorkError("Classification overlay exceeds its size limit.")
                    content = stream.read(16 * 1024 * 1024 + 1)
            finally:
                os.close(parent)
    except FileNotFoundError:
        return ()
    except (OSError, ValueError) as exc:
        if isinstance(exc, DeliveryWorkError):
            raise
        raise DeliveryWorkError(
            "The private classification overlay could not be read safely."
        ) from None
    events = parse_overlay(content)
    if any(event.repository_id != repository_id for event in events):
        raise DeliveryWorkError("Classification overlay belongs to another repository.")
    return events


def save_classification_overlay(
    repository_id: str,
    events: tuple[ClassificationEvent, ...],
    *,
    path: Path | None = None,
    target: Path | None = None,
) -> Path:
    """Atomically save private overlay JSON outside the target repository."""
    selected = _validate_store_path(path or default_overlay_path(repository_id), target)
    if any(event.repository_id != repository_id for event in events):
        raise DeliveryWorkError("Classification overlay belongs to another repository.")
    validated = parse_overlay(
        json.dumps(
            {"schema_version": OVERLAY_VERSION, "events": [event.to_dict() for event in events]},
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
        )
    )
    if validated != events:
        raise DeliveryWorkError("Classification overlay could not be validated.")
    content = (
        json.dumps(
            {"schema_version": OVERLAY_VERSION, "events": [event.to_dict() for event in events]},
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")
    if len(content) > 16 * 1024 * 1024:
        raise DeliveryWorkError("Classification overlay exceeds its size limit.")
    temporary: str | None = None
    parent: int | None = None
    handles: list[int] = []
    try:
        if sys.platform == "win32":
            from codespyglass.contact_config import _windows_directory_handles, _windows_paths

            _windows_paths(selected, create=True)
            handles = _windows_directory_handles(selected)
            descriptor, temporary = tempfile.mkstemp(prefix=".delivery-", dir=selected.parent)
        else:
            from codespyglass.contact_config import _existing_file, _posix_parent

            parent = _posix_parent(selected, create=True)
            _existing_file(selected, parent)
            temporary = ".delivery-" + secrets.token_hex(16)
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
            from codespyglass.contact_config import _existing_file, _windows_paths

            _windows_paths(selected, create=False)
            _existing_file(selected)
            os.replace(temporary, selected)
        else:
            os.replace(temporary, selected.name, src_dir_fd=parent, dst_dir_fd=parent)
            os.fsync(parent)
        temporary = None
    except (OSError, ValueError) as exc:
        if isinstance(exc, DeliveryWorkError):
            raise
        raise DeliveryWorkError(
            "The private classification overlay could not be saved safely."
        ) from None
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
        if handles:
            from codespyglass.contact_config import _close_windows_handles

            _close_windows_handles(handles)
    return selected


def append_classification(
    commit: CommitObservation,
    category: WorkCategory,
    reviewer: str,
    rationale: str,
    *,
    path: Path | None = None,
    target: Path | None = None,
    decided_at: datetime | None = None,
) -> tuple[Path, ClassificationEvent]:
    """Append a reviewed override without changing Git objects or references."""
    selected = _validate_store_path(path or default_overlay_path(commit.repository_id), target)
    try:
        from codespyglass.release_loader import BootstrapError, installation_lock

        if sys.platform == "win32":
            from codespyglass.contact_config import _windows_paths

            _windows_paths(selected, create=True)
        else:
            from codespyglass.contact_config import _posix_parent

            parent = _posix_parent(selected, create=True)
            os.close(parent)

        with installation_lock(selected.parent):
            existing = load_classification_overlay(
                commit.repository_id, path=selected, target=target
            )
            latest = latest_decisions(existing).get(
                (commit.repository_id, commit.object_format, commit.oid)
            )
            event = create_classification_event(
                commit,
                category,
                reviewer,
                rationale,
                supersedes=latest.event_id if latest is not None else None,
                decided_at=decided_at,
            )
            selected = save_classification_overlay(
                commit.repository_id, (*existing, event), path=selected, target=target
            )
            return selected, event
    except BootstrapError as exc:
        raise DeliveryWorkError("The private classification overlay is busy or unsafe.") from exc


def _period_start(as_of: datetime) -> datetime:
    return datetime(as_of.year, ((as_of.month - 1) // 3) * 3 + 1, 1, tzinfo=UTC)


def completed_quarters(as_of: datetime) -> tuple[tuple[str, datetime, datetime], ...]:
    """Return the twelve completed UTC calendar quarters before ``as_of``."""
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise DeliveryWorkError("Report cutoff must include a timezone.")
    cutoff = as_of.astimezone(UTC)
    cursor = _period_start(cutoff)
    periods: list[tuple[str, datetime, datetime]] = []
    for _ in range(12):
        end = cursor
        month = end.month - 3
        year = end.year
        if month <= 0:
            month += 12
            year -= 1
        start = datetime(year, month, 1, tzinfo=UTC)
        q = (start.month - 1) // 3 + 1
        periods.append((f"{start.year}-Q{q}", start, end))
        cursor = start
    return tuple(reversed(periods))


def _commit_time(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise DeliveryWorkError("A collected commit has an invalid committer timestamp.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise DeliveryWorkError("A collected commit timestamp must include a timezone.")
    return parsed.astimezone(UTC)


def _eligible(history: DeliveryHistory) -> tuple[CommitObservation, ...]:
    return tuple(
        commit
        for commit in history.commits
        if len(commit.parents) <= 1 and commit.changed_path_count > 0
    )


def build_work_mix(
    histories: tuple[DeliveryHistory, ...],
    overlay_events: tuple[ClassificationEvent, ...] = (),
    *,
    as_of: datetime | None = None,
) -> dict[str, object]:
    """Build exact quarterly commit counts; unsupported evidence stays Unknown."""
    if not histories or len(histories) > 100:
        raise DeliveryWorkError("At most 100 repositories can be included in one delivery report.")
    as_of = as_of or datetime.now(UTC)
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise DeliveryWorkError("Report cutoff must include a timezone.")
    as_of = as_of.astimezone(UTC)
    periods = completed_quarters(as_of)
    start, end = periods[0][1], _period_start(as_of)
    decisions = latest_decisions(overlay_events)
    repositories = {
        history.repository_id for history in histories if history.status != "unavailable"
    }
    quarter_complete = {period[0]: True for period in periods}
    excluded_merges = sum(history.excluded_merges for history in histories)
    excluded_empty = sum(history.excluded_empty for history in histories)
    omitted_commits = 0
    memberships: dict[tuple[str, str], set[str]] = {}
    unique_commits: dict[tuple[str, str], CommitObservation] = {}
    for history in histories:
        if history.status != "completed":
            for period_id, period_begin, period_finish in periods:
                quarter_complete[period_id] = False
        omitted_commits += history.omitted_commits
        for commit in history.commits:
            oid_key = (commit.object_format, commit.oid)
            memberships.setdefault(oid_key, set()).add(commit.repository_id)
            if oid_key in unique_commits:
                continue
            unique_commits[oid_key] = commit
    eligible_by_quarter: dict[str, list[CommitObservation]] = {period[0]: [] for period in periods}
    q_start = _period_start(as_of)
    qtd_commits: list[CommitObservation] = []
    for commit in unique_commits.values():
        if len(commit.parents) > 1 or commit.changed_path_count <= 0:
            continue
        timestamp = _commit_time(commit.committed_at)
        if q_start <= timestamp <= as_of:
            qtd_commits.append(commit)
        if start <= timestamp < end:
            quarter = f"{timestamp.year}-Q{(timestamp.month - 1) // 3 + 1}"
            eligible_by_quarter[quarter].append(commit)

    observed_memberships = {
        (repository_id, object_format, oid)
        for (object_format, oid), repository_ids in memberships.items()
        for repository_id in repository_ids
    }

    def category_for(commit: CommitObservation) -> WorkCategory:
        possible = {
            decisions[(repository_id, commit.object_format, commit.oid)].category
            for repository_id in memberships[(commit.object_format, commit.oid)]
            if (repository_id, commit.object_format, commit.oid) in decisions
        }
        if len(possible) == 1:
            return next(iter(possible))
        return "Unknown"

    quarter_rows: list[dict[str, object]] = []
    totals: Counter[str] = Counter()
    for quarter, quarter_start, quarter_end in periods:
        category_counts: Counter[str] = Counter()
        for commit in eligible_by_quarter[quarter]:
            category_counts[category_for(commit)] += 1
        eligible_count = sum(category_counts.values())
        totals.update(category_counts)
        available_repositories = len(repositories)
        collection_status = (
            "unavailable"
            if available_repositories == 0
            else "partial"
            if not quarter_complete[quarter]
            else "completed"
        )
        row: dict[str, object] = {
            "period": quarter,
            "start_utc": quarter_start.isoformat().replace("+00:00", "Z"),
            "end_utc": quarter_end.isoformat().replace("+00:00", "Z"),
            "status": collection_status,
            "eligible_commits": eligible_count,
            "counts": {category: category_counts[category] for category in PURPOSE_CATEGORIES},
            "shares": {
                category: round(category_counts[category] / eligible_count, 6)
                if eligible_count
                else None
                for category in PURPOSE_CATEGORIES
            },
        }
        quarter_rows.append(row)

    q_category_counts: Counter[str] = Counter()
    for commit in qtd_commits:
        q_category_counts[category_for(commit)] += 1
    q_total = sum(q_category_counts.values())
    reviewable = sum(totals.values())
    classified = totals["Innovation"] + totals["KTLO"] + totals["Maintenance"]
    quarter_to_date = {
        "period": f"{as_of.year}-Q{(as_of.month - 1) // 3 + 1} to date",
        "start_utc": q_start.isoformat().replace("+00:00", "Z"),
        "end_utc": as_of.isoformat().replace("+00:00", "Z"),
        "status": (
            "unavailable"
            if not repositories
            else "partial"
            if any(history.status != "completed" for history in histories)
            else "completed"
        ),
        "eligible_commits": q_total,
        "counts": {category: q_category_counts[category] for category in PURPOSE_CATEGORIES},
        "shares": {
            category: round(q_category_counts[category] / q_total, 6) if q_total else None
            for category in PURPOSE_CATEGORIES
        },
    }
    return {
        "schema_version": "1.0",
        "taxonomy_version": "1.0",
        "collected_at": as_of.isoformat().replace("+00:00", "Z"),
        "period_policy": "12 completed UTC calendar quarters before the current quarter; current quarter separate",
        "scope": {
            "repositories": len(repositories),
            "basis": "local HEAD ancestry; exact Git object deduplication",
        },
        "status": (
            "unavailable"
            if not repositories
            else "partial"
            if any(history.status != "completed" for history in histories)
            else "completed"
        ),
        "coverage": {
            "eligible_commits": reviewable,
            "classified_commits": classified,
            "classification_share": round(classified / reviewable, 6) if reviewable else None,
            "linked_commits": None,
            "linkage_coverage": None,
            "excluded_merge_commits": excluded_merges,
            "excluded_empty_or_out_of_scope_commits": excluded_empty,
            "omitted_commits": omitted_commits,
            "unmatched_overlay_events": sum(
                (event.repository_id, event.object_format, event.commit_oid)
                not in observed_memberships
                for event in overlay_events
            ),
        },
        "quarters": quarter_rows,
        "quarter_to_date": quarter_to_date,
        "totals": {category: totals[category] for category in PURPOSE_CATEGORIES},
        "limitations": [
            "Commit counts measure recorded repository activity, not effort, hours, value, productivity or business impact.",
            "Unknown is included in every denominator; no purpose is inferred from commit prefixes, paths or titles.",
            "Tracker links and historical tracker classifications are not collected by this offline slice.",
            "Repository IDs and commit OIDs are omitted from this aggregate report; keep the review overlay private.",
            "Shared Git objects are counted once; if repository reviews conflict, the enterprise category is Unknown.",
        ],
    }
