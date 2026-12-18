"""Support export privacy, exact preview/archive reconciliation and safe IO."""

from __future__ import annotations

import html
import json
import os
import stat
import uuid
import zipfile
from pathlib import Path

import pytest

from codespyglass import __version__
from codespyglass.assessment_models import (
    AssessmentPlan,
    ProjectAssessmentProfile,
    StageResult,
    WebsiteTarget,
)
from codespyglass.run_contact import RunContact
from codespyglass.support_bundle import (
    MAX_SUPPORT_STAGES,
    SupportBundleError,
    build_support_bundle,
    render_support_preview,
    validate_support_bundle,
    write_support_bundle,
)


@pytest.fixture
def support_inputs(tmp_path):
    target = tmp_path / "PRIVATE_PROJECT_SENTINEL"
    target.mkdir()
    plan = AssessmentPlan(
        target,
        tmp_path / "reports",
        ProjectAssessmentProfile(
            ("composition", "website", "extras"),
            selected_tools=("ruff",),
            websites=(WebsiteTarget("private-application", "https://example.com/private-target"),),
        ),
        RunContact("PRIVATE_CONTACT_SENTINEL", "private-contact@example.test", "+1 555 123 4567"),
        excludes=("PRIVATE_EXCLUDE_SENTINEL",),
    )
    stages = [
        StageResult(
            "repository-private-application",
            "succeeded",
            "2026-12-10T12:00:00+00:00",
            "2026-12-10T12:00:01.234567+00:00",
            artifact="private-artifact/results.json",
            artifact_sha256="a" * 64,
            input_sha256="b" * 64,
        ),
        StageResult(
            "website-private-application",
            "failed",
            "2026-12-10T12:00:00+00:00",
            "2026-12-10T12:00:02+00:00",
            error_code="quota_unavailable",
        ),
        StageResult(
            "private-application",
            "cancelled",
            "2026-12-10T12:00:00+00:00",
            "2026-12-10T12:00:00+00:00",
        ),
    ]
    return plan, stages


def _build(inputs):
    return build_support_bundle(*inputs, codespyglass_version=__version__)


def test_build_only_exports_public_metadata_and_fresh_package_id(support_inputs):
    payload = _build(support_inputs)
    content = json.dumps(payload)
    for private in (
        "PRIVATE_",
        "private-contact",
        "+1 555 123 4567",
        "example.com",
        "private-target",
        "private-application",
        "private-artifact",
        "a" * 64,
        "b" * 64,
        str(support_inputs[0].root),
        support_inputs[0].run_id,
    ):
        assert private not in content
    assert [row["kind"] for row in payload["stages"]] == ["repository", "website", "other"]
    assert payload["stages"][0]["duration_ms"] == 1234
    assert payload["component_ids"] == ["axe", "codespyglass", "lighthouse", "ruff"]
    assert uuid.UUID(payload["package_id"]).version == 4
    assert payload["package_id"] != _build(support_inputs)["package_id"]
    assert validate_support_bundle(json.loads(content)) == payload


def test_build_accepts_strict_dict_contracts_and_rejects_unknown_stage_input(support_inputs):
    plan, stages = support_inputs
    payload = build_support_bundle(
        plan.to_dict(), [stage.to_dict() for stage in stages], codespyglass_version=__version__
    )
    assert len(payload["stages"]) == 3
    bad = stages[0].to_dict()
    bad["raw_exception"] = "PRIVATE_EXCEPTION_SENTINEL"
    with pytest.raises(SupportBundleError) as caught:
        build_support_bundle(plan, [bad], codespyglass_version=__version__)
    assert "PRIVATE_" not in str(caught.value)
    with pytest.raises(SupportBundleError):
        build_support_bundle(plan, stages, codespyglass_version="0.1.0+private-token")


def test_support_components_include_only_currently_requested_tool_preferences(support_inputs):
    plan, _ = support_inputs
    document = plan.to_dict()
    document["root"] = None
    document["profile"]["sections"] = ["website"]
    restored = AssessmentPlan.from_dict(document)
    assert restored.profile.selected_tools == ("ruff",)
    payload = build_support_bundle(restored, [], codespyglass_version=__version__)
    assert payload["component_ids"] == ["axe", "codespyglass", "lighthouse"]
    assert "ruff" not in payload["component_ids"]


def test_saved_websites_are_not_requested_support_components_for_code_only_run(support_inputs):
    plan, _ = support_inputs
    document = plan.to_dict()
    document["profile"]["sections"] = ["composition"]
    restored = AssessmentPlan.from_dict(document)
    assert restored.profile.websites
    payload = build_support_bundle(restored, [], codespyglass_version=__version__)
    assert payload["component_ids"] == ["codespyglass"]


@pytest.mark.parametrize("location", ["root", "environment", "stage"])
def test_unknown_fields_always_rejected_in_preview_validation_and_export(
    location, support_inputs, tmp_path
):
    payload = _build(support_inputs)
    target = {
        "root": payload,
        "environment": payload["environment"],
        "stage": payload["stages"][0],
    }[location]
    target["api_token"] = "PRIVATE_TOKEN_SENTINEL"
    for invoke in (
        lambda: validate_support_bundle(payload),
        lambda: render_support_preview(payload),
        lambda: write_support_bundle(payload, tmp_path / "support"),
    ):
        with pytest.raises(SupportBundleError) as caught:
            invoke()
        assert "PRIVATE_" not in str(caught.value)
    assert not (tmp_path / "support").exists()


@pytest.mark.parametrize(
    "field,value",
    [
        ("kind", "private-project"),
        ("state", "private-exception"),
        ("error_code", "raw-provider-secret"),
        ("duration_ms", True),
        ("duration_ms", -1),
        ("attempt", True),
        ("attempt", 101),
    ],
)
def test_support_stage_values_cannot_carry_freeform_input(field, value, support_inputs):
    payload = _build(support_inputs)
    payload["stages"][0][field] = value
    with pytest.raises(SupportBundleError):
        validate_support_bundle(payload)


def test_unknown_machine_name_becomes_other_without_copying_it(support_inputs, monkeypatch):
    monkeypatch.setattr(
        "codespyglass.support_bundle.platform.machine", lambda: "PRIVATE_MACHINE_SENTINEL"
    )
    payload = _build(support_inputs)
    assert payload["environment"]["architecture"] == "other"
    assert "PRIVATE_" not in json.dumps(payload)


@pytest.mark.parametrize(
    "kind", ["repository", "native", "website", "prepare", "publication", "bootstrap"]
)
def test_public_kind_registry_never_copies_identifier_suffixes(kind, support_inputs):
    stage = StageResult(
        kind + "-private-project-name",
        "failed",
        "2026-12-10T12:00:00+00:00",
        "2026-12-10T12:00:00+00:00",
        error_code="stage_failed",
    )
    payload = build_support_bundle(support_inputs[0], [stage], codespyglass_version=__version__)
    assert payload["stages"][0]["kind"] == kind
    assert "private-project-name" not in json.dumps(payload)


def test_support_stage_count_is_bounded_even_for_infinite_iterator(support_inputs):
    plan, stages = support_inputs

    def forever():
        while True:
            yield stages[0]

    with pytest.raises(SupportBundleError):
        build_support_bundle(plan, forever(), codespyglass_version=__version__)
    payload = _build(support_inputs)
    payload["stages"] = [payload["stages"][0]] * (MAX_SUPPORT_STAGES + 1)
    with pytest.raises(SupportBundleError):
        validate_support_bundle(payload)


def test_atomic_fixed_archive_matches_json_and_preview_exactly(support_inputs, tmp_path):
    payload = _build(support_inputs)
    destination = tmp_path / "support-export"
    archive_path = write_support_bundle(payload, destination)
    assert archive_path == destination / "support.zip"
    assert sorted(path.name for path in destination.iterdir()) == [
        "support.html",
        "support.json",
        "support.zip",
    ]
    content = (destination / "support.json").read_bytes()
    preview = (destination / "support.html").read_bytes()
    assert json.loads(content) == payload
    assert html.escape(content.decode()) in preview.decode()
    assert "<script" not in preview.decode() and 'src="http' not in preview.decode()
    with zipfile.ZipFile(archive_path) as archive:
        assert archive.namelist() == ["support.json", "support.html"]
        assert archive.read("support.json") == content
        assert archive.read("support.html") == preview
        for entry in archive.infolist():
            assert not entry.extra and not entry.comment
            assert entry.date_time == (1980, 1, 1, 0, 0, 0)
    if os.name != "nt":
        assert stat.S_IMODE(destination.stat().st_mode) == 0o700
        assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in destination.iterdir())
    with pytest.raises(SupportBundleError, match="already exists"):
        write_support_bundle(payload, destination)
    assert (destination / "support.json").read_bytes() == content


def test_output_cannot_enter_target_even_after_serialization(support_inputs, tmp_path):
    plan, _ = support_inputs
    payload = _build(support_inputs)
    with pytest.raises(SupportBundleError):
        write_support_bundle(payload, plan.root / "support")
    plain = json.loads(json.dumps(payload))
    with pytest.raises(SupportBundleError):
        write_support_bundle(plain, tmp_path / "support")
    with pytest.raises(SupportBundleError):
        write_support_bundle(plain, plan.root / "support", targets=(plan.root,))
    exported = write_support_bundle(plain, tmp_path / "explicit-context", targets=(plan.root,))
    assert exported.is_file()


@pytest.mark.skipif(os.name == "nt", reason="POSIX no-follow/private-mode boundary")
def test_symlink_parent_and_nonprivate_parent_are_rejected(support_inputs, tmp_path):
    payload = _build(support_inputs)
    real = tmp_path / "real"
    real.mkdir(mode=0o700)
    linked = tmp_path / "linked"
    linked.symlink_to(real, target_is_directory=True)
    with pytest.raises(SupportBundleError):
        write_support_bundle(payload, linked / "support")
    assert not (real / "support").exists()
    real.chmod(0o755)
    with pytest.raises(SupportBundleError, match="private"):
        write_support_bundle(payload, real / "support")


def test_failed_publication_is_static_and_cleans_owned_staging(
    support_inputs, tmp_path, monkeypatch
):
    def fail(*args, **kwargs):
        raise OSError("PRIVATE_PATH_OR_EXCEPTION_SENTINEL")

    monkeypatch.setattr("codespyglass.support_bundle.os.rename", fail)
    with pytest.raises(SupportBundleError) as caught:
        write_support_bundle(_build(support_inputs), tmp_path / "failed")
    assert "PRIVATE_" not in str(caught.value)
    assert caught.value.__suppress_context__
    assert not (tmp_path / "failed").exists()
    assert not list(tmp_path.glob(".support-*"))


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory-relative staging boundary")
def test_failed_staging_open_removes_just_created_owned_directory(
    support_inputs, tmp_path, monkeypatch
):
    actual_open = os.open

    def fail_staging(path, *args, **kwargs):
        if isinstance(path, str) and path.startswith(".support-"):
            raise OSError("PRIVATE_OPEN_FAILURE")
        return actual_open(path, *args, **kwargs)

    monkeypatch.setattr("codespyglass.support_bundle.os.open", fail_staging)
    with pytest.raises(SupportBundleError):
        write_support_bundle(_build(support_inputs), tmp_path / "failed-open")
    assert not list(tmp_path.glob(".support-*"))


def test_no_recursive_archiving_or_reading_target_files(support_inputs, tmp_path, monkeypatch):
    payload = _build(support_inputs)
    secret = support_inputs[0].root / ".env"
    secret.write_text("PRIVATE_ENV_SENTINEL")

    def forbidden(*args, **kwargs):
        raise AssertionError("Support creation must not read target files")

    with monkeypatch.context() as scoped:
        scoped.setattr(Path, "read_bytes", forbidden)
        scoped.setattr(Path, "read_text", forbidden)
        archive = write_support_bundle(payload, tmp_path / "no-source-read")
    with zipfile.ZipFile(archive) as saved:
        assert b"PRIVATE_ENV" not in saved.read("support.json")


def test_support_schema_matches_closed_outgoing_contract(support_inputs):
    from importlib.resources import files

    from codespyglass.support_bundle import PUBLIC_COMPONENT_IDS, PUBLIC_STAGE_KINDS

    definitions = json.loads(
        files("codespyglass").joinpath("data/assessment-contracts-v1.schema.json").read_text()
    )["$defs"]
    payload = _build(support_inputs)
    schema = definitions["SupportBundle"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["codespyglass_version"]["const"] == __version__
    assert set(schema["properties"]) == set(schema["required"]) == set(payload)
    assert schema["properties"]["component_ids"]["items"]["enum"] == list(PUBLIC_COMPONENT_IDS)
    assert definitions["SupportStage"]["properties"]["kind"]["enum"] == list(PUBLIC_STAGE_KINDS)
    assert definitions["SupportStage"]["additionalProperties"] is False


@pytest.mark.parametrize(
    "scenario", ["success", "partial", "cancelled", "input-change", "bootstrap-failure"]
)
def test_every_contract_scenario_exports_reconciled_private_support_files(scenario, tmp_path):
    example_path = (
        Path(__file__).resolve().parents[2] / "examples" / "assessments" / f"{scenario}.json"
    )
    example = json.loads(example_path.read_text())
    private_plan = example["plan"]
    if private_plan["root"] is not None:
        private_plan["root"] = str(tmp_path / "project")
    private_plan["output"] = str(tmp_path / "reports" / scenario)
    plan = AssessmentPlan.from_dict(private_plan)
    stages = [StageResult.from_dict(value) for value in example["stages"]]
    payload = build_support_bundle(plan, stages, codespyglass_version=__version__)
    archive_path = write_support_bundle(payload, tmp_path / f"export-{scenario}")
    with zipfile.ZipFile(archive_path) as archive:
        exported = json.loads(archive.read("support.json"))
        preview = archive.read("support.html").decode()
    assert exported == payload
    assert [row["state"] for row in exported["stages"]] == [stage.state for stage in stages]
    assert [row["error_code"] for row in exported["stages"]] == [
        stage.error_code for stage in stages
    ]
    assert html.escape(archive_path.with_name("support.json").read_text()) in preview
    assert "example.com" not in preview and "reviewer@example.test" not in preview
    assert str(tmp_path) not in preview
    assert "input_sha256" not in preview and "artifact" not in preview
