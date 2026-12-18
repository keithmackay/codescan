"""Run-scoped session journaling is append-only, strict, and restart-safe."""

import json
import os
import stat
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from codespyglass.assessment_models import AssessmentPlan, ProjectAssessmentProfile
from codespyglass.assessment_sessions import (
    AssessmentSessionError,
    create_session,
    load_session,
    record_stage,
    resume_session,
)

RUN_ID = "00000000-0000-4000-8000-000000000123"
INPUT = "b" * 64
ARTIFACT = "a" * 64


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "source project"
    root.mkdir()
    (root / "source.py").write_text("print('hello')\n")
    return root


@pytest.fixture
def plan(project, tmp_path):
    return AssessmentPlan(
        root=project,
        output=tmp_path / "reports" / RUN_ID,
        profile=ProjectAssessmentProfile(("composition", "quality")),
        run_id=RUN_ID,
        created_at="2026-12-10T12:00:00+00:00",
    )


def test_create_and_append_only_stage_lifecycle(plan, project):
    session = create_session(plan, at="2026-12-10T12:00:00Z")
    session = record_stage(RUN_ID, "repository", "pending", at="2026-12-10T12:00:01Z")
    session = record_stage(
        RUN_ID,
        "repository",
        "running",
        at="2026-12-10T12:00:02Z",
        input_sha256=INPUT,
    )
    session = record_stage(
        RUN_ID,
        "repository",
        "succeeded",
        at="2026-12-10T12:00:03Z",
        artifact="code/results.json",
        artifact_sha256=ARTIFACT,
        input_sha256=INPUT,
    )
    assert session.latest_states == {"repository": "succeeded"}
    assert [event.state for event in session.events] == ["pending", "running", "succeeded"]
    assert len(session.events) == 3
    loaded = load_session(RUN_ID)
    assert loaded == session
    path = next(
        (Path(os.environ["CODESPYGLASS_CONFIG_DIR"]) / "assessment-sessions").glob("*.json")
    )
    raw = path.read_text()
    # Input paths are permitted only in this private local journal. Compare in
    # JSON-escaped form so Windows backslashes match.
    assert json.dumps(str(project))[1:-1] in raw
    assert not raw.startswith("\ufeff")
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


def test_restart_returns_running_attempt_to_pending_without_rewriting_history(plan):
    create_session(plan, at="2026-12-10T12:00:00Z")
    record_stage(RUN_ID, "website-main", "pending", at="2026-12-10T12:00:01Z")
    before = record_stage(
        RUN_ID,
        "website-main",
        "running",
        at="2026-12-10T12:00:02Z",
        input_sha256=INPUT,
    )
    resumed = resume_session(RUN_ID, at="2026-12-10T12:02:00Z")
    assert len(resumed.events) == len(before.events) + 1
    assert resumed.events[: len(before.events)] == before.events
    assert resumed.latest_states == {"website-main": "pending"}
    assert resumed.events[-1].error_code == "interrupted"
    assert resumed.events[-1].artifact is None
    resumed = record_stage(
        RUN_ID,
        "website-main",
        "running",
        at="2026-12-10T12:02:01Z",
        input_sha256=INPUT,
    )
    assert resumed.events[-1].attempt == 1
    assert resumed.latest_states == {"website-main": "running"}
    again = resume_session(RUN_ID, at="2026-12-10T12:03:00Z")
    assert len(again.events) == len(resumed.events) + 1
    assert again.latest_states == {"website-main": "pending"}


def test_failed_attempt_can_retry_only_as_a_new_pending_attempt(plan):
    create_session(plan, at="2026-12-10T12:00:00Z")
    record_stage(RUN_ID, "native", "pending", at="2026-12-10T12:00:01Z")
    record_stage(RUN_ID, "native", "running", at="2026-12-10T12:00:02Z")
    failed = record_stage(
        RUN_ID,
        "native",
        "failed",
        at="2026-12-10T12:00:03Z",
        error_code="timeout",
    )
    retry = record_stage(RUN_ID, "native", "pending", at="2026-12-10T12:01:00Z")
    assert retry.events[: len(failed.events)] == failed.events
    assert retry.events[-1].attempt == 2
    assert retry.events[-1].state == "pending"


@pytest.mark.parametrize(
    "states",
    [
        ("running",),
        ("pending", "succeeded"),
        ("pending", "running", "running"),
        ("pending", "running", "succeeded", "failed"),
        ("pending", "running", "failed", "succeeded"),
    ],
)
def test_invalid_stage_transitions_are_rejected(plan, states):
    create_session(plan, at="2026-12-10T12:00:00Z")
    with pytest.raises(AssessmentSessionError) as error:
        for index, state in enumerate(states, start=1):
            record_stage(
                RUN_ID,
                "repository",
                state,
                at=f"2026-12-10T12:00:{index:02d}Z",
                artifact="result.json" if state == "succeeded" else None,
                artifact_sha256=ARTIFACT if state == "succeeded" else None,
            )
    assert error.value.code == "invalid_transition"


@pytest.mark.parametrize("terminal", ["partial", "blocked", "failed", "skipped", "cancelled"])
def test_all_supported_terminal_outcomes_are_preserved(plan, terminal):
    create_session(plan, at="2026-12-10T12:00:00Z")
    record_stage(RUN_ID, "stage", "pending", at="2026-12-10T12:00:01Z")
    record_stage(RUN_ID, "stage", "running", at="2026-12-10T12:00:02Z")
    finished = record_stage(
        RUN_ID,
        "stage",
        terminal,
        at="2026-12-10T12:00:03Z",
        error_code="stage_failed" if terminal == "failed" else None,
        artifact="output.json" if terminal == "partial" else None,
        artifact_sha256=ARTIFACT if terminal == "partial" else None,
    )
    assert finished.latest_states["stage"] == terminal


def test_no_arbitrary_error_text_is_accepted(plan):
    create_session(plan, at="2026-12-10T12:00:00Z")
    record_stage(RUN_ID, "stage", "pending", at="2026-12-10T12:00:01Z")
    with pytest.raises(TypeError):
        record_stage(RUN_ID, "stage", "failed", at="2026-12-10T12:00:02Z", error="token=private")


def test_session_is_not_overwritten_and_unknown_ids_do_not_create_state(plan):
    create_session(plan, at="2026-12-10T12:00:00Z")
    with pytest.raises(AssessmentSessionError) as error:
        create_session(plan, at="2026-12-10T12:00:01Z")
    assert error.value.code == "write_failed"
    with pytest.raises(AssessmentSessionError) as missing:
        load_session(str(uuid.uuid4()))
    assert missing.value.code == "not_found"


def test_loading_unknown_run_does_not_create_a_session_store(tmp_path, monkeypatch):
    store = tmp_path / "unused-config"
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(store))
    with pytest.raises(AssessmentSessionError) as missing:
        load_session(str(uuid.uuid4()))
    assert missing.value.code == "not_found"
    assert not store.exists()


def test_session_root_must_keep_storage_outside_project(plan, project, monkeypatch):
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(project / "config"))
    with pytest.raises(AssessmentSessionError) as error:
        create_session(plan, at="2026-12-10T12:00:00Z")
    assert error.value.code == "unsafe_path"
    assert sorted(path.name for path in project.iterdir()) == ["source.py"]


def test_corrupt_and_unknown_session_records_fail_closed(plan):
    create_session(plan, at="2026-12-10T12:00:00Z")
    path = next(
        (Path(os.environ["CODESPYGLASS_CONFIG_DIR"]) / "assessment-sessions").glob("*.json")
    )
    payload = json.loads(path.read_text())
    payload["unexpected"] = "private"
    path.write_text(json.dumps(payload))
    if os.name != "nt":
        path.chmod(0o600)
    with pytest.raises(AssessmentSessionError) as error:
        load_session(RUN_ID)
    assert error.value.code == "malformed" and "private" not in str(error.value)


def test_session_symlink_is_never_read(project, plan, tmp_path):
    create_session(plan, at="2026-12-10T12:00:00Z")
    path = Path(os.environ["CODESPYGLASS_CONFIG_DIR"]) / "assessment-sessions" / f"{RUN_ID}.json"
    protected = tmp_path / "protected.json"
    protected.write_text("protected")
    protected.chmod(0o600)
    path.unlink()
    path.symlink_to(protected)
    with pytest.raises(AssessmentSessionError):
        load_session(RUN_ID)
    assert protected.read_text() == "protected"


def test_concurrent_independent_stage_updates_are_not_lost(plan):
    create_session(plan, at="2026-12-10T12:00:00Z")

    def write_stage(stage_id):
        record_stage(RUN_ID, stage_id, "pending", at="2026-12-10T12:00:01Z")

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(write_stage, ("one", "two", "three", "four")))
    loaded = load_session(RUN_ID)
    assert loaded.latest_states == {
        "one": "pending",
        "two": "pending",
        "three": "pending",
        "four": "pending",
    }
