"""Durable private journal for guided assessment stage transitions.

Each transition appends an immutable stage snapshot. A restarted run explicitly
closes old ``running`` snapshots as interrupted failures before it can resume.
Only enumerated error codes are stored; child-process messages never enter the
journal.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from codespyglass.assessment_models import (
    AssessmentPlan,
    StageResult,
    now_utc,
    object_fields,
    parse_document,
    validate_time,
)
from codespyglass.contact_config import (
    ContactConfigError,
    _close_windows_handles,
    _existing_file,
    _posix_parent,
    _private_metadata,
    _windows_directory_handles,
    _windows_paths,
)
from codespyglass.project_preferences import ProjectPreferencesError, _config_base
from codespyglass.release_loader import BootstrapError, installation_lock
from codespyglass.windows_files import read_windows_regular_file

MAX_SESSION_BYTES = 4 * 1024 * 1024
MAX_SESSION_EVENTS = 5000
SESSION_SCHEMA_VERSION = "1.0"
_TERMINAL = frozenset({"succeeded", "partial", "blocked", "failed", "skipped", "cancelled"})


class AssessmentSessionError(ValueError):
    """Static session-store failure that never includes private session data."""

    def __init__(self, code: str) -> None:
        self.code = code
        message = {
            "invalid_id": "Assessment run identifier is invalid.",
            "unsafe_path": "Assessment session storage must be private, unlinked and outside the project.",
            "unsafe_permissions": "Assessment session storage must be private to this user.",
            "not_found": "Assessment session was not found.",
            "unreadable": "Assessment session could not be read safely.",
            "too_large": "Assessment session exceeds its size limit.",
            "malformed": "Assessment session contains invalid or unsupported data.",
            "invalid_transition": "Assessment stage transition is not allowed.",
            "write_failed": "Assessment session could not be updated safely.",
        }.get(code, "Assessment session could not be read safely.")
        super().__init__(message)


@dataclass(frozen=True)
class StageEvent:
    """One append-only state snapshot for a single bounded stage attempt."""

    stage_id: str
    attempt: int
    state: str
    recorded_at: str
    started_at: str
    error_code: str | None = None
    artifact: str | None = None
    artifact_sha256: str | None = None
    input_sha256: str | None = None

    def __post_init__(self) -> None:
        # StageResult centralizes the stage/status/path/digest contract.
        stage = StageResult(
            self.stage_id,
            self.state,
            self.started_at,
            self.recorded_at,
            self.attempt,
            self.error_code,
            self.artifact,
            self.artifact_sha256,
            self.input_sha256,
        )
        object.__setattr__(self, "started_at", stage.started_at)
        object.__setattr__(self, "recorded_at", stage.finished_at)

    def to_dict(self) -> dict[str, object]:
        return {
            "stage_id": self.stage_id,
            "attempt": self.attempt,
            "state": self.state,
            "recorded_at": self.recorded_at,
            "started_at": self.started_at,
            "error_code": self.error_code,
            "artifact": self.artifact,
            "artifact_sha256": self.artifact_sha256,
            "input_sha256": self.input_sha256,
        }

    @classmethod
    def from_dict(cls, value: object) -> StageEvent:
        row = object_fields(
            value,
            {
                "stage_id",
                "attempt",
                "state",
                "recorded_at",
                "started_at",
                "error_code",
                "artifact",
                "artifact_sha256",
                "input_sha256",
            },
        )
        return cls(**row)


@dataclass(frozen=True)
class AssessmentSession:
    run_id: str
    created_at: str
    updated_at: str
    plan: AssessmentPlan
    events: tuple[StageEvent, ...] = ()

    def __post_init__(self) -> None:
        if self.run_id != self.plan.run_id:
            raise ValueError("Assessment session and frozen plan identifiers differ.")
        if len(self.events) > MAX_SESSION_EVENTS or any(
            not isinstance(event, StageEvent) for event in self.events
        ):
            raise ValueError("Assessment session has too many or invalid stage events.")
        object.__setattr__(self, "created_at", validate_time(self.created_at))
        object.__setattr__(self, "updated_at", validate_time(self.updated_at))
        if self.updated_at < self.created_at:
            raise ValueError("Assessment session update precedes creation.")
        prior_time = self.created_at
        latest: dict[str, StageEvent] = {}
        for event in self.events:
            if event.recorded_at < prior_time:
                raise ValueError("Assessment session events are out of order.")
            prior_time = event.recorded_at
            previous = latest.get(event.stage_id)
            _validate_transition(previous, event)
            latest[event.stage_id] = event
        if self.events and self.events[-1].recorded_at > self.updated_at:
            raise ValueError("Assessment session update precedes a stage event.")

    @property
    def latest_states(self) -> dict[str, str]:
        latest: dict[str, str] = {}
        for event in self.events:
            latest[event.stage_id] = event.state
        return latest

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": SESSION_SCHEMA_VERSION,
            "run_id": self.run_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "plan": self.plan.to_dict(),
            "events": [event.to_dict() for event in self.events],
        }

    @classmethod
    def from_dict(cls, value: object) -> AssessmentSession:
        row = object_fields(
            value,
            {"schema_version", "run_id", "created_at", "updated_at", "plan", "events"},
        )
        if row["schema_version"] != SESSION_SCHEMA_VERSION or not isinstance(row["events"], list):
            raise ValueError("Assessment session schema is unsupported.")
        if len(row["events"]) > MAX_SESSION_EVENTS:
            raise ValueError("Assessment session contains too many stage events.")
        return cls(
            row["run_id"],
            row["created_at"],
            row["updated_at"],
            AssessmentPlan.from_dict(row["plan"]),
            tuple(StageEvent.from_dict(event) for event in row["events"]),
        )


def _validate_transition(previous: StageEvent | None, current: StageEvent) -> None:
    if previous is None:
        if current.attempt != 1 or current.state != "pending":
            raise ValueError("A new stage starts at pending attempt one.")
        return
    if current.recorded_at < previous.recorded_at:
        raise ValueError("Assessment stage events are out of order.")
    if previous.state in _TERMINAL:
        if current.state != "pending" or current.attempt != previous.attempt + 1:
            raise ValueError("A completed stage requires a new pending attempt before retry.")
        return
    if current.attempt != previous.attempt or current.started_at != previous.started_at:
        raise ValueError("An active stage attempt cannot be replaced or renumbered.")
    allowed = {
        "pending": {"running", "blocked", "failed", "skipped", "cancelled"},
        "running": _TERMINAL | {"pending"},
    }
    if current.state not in allowed.get(previous.state, set()):
        raise ValueError("Assessment stage transition is not allowed.")


def _run_id(value: object) -> str:
    import uuid

    if not isinstance(value, str):
        raise AssessmentSessionError("invalid_id")
    try:
        if str(uuid.UUID(value)) != value:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise AssessmentSessionError("invalid_id") from None
    return value


def _path(run_id: str, *, target: Path | None = None) -> Path:
    try:
        base = _config_base()
    except ProjectPreferencesError:
        raise AssessmentSessionError("unsafe_path") from None
    directory = base / "assessment-sessions"
    path = directory / f"{run_id}.json"
    try:
        resolved = directory.resolve(strict=False)
        if directory.is_symlink() or (
            target is not None and resolved.is_relative_to(target.resolve())
        ):
            raise AssessmentSessionError("unsafe_path")
    except (OSError, RuntimeError, ValueError):
        raise AssessmentSessionError("unsafe_path") from None
    return path


def _require_journal(path: Path) -> None:
    """Avoid creating settings/lock files for a run that is not present."""
    try:
        path.lstat()
    except FileNotFoundError:
        raise AssessmentSessionError("not_found") from None
    except OSError:
        raise AssessmentSessionError("unreadable") from None


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    try:
        with installation_lock(path.parent):
            yield
    except BootstrapError as exc:
        raise AssessmentSessionError("unsafe_path") from exc


def _read_bytes(path: Path) -> bytes:
    try:
        if sys.platform == "win32":
            _windows_paths(path, create=False)
            if not _existing_file(path):
                raise AssessmentSessionError("not_found")
            content = read_windows_regular_file(path.parent, path.name, MAX_SESSION_BYTES)
        else:
            parent = _posix_parent(path, create=False)
            try:
                descriptor = os.open(
                    path.name,
                    os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                    dir_fd=parent,
                )
                with os.fdopen(descriptor, "rb") as stream:
                    _private_metadata(os.fstat(stream.fileno()))
                    if os.fstat(stream.fileno()).st_size > MAX_SESSION_BYTES:
                        raise AssessmentSessionError("too_large")
                    content = stream.read(MAX_SESSION_BYTES + 1)
            finally:
                os.close(parent)
    except FileNotFoundError:
        raise AssessmentSessionError("not_found") from None
    except AssessmentSessionError:
        raise
    except ContactConfigError as exc:
        code = "unsafe_permissions" if exc.code == "unsafe_permissions" else "unsafe_path"
        raise AssessmentSessionError(code) from None
    except OSError:
        raise AssessmentSessionError("unreadable") from None
    if len(content) > MAX_SESSION_BYTES:
        raise AssessmentSessionError("too_large")
    return content


def _read_session(path: Path) -> AssessmentSession:
    try:
        session = AssessmentSession.from_dict(
            parse_document(_read_bytes(path), limit=MAX_SESSION_BYTES)
        )
    except AssessmentSessionError:
        raise
    except (TypeError, ValueError):
        raise AssessmentSessionError("malformed") from None
    if session.run_id != path.stem:
        raise AssessmentSessionError("malformed")
    _path(session.run_id, target=session.plan.root)
    return session


def _write_bytes(path: Path, content: bytes) -> None:
    if len(content) > MAX_SESSION_BYTES:
        raise AssessmentSessionError("too_large")
    temporary: str | None = None
    parent: int | None = None
    windows_handles: list[int] = []
    try:
        if sys.platform == "win32":
            _windows_paths(path, create=True)
            windows_handles = _windows_directory_handles(path)
            _existing_file(path)
            descriptor, temporary = tempfile.mkstemp(prefix=".session-", dir=path.parent)
        else:
            parent = _posix_parent(path, create=True)
            _existing_file(path, parent)
            temporary = ".session-" + secrets.token_hex(16)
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
            _windows_paths(path, create=False)
            _existing_file(path)
            os.replace(temporary, path)
        else:
            os.replace(temporary, path.name, src_dir_fd=parent, dst_dir_fd=parent)
            os.fsync(parent)
        temporary = None
    except AssessmentSessionError:
        raise
    except ContactConfigError as exc:
        code = "unsafe_permissions" if exc.code == "unsafe_permissions" else "unsafe_path"
        raise AssessmentSessionError(code) from None
    except OSError:
        raise AssessmentSessionError("write_failed") from None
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


def _persist(path: Path, session: AssessmentSession) -> None:
    try:
        payload = (
            json.dumps(session.to_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False)
            + "\n"
        ).encode("utf-8")
    except (TypeError, ValueError):
        raise AssessmentSessionError("malformed") from None
    _write_bytes(path, payload)


def create_session(plan: AssessmentPlan, *, at: str | None = None) -> AssessmentSession:
    """Freeze a plan in a new private journal; never overwrite a run ID."""
    if not isinstance(plan, AssessmentPlan):
        raise AssessmentSessionError("malformed")
    path = _path(plan.run_id, target=plan.root)
    created = validate_time(at or now_utc())
    session = AssessmentSession(plan.run_id, created, created, plan)
    with _locked(path):
        try:
            _read_bytes(path)
        except AssessmentSessionError as exc:
            if exc.code != "not_found":
                raise
        else:
            raise AssessmentSessionError("write_failed")
        _persist(path, session)
    return session


def load_session(run_id: str) -> AssessmentSession:
    """Read the current private journal without altering its history."""
    path = _path(_run_id(run_id))
    _require_journal(path)
    with _locked(path):
        return _read_session(path)


def record_stage(
    run_id: str,
    stage_id: str,
    state: str,
    *,
    at: str | None = None,
    error_code: str | None = None,
    artifact: str | None = None,
    artifact_sha256: str | None = None,
    input_sha256: str | None = None,
) -> AssessmentSession:
    """Append a validated stage state; callers cannot attach free-text errors."""
    run_id = _run_id(run_id)
    path = _path(run_id)
    _require_journal(path)
    timestamp = validate_time(at or now_utc())
    with _locked(path):
        session = _read_session(path)
        if session.plan.run_id != run_id:
            raise AssessmentSessionError("malformed")
        previous = next(
            (event for event in reversed(session.events) if event.stage_id == stage_id), None
        )
        if previous is None:
            if state != "pending":
                raise AssessmentSessionError("invalid_transition")
            attempt = 1
            started_at = timestamp
        elif previous.state in _TERMINAL:
            if state != "pending" or previous.attempt >= 100:
                raise AssessmentSessionError("invalid_transition")
            attempt = previous.attempt + 1
            started_at = timestamp
        else:
            attempt = previous.attempt
            started_at = previous.started_at
        try:
            event = StageEvent(
                stage_id,
                attempt,
                state,
                timestamp,
                started_at,
                error_code,
                artifact,
                artifact_sha256,
                input_sha256,
            )
            next_session = AssessmentSession(
                session.run_id,
                session.created_at,
                timestamp,
                session.plan,
                (*session.events, event),
            )
        except (TypeError, ValueError):
            raise AssessmentSessionError("invalid_transition") from None
        _persist(path, next_session)
        return next_session


def resume_session(run_id: str, *, at: str | None = None) -> AssessmentSession:
    """Return interrupted attempts to pending without claiming they succeeded."""
    run_id = _run_id(run_id)
    path = _path(run_id)
    _require_journal(path)
    timestamp = validate_time(at or now_utc())
    with _locked(path):
        session = _read_session(path)
        latest: dict[str, StageEvent] = {}
        for event in session.events:
            latest[event.stage_id] = event
        events = list(session.events)
        for stage_id, event in latest.items():
            if event.state == "running":
                recovery = StageEvent(
                    stage_id=stage_id,
                    attempt=event.attempt,
                    state="pending",
                    recorded_at=timestamp,
                    started_at=event.started_at,
                    error_code="interrupted",
                    input_sha256=event.input_sha256,
                )
                events.append(recovery)
        if len(events) > MAX_SESSION_EVENTS:
            raise AssessmentSessionError("too_large")
        if events == list(session.events):
            return session
        recovered = AssessmentSession(
            session.run_id,
            session.created_at,
            timestamp,
            session.plan,
            tuple(events),
        )
        _persist(path, recovered)
        return recovered
