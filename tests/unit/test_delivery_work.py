"""Offline work-mix aggregation and append-only classification overlay tests."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from codespyglass.delivery_git import CommitObservation, DeliveryHistory
from codespyglass.delivery_work import (
    ClassificationEvent,
    DeliveryWorkError,
    append_classification,
    build_work_mix,
    completed_quarters,
    load_classification_overlay,
    parse_overlay,
)


def _commit(
    repository_id: str,
    oid: str,
    timestamp: str,
    *,
    parents: tuple[str, ...] = (),
) -> CommitObservation:
    return CommitObservation(repository_id, "sha1", oid, parents, timestamp, 1)


def _history(
    repository_id: str, commits: tuple[CommitObservation, ...], *, status: str = "completed"
) -> DeliveryHistory:
    return DeliveryHistory(repository_id, "sha1", status, commits, 0, 0, 0, ())


def _event(
    commit: CommitObservation,
    event_id: str,
    category: str,
    supersedes: str | None = None,
) -> ClassificationEvent:
    return ClassificationEvent(
        event_id,
        commit.repository_id,
        commit.object_format,
        commit.oid,
        category,
        "reviewer-01",
        "Reviewed against the approved product work context.",
        "2026-12-14T12:00:00Z",
        supersedes,
    )


def test_completed_quarters_are_twelve_half_open_utc_periods() -> None:
    periods = completed_quarters(datetime(2026, 12, 14, 15, tzinfo=UTC))
    assert len(periods) == 12
    assert periods[0][0] == "2023-Q4"
    assert periods[-1][0] == "2026-Q3"
    assert periods[0][1] == datetime(2023, 10, 1, tzinfo=UTC)
    assert periods[-1][2] == datetime(2026, 10, 1, tzinfo=UTC)


def test_unknown_is_in_denominator_and_current_quarter_is_separate() -> None:
    repository_id = "a" * 64
    old = _commit(repository_id, "1" * 40, "2024-01-02T03:00:00Z")
    unknown = _commit(repository_id, "2" * 40, "2024-02-03T03:00:00Z")
    current = _commit(repository_id, "3" * 40, "2026-11-03T03:00:00Z")
    event = _event(old, "b" * 32, "Innovation")

    result = build_work_mix(
        (_history(repository_id, (old, unknown, current)),),
        (event,),
        as_of=datetime(2026, 12, 14, tzinfo=UTC),
    )

    assert result["status"] == "completed"
    assert len(result["quarters"]) == 12
    q1 = next(row for row in result["quarters"] if row["period"] == "2024-Q1")
    assert q1["eligible_commits"] == 2
    assert q1["counts"] == {"Innovation": 1, "KTLO": 0, "Maintenance": 0, "Unknown": 1}
    assert sum(q1["counts"].values()) == q1["eligible_commits"]
    assert q1["shares"]["Unknown"] == 0.5
    assert result["quarter_to_date"]["eligible_commits"] == 1
    assert result["quarter_to_date"]["counts"]["Unknown"] == 1
    encoded = json.dumps(result)
    assert old.oid not in encoded and repository_id not in encoded


def test_exact_git_objects_count_once_and_conflicting_repository_reviews_become_unknown() -> None:
    first_id, second_id = "a" * 64, "b" * 64
    oid = "c" * 40
    first, second = (
        _commit(first_id, oid, "2025-04-02T00:00:00Z"),
        _commit(second_id, oid, "2025-04-02T00:00:00Z"),
    )
    events = (_event(first, "d" * 32, "Innovation"), _event(second, "e" * 32, "KTLO"))

    result = build_work_mix(
        (_history(first_id, (first,)), _history(second_id, (second,))),
        events,
        as_of=datetime(2026, 12, 14, tzinfo=UTC),
    )

    q2 = next(row for row in result["quarters"] if row["period"] == "2025-Q2")
    assert q2["eligible_commits"] == 1
    assert q2["counts"]["Unknown"] == 1
    assert q2["counts"]["Innovation"] == q2["counts"]["KTLO"] == 0


def test_overlay_requires_append_only_supersession_and_supports_withdrawal() -> None:
    commit = _commit("a" * 64, "1" * 40, "2025-01-01T00:00:00Z")
    initial = _event(commit, "b" * 32, "Maintenance")
    replacement = _event(commit, "c" * 32, "Unknown", initial.event_id)
    source = json.dumps(
        {"schema_version": "1.0", "events": [initial.to_dict(), replacement.to_dict()]}
    )

    assert parse_overlay(source) == (initial, replacement)
    invalid = json.loads(source)
    invalid["events"][1]["supersedes"] = None
    with pytest.raises(DeliveryWorkError, match="supersede"):
        parse_overlay(json.dumps(invalid))
    with pytest.raises(DeliveryWorkError, match="duplicate JSON keys"):
        parse_overlay('{"schema_version":"1.0","schema_version":"1.0","events":[]}')


def test_overlay_storage_is_private_separate_and_append_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    config = tmp_path / "private-config"
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(config))
    commit = _commit("a" * 64, "1" * 40, "2025-01-01T00:00:00Z")

    overlay_path, first = append_classification(
        commit,
        "Innovation",
        "reviewer-01",
        "Approved product capability work.",
        target=root,
        decided_at=datetime(2026, 12, 14, tzinfo=UTC),
    )
    _second_path, second = append_classification(
        commit,
        "Maintenance",
        "reviewer-02",
        "Reviewed as platform modernization work.",
        target=root,
        decided_at=datetime(2026, 12, 15, tzinfo=UTC),
    )

    assert overlay_path.is_relative_to(config)
    assert not overlay_path.is_relative_to(root)
    assert first.event_id != second.event_id
    assert second.supersedes == first.event_id
    assert [
        event.category for event in load_classification_overlay(commit.repository_id, target=root)
    ] == [
        "Innovation",
        "Maintenance",
    ]
    if os.name != "nt":
        assert overlay_path.stat().st_mode & 0o777 == 0o600
        assert overlay_path.parent.stat().st_mode & 0o777 == 0o700
    assert sorted(item.name for item in root.iterdir()) == []


def test_overlay_cannot_be_stored_inside_project(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    commit = _commit("a" * 64, "1" * 40, "2025-01-01T00:00:00Z")
    with pytest.raises(DeliveryWorkError, match="outside the project"):
        append_classification(
            commit,
            "KTLO",
            "reviewer-01",
            "A valid manual review rationale.",
            path=root / "labels.json",
            target=root,
        )
