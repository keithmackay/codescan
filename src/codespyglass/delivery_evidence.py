"""Versioned, privacy-minimized contracts for tracker history and effort evidence.

These records are the boundary between provider adapters and delivery analysis.
They intentionally retain normalized fields and opaque references, not issue
titles, descriptions, comments, work-log prose, credentials, or raw API payloads.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

EVIDENCE_SCHEMA_VERSION = "1.0"
PROVIDERS = frozenset(
    {
        "jira_cloud",
        "azure_boards",
        "youtrack",
        "github",
        "gitlab",
        "linear",
        "zendesk",
        "csv_import",
    }
)
COMPLETENESS = frozenset({"complete", "partial", "current_snapshot", "unavailable"})
EFFORT_UNITS = frozenset({"story_points", "seconds", "minutes", "hours", "days", "unknown"})
_SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/#-]{0,255}\Z")
_OID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
_DECIMAL = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]{1,6})?\Z")


class DeliveryEvidenceError(ValueError):
    """A fixed safe error for malformed normalized tracker evidence."""


def _keys(value: object, expected: set[str], label: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != expected:
        raise DeliveryEvidenceError(f"{label} has an invalid shape.")
    return value


def parse_evidence_pack(
    payload: str | bytes, *, max_bytes: int = 64 * 1024 * 1024
) -> TrackerEvidencePack:
    """Parse bounded JSON and reject duplicate keys before contract validation."""
    if not isinstance(payload, (str, bytes)):
        raise DeliveryEvidenceError("Tracker evidence pack is invalid.")
    try:
        raw = payload.encode("utf-8") if isinstance(payload, str) else payload
    except UnicodeError:
        raise DeliveryEvidenceError("Tracker evidence pack is not valid UTF-8.") from None
    if len(raw) > max_bytes:
        raise DeliveryEvidenceError("Tracker evidence pack exceeds its size limit.")

    def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise DeliveryEvidenceError("Tracker evidence pack has duplicate JSON keys.")
            result[key] = value
        return result

    try:
        document = json.loads(
            raw,
            object_pairs_hook=unique_object,
            parse_constant=lambda _: (_ for _ in ()).throw(
                DeliveryEvidenceError("Tracker evidence pack contains an invalid number.")
            ),
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise DeliveryEvidenceError("Tracker evidence pack is invalid JSON.") from None
    return TrackerEvidencePack.from_dict(document)


def _identifier(value: object, label: str) -> str:
    if not isinstance(value, str) or not _SAFE_ID.fullmatch(value):
        raise DeliveryEvidenceError(f"{label} is invalid.")
    return value


def _timestamp(value: object, label: str) -> str:
    if not isinstance(value, str) or len(value) > 40:
        raise DeliveryEvidenceError(f"{label} must be a UTC timestamp.")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise DeliveryEvidenceError(f"{label} must be a UTC timestamp.") from None
    if parsed.tzinfo is None or parsed.utcoffset() != UTC.utcoffset(parsed):
        raise DeliveryEvidenceError(f"{label} must be a UTC timestamp.")
    return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class WorkItemRef:
    """A scoped opaque work-item identity; it carries no user-facing prose."""

    provider: str
    item_id: str
    project_id: str
    item_type: str
    created_at: str | None = None
    updated_at: str | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.provider, str)
            or self.provider not in PROVIDERS
            or self.provider == "csv_import"
        ):
            raise DeliveryEvidenceError("Work-item provider is unsupported.")
        _identifier(self.item_id, "Work-item ID")
        _identifier(self.project_id, "Work-item project ID")
        _identifier(self.item_type, "Work-item type")
        if self.created_at is not None:
            object.__setattr__(self, "created_at", _timestamp(self.created_at, "Creation time"))
        if self.updated_at is not None:
            object.__setattr__(self, "updated_at", _timestamp(self.updated_at, "Update time"))

    @classmethod
    def from_dict(cls, value: object) -> WorkItemRef:
        return cls(
            **_keys(
                value,
                {"provider", "item_id", "project_id", "item_type", "created_at", "updated_at"},
                "Work-item reference",
            )
        )

    def to_dict(self) -> dict[str, str | None]:
        return {
            "provider": self.provider,
            "item_id": self.item_id,
            "project_id": self.project_id,
            "item_type": self.item_type,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class FieldDefinition:
    """Reviewed meaning and native unit for one provider-specific field ID."""

    provider: str
    field_id: str
    semantic: Literal["estimate", "actual", "status", "link"]
    unit: str
    history_supported: bool
    mapping_version: str

    def __post_init__(self) -> None:
        if (
            not isinstance(self.provider, str)
            or self.provider not in PROVIDERS
            or self.provider == "csv_import"
        ):
            raise DeliveryEvidenceError("Field provider is unsupported.")
        _identifier(self.field_id, "Field ID")
        if not isinstance(self.semantic, str) or self.semantic not in {
            "estimate",
            "actual",
            "status",
            "link",
        }:
            raise DeliveryEvidenceError("Field meaning is unsupported.")
        if not isinstance(self.unit, str) or self.unit not in EFFORT_UNITS | {"state", "none"}:
            raise DeliveryEvidenceError("Field unit is unsupported.")
        if type(self.history_supported) is not bool:
            raise DeliveryEvidenceError("Field history capability must be explicit.")
        _identifier(self.mapping_version, "Mapping version")
        if self.semantic == "estimate" and self.unit not in EFFORT_UNITS:
            raise DeliveryEvidenceError("Estimate fields require an explicit native unit.")
        if self.semantic == "actual" and self.unit not in EFFORT_UNITS - {"story_points"}:
            raise DeliveryEvidenceError("Actual effort cannot use story-point units.")
        if self.semantic == "status" and self.unit != "state":
            raise DeliveryEvidenceError("Status fields must use the state unit.")
        if self.semantic == "link" and self.unit != "none":
            raise DeliveryEvidenceError("Link fields must use the none unit.")

    @classmethod
    def from_dict(cls, value: object) -> FieldDefinition:
        return cls(
            **_keys(
                value,
                {
                    "provider",
                    "field_id",
                    "semantic",
                    "unit",
                    "history_supported",
                    "mapping_version",
                },
                "Field definition",
            )
        )

    def to_dict(self) -> dict[str, str | bool]:
        return {
            "provider": self.provider,
            "field_id": self.field_id,
            "semantic": self.semantic,
            "unit": self.unit,
            "history_supported": self.history_supported,
            "mapping_version": self.mapping_version,
        }


@dataclass(frozen=True)
class WorkItemEvent:
    """A normalized field event with both effective and recorded timestamps."""

    event_id: str
    item_id: str
    field_id: str
    event_kind: Literal["created", "changed", "completed", "reopened", "deleted"]
    effective_at: str
    recorded_at: str
    before: str | None = None
    after: str | None = None

    def __post_init__(self) -> None:
        for value, label in (
            (self.event_id, "Event ID"),
            (self.item_id, "Work-item ID"),
            (self.field_id, "Field ID"),
        ):
            _identifier(value, label)
        if not isinstance(self.event_kind, str) or self.event_kind not in {
            "created",
            "changed",
            "completed",
            "reopened",
            "deleted",
        }:
            raise DeliveryEvidenceError("Work-item event type is unsupported.")
        object.__setattr__(self, "effective_at", _timestamp(self.effective_at, "Effective time"))
        object.__setattr__(self, "recorded_at", _timestamp(self.recorded_at, "Recorded time"))
        for field_value in (self.before, self.after):
            if field_value is not None:
                if (
                    not isinstance(field_value, str)
                    or len(field_value) > 80
                    or not field_value.isprintable()
                ):
                    raise DeliveryEvidenceError("Normalized field value is invalid.")
                if field_value and not (
                    _DECIMAL.fullmatch(field_value) or _SAFE_ID.fullmatch(field_value)
                ):
                    raise DeliveryEvidenceError("Field values must be normalized numbers or IDs.")

    @classmethod
    def from_dict(cls, value: object) -> WorkItemEvent:
        return cls(
            **_keys(
                value,
                {
                    "event_id",
                    "item_id",
                    "field_id",
                    "event_kind",
                    "effective_at",
                    "recorded_at",
                    "before",
                    "after",
                },
                "Work-item event",
            )
        )

    def to_dict(self) -> dict[str, str | None]:
        return {
            "event_id": self.event_id,
            "item_id": self.item_id,
            "field_id": self.field_id,
            "event_kind": self.event_kind,
            "effective_at": self.effective_at,
            "recorded_at": self.recorded_at,
            "before": self.before,
            "after": self.after,
        }


@dataclass(frozen=True)
class EffortObservation:
    """An actual-effort observation, never mixed with estimates or points."""

    observation_id: str
    item_id: str
    source_field_id: str
    duration_seconds: int
    worked_at: str
    recorded_at: str
    basis: Literal["work_log", "completed_work", "import"]

    def __post_init__(self) -> None:
        for value, label in (
            (self.observation_id, "Effort observation ID"),
            (self.item_id, "Work-item ID"),
            (self.source_field_id, "Source field ID"),
        ):
            _identifier(value, label)
        if type(self.duration_seconds) is not int or not 0 <= self.duration_seconds <= 31_536_000:
            raise DeliveryEvidenceError("Effort duration is outside the supported range.")
        object.__setattr__(self, "worked_at", _timestamp(self.worked_at, "Work time"))
        object.__setattr__(self, "recorded_at", _timestamp(self.recorded_at, "Recorded time"))
        if not isinstance(self.basis, str) or self.basis not in {
            "work_log",
            "completed_work",
            "import",
        }:
            raise DeliveryEvidenceError("Effort basis is unsupported.")

    @classmethod
    def from_dict(cls, value: object) -> EffortObservation:
        return cls(
            **_keys(
                value,
                {
                    "observation_id",
                    "item_id",
                    "source_field_id",
                    "duration_seconds",
                    "worked_at",
                    "recorded_at",
                    "basis",
                },
                "Effort observation",
            )
        )

    def to_dict(self) -> dict[str, str | int]:
        return {
            "observation_id": self.observation_id,
            "item_id": self.item_id,
            "source_field_id": self.source_field_id,
            "duration_seconds": self.duration_seconds,
            "worked_at": self.worked_at,
            "recorded_at": self.recorded_at,
            "basis": self.basis,
        }


@dataclass(frozen=True)
class WorkLink:
    """A qualified link between one exact commit and one scoped tracker item."""

    repository_id: str
    object_format: Literal["sha1", "sha256"]
    commit_oid: str
    item_id: str
    method: Literal["provider_relation", "commit_reference", "reviewed_manual"]
    confidence: Literal["verified", "reviewed"]
    linked_at: str

    def __post_init__(self) -> None:
        if not isinstance(self.repository_id, str) or not re.fullmatch(
            r"[a-f0-9]{64}", self.repository_id
        ):
            raise DeliveryEvidenceError("Repository identity is invalid.")
        oid_length = (
            40 if self.object_format == "sha1" else 64 if self.object_format == "sha256" else 0
        )
        if (
            not oid_length
            or not isinstance(self.commit_oid, str)
            or not _OID.fullmatch(self.commit_oid)
            or len(self.commit_oid) != oid_length
        ):
            raise DeliveryEvidenceError("Commit identity is invalid.")
        _identifier(self.item_id, "Work-item ID")
        if not isinstance(self.method, str) or self.method not in {
            "provider_relation",
            "commit_reference",
            "reviewed_manual",
        }:
            raise DeliveryEvidenceError("Link method is unsupported.")
        if not isinstance(self.confidence, str) or self.confidence not in {"verified", "reviewed"}:
            raise DeliveryEvidenceError("Link confidence is unsupported.")
        object.__setattr__(self, "linked_at", _timestamp(self.linked_at, "Link time"))

    @classmethod
    def from_dict(cls, value: object) -> WorkLink:
        return cls(
            **_keys(
                value,
                {
                    "repository_id",
                    "object_format",
                    "commit_oid",
                    "item_id",
                    "method",
                    "confidence",
                    "linked_at",
                },
                "Work link",
            )
        )

    def to_dict(self) -> dict[str, str]:
        return {
            "repository_id": self.repository_id,
            "object_format": self.object_format,
            "commit_oid": self.commit_oid,
            "item_id": self.item_id,
            "method": self.method,
            "confidence": self.confidence,
            "linked_at": self.linked_at,
        }


@dataclass(frozen=True)
class TrackerEvidencePack:
    """Bounded tracker collection with truthful snapshot/history completeness."""

    provider: str
    collection_id: str
    captured_at: str
    completeness: str
    window_start: str | None
    window_end: str | None
    items: tuple[WorkItemRef, ...] = ()
    fields: tuple[FieldDefinition, ...] = ()
    events: tuple[WorkItemEvent, ...] = ()
    effort: tuple[EffortObservation, ...] = ()
    links: tuple[WorkLink, ...] = ()
    schema_version: str = EVIDENCE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if (
            not isinstance(self.schema_version, str)
            or self.schema_version != EVIDENCE_SCHEMA_VERSION
            or not isinstance(self.provider, str)
            or self.provider not in PROVIDERS
        ):
            raise DeliveryEvidenceError("Tracker evidence pack version or provider is unsupported.")
        _identifier(self.collection_id, "Collection ID")
        object.__setattr__(self, "captured_at", _timestamp(self.captured_at, "Capture time"))
        if not isinstance(self.completeness, str) or self.completeness not in COMPLETENESS:
            raise DeliveryEvidenceError("Collection completeness is invalid.")
        for attr, value in (("window_start", self.window_start), ("window_end", self.window_end)):
            if value is not None:
                object.__setattr__(self, attr, _timestamp(value, "Collection window"))
        if (self.window_start is None) != (self.window_end is None):
            raise DeliveryEvidenceError("Collection windows require both endpoints.")
        if self.completeness in {"complete", "partial"} and self.window_start is None:
            raise DeliveryEvidenceError(
                "Historical collection completeness requires a bounded window."
            )
        if (
            self.window_start is not None
            and self.window_end is not None
            and self.window_start >= self.window_end
        ):
            raise DeliveryEvidenceError("Collection window must have a positive duration.")
        if (
            not isinstance(self.items, tuple)
            or not all(isinstance(item, WorkItemRef) for item in self.items)
            or not isinstance(self.fields, tuple)
            or not all(isinstance(field, FieldDefinition) for field in self.fields)
            or not isinstance(self.events, tuple)
            or not all(isinstance(event, WorkItemEvent) for event in self.events)
            or not isinstance(self.effort, tuple)
            or not all(isinstance(row, EffortObservation) for row in self.effort)
            or not isinstance(self.links, tuple)
            or not all(isinstance(link, WorkLink) for link in self.links)
        ):
            raise DeliveryEvidenceError("Tracker evidence records have an invalid shape.")
        if self.completeness == "current_snapshot" and self.events:
            raise DeliveryEvidenceError("Snapshot-only evidence cannot claim historical events.")
        if self.provider == "csv_import" and any(
            item.provider == "csv_import" for item in self.items
        ):
            raise DeliveryEvidenceError("Imported work items must preserve their source provider.")
        if self.provider != "csv_import" and any(
            item.provider != self.provider for item in self.items
        ):
            raise DeliveryEvidenceError("Work-item provider does not match its collection.")
        item_ids = {item.item_id for item in self.items}
        item_providers = {item.provider for item in self.items}
        if len(item_providers) > 1:
            raise DeliveryEvidenceError("One tracker evidence pack cannot mix provider products.")
        field_providers = {field.provider for field in self.fields}
        if len(field_providers) > 1 or (
            self.provider != "csv_import" and field_providers - {self.provider}
        ):
            raise DeliveryEvidenceError("Tracker field provider does not match its collection.")
        field_ids = {(field.provider, field.field_id) for field in self.fields}
        if len(item_ids) != len(self.items) or len(field_ids) != len(self.fields):
            raise DeliveryEvidenceError("Tracker evidence repeats an item or field ID.")
        item_provider_by_id = {item.item_id: item.provider for item in self.items}
        fields_by_provider_id = {(field.provider, field.field_id): field for field in self.fields}
        if any(
            event.item_id not in item_ids
            or (item_provider_by_id[event.item_id], event.field_id) not in field_ids
            or not fields_by_provider_id[
                (item_provider_by_id[event.item_id], event.field_id)
            ].history_supported
            for event in self.events
        ):
            raise DeliveryEvidenceError(
                "Tracker event references missing evidence or unsupported field history."
            )
        if len({event.event_id for event in self.events}) != len(self.events):
            raise DeliveryEvidenceError("Tracker evidence repeats an event ID.")
        if any(
            row.item_id not in item_ids
            or (item_provider_by_id[row.item_id], row.source_field_id) not in field_ids
            or fields_by_provider_id[
                (item_provider_by_id[row.item_id], row.source_field_id)
            ].semantic
            != "actual"
            or fields_by_provider_id[(item_provider_by_id[row.item_id], row.source_field_id)].unit
            == "unknown"
            for row in self.effort
        ):
            raise DeliveryEvidenceError(
                "Effort evidence needs a known-unit actual field and matching item."
            )
        if len({row.observation_id for row in self.effort}) != len(self.effort):
            raise DeliveryEvidenceError("Tracker evidence repeats an effort observation ID.")
        if any(link.item_id not in item_ids for link in self.links):
            raise DeliveryEvidenceError("Work link references a missing tracker item.")
        if len(
            {
                (link.repository_id, link.object_format, link.commit_oid, link.item_id)
                for link in self.links
            }
        ) != len(self.links):
            raise DeliveryEvidenceError("Tracker evidence repeats a work link.")
        if self.completeness == "unavailable" and any(
            (self.items, self.events, self.effort, self.links)
        ):
            raise DeliveryEvidenceError("Unavailable collections cannot contain observed evidence.")

    @classmethod
    def from_dict(cls, value: object) -> TrackerEvidencePack:
        row = _keys(
            value,
            {
                "schema_version",
                "provider",
                "collection_id",
                "captured_at",
                "completeness",
                "window_start",
                "window_end",
                "items",
                "fields",
                "events",
                "effort",
                "links",
            },
            "Tracker evidence pack",
        )
        for name in ("items", "fields", "events", "effort", "links"):
            if not isinstance(row[name], list) or len(row[name]) > 250_000:
                raise DeliveryEvidenceError(
                    "Tracker evidence pack contains invalid or excessive records."
                )
        return cls(
            schema_version=row["schema_version"],
            provider=row["provider"],
            collection_id=row["collection_id"],
            captured_at=row["captured_at"],
            completeness=row["completeness"],
            window_start=row["window_start"],
            window_end=row["window_end"],
            items=tuple(WorkItemRef.from_dict(item) for item in row["items"]),
            fields=tuple(FieldDefinition.from_dict(item) for item in row["fields"]),
            events=tuple(WorkItemEvent.from_dict(item) for item in row["events"]),
            effort=tuple(EffortObservation.from_dict(item) for item in row["effort"]),
            links=tuple(WorkLink.from_dict(item) for item in row["links"]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "provider": self.provider,
            "collection_id": self.collection_id,
            "captured_at": self.captured_at,
            "completeness": self.completeness,
            "window_start": self.window_start,
            "window_end": self.window_end,
            "items": [row.to_dict() for row in self.items],
            "fields": [row.to_dict() for row in self.fields],
            "events": [row.to_dict() for row in self.events],
            "effort": [row.to_dict() for row in self.effort],
            "links": [row.to_dict() for row in self.links],
        }
