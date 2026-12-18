"""The support command previews exact allowlisted bytes before local-only export."""

import argparse
import json
import socket
import sys
import urllib.request
import zipfile

import pytest

from codespyglass import support_cli
from codespyglass.assessment_models import AssessmentPlan, ProjectAssessmentProfile, WebsiteTarget
from codespyglass.assessment_sessions import create_session, load_session, record_stage
from codespyglass.run_contact import RunContact

RUN_ID = "00000000-0000-4000-8000-000000000123"


@pytest.fixture
def saved_run(tmp_path):
    target = tmp_path / "PRIVATE_PROJECT_MARKER"
    target.mkdir()
    (target / "source.py").write_text("PRIVATE_SOURCE_MARKER")
    plan = AssessmentPlan(
        target,
        tmp_path / "reports",
        ProjectAssessmentProfile(
            ("quality", "website", "extras"),
            selected_tools=("ruff",),
            websites=(WebsiteTarget("private-site", "https://example.com/private-website-marker"),),
        ),
        RunContact("PRIVATE_CONTACT_MARKER", "private-contact@example.invalid"),
        run_id=RUN_ID,
        created_at="2026-12-10T12:00:00Z",
    )
    create_session(plan, at="2026-12-10T12:00:00Z")
    record_stage(RUN_ID, "repository-private-target", "pending", at="2026-12-10T12:00:01Z")
    record_stage(RUN_ID, "repository-private-target", "running", at="2026-12-10T12:00:02Z")
    record_stage(
        RUN_ID,
        "repository-private-target",
        "failed",
        at="2026-12-10T12:00:03Z",
        error_code="stage_failed",
    )
    record_stage(RUN_ID, "repository-private-target", "pending", at="2026-12-10T12:00:04Z")
    record_stage(RUN_ID, "repository-private-target", "running", at="2026-12-10T12:00:05Z")
    record_stage(
        RUN_ID,
        "repository-private-target",
        "succeeded",
        at="2026-12-10T12:00:06Z",
        artifact="private-artifact/results.json",
        artifact_sha256="a" * 64,
        input_sha256="b" * 64,
    )
    record_stage(RUN_ID, "website-private-site", "pending", at="2026-12-10T12:00:07Z")
    record_stage(RUN_ID, "website-private-site", "running", at="2026-12-10T12:00:08Z")
    record_stage(
        RUN_ID,
        "website-private-site",
        "failed",
        at="2026-12-10T12:00:09Z",
        error_code="quota_unavailable",
    )
    return plan


def _payload(output):
    return json.JSONDecoder().raw_decode(output[output.index("{") :])[0]


def test_preview_uses_latest_attempt_per_stage_and_never_writes_package(
    saved_run, tmp_path, capsys
):
    before = load_session(RUN_ID).to_dict()
    assert support_cli.main(["preview", RUN_ID]) == 0
    captured = capsys.readouterr()
    data = _payload(captured.out)
    assert [row["state"] for row in data["stages"]] == ["succeeded", "failed"]
    assert [row["attempt"] for row in data["stages"]] == [2, 1]
    assert [row["kind"] for row in data["stages"]] == ["repository", "website"]
    for marker in [
        "PRIVATE_",
        "private-contact",
        "private-site",
        "private-artifact",
        "example.com",
        RUN_ID,
        str(tmp_path),
        "a" * 64,
        "b" * 64,
    ]:
        assert marker not in captured.out + captured.err
    assert load_session(RUN_ID).to_dict() == before
    assert not list(tmp_path.rglob("support.zip"))


def test_export_yes_prints_the_exact_payload_before_writing(
    saved_run, tmp_path, capsys, monkeypatch
):
    destination = tmp_path / "support"
    original = support_cli.write_support_bundle

    def checked(payload, output, *, targets):
        preview = capsys.readouterr().out
        assert _payload(preview) == dict(payload)
        assert not destination.exists()
        assert tuple(targets) == (saved_run.root,)
        return original(payload, output, targets=targets)

    monkeypatch.setattr(support_cli, "write_support_bundle", checked)
    assert support_cli.main(["export", RUN_ID, "--output", str(destination), "--yes"]) == 0
    with zipfile.ZipFile(destination / "support.zip") as archive:
        assert set(archive.namelist()) == {"support.json", "support.html"}
        assert json.loads(archive.read("support.json")) == json.loads(
            (destination / "support.json").read_bytes()
        )
    assert "Nothing has been uploaded" in capsys.readouterr().out


@pytest.mark.parametrize(
    "answer, expected", [("n", False), ("", False), ("yes", True), ("y", True)]
)
def test_interactive_export_requires_affirmative_confirmation(
    saved_run, tmp_path, answer, expected
):
    destination = tmp_path / "support"
    output = []

    def confirm(prompt):
        assert any("package_id" in value for value in output)
        assert not destination.exists()
        return answer

    assert (
        support_cli.main(
            ["export", RUN_ID, "--output", str(destination)],
            interactive=True,
            input_fn=confirm,
            output_fn=output.append,
        )
        == 0
    )
    assert destination.exists() is expected


def test_noninteractive_export_without_yes_does_not_prompt_or_write(saved_run, tmp_path, capsys):
    def no_prompt(prompt):
        pytest.fail("A noninteractive command must not wait for input")

    output = tmp_path / "support"
    assert (
        support_cli.main(
            ["export", RUN_ID, "--output", str(output)], interactive=False, input_fn=no_prompt
        )
        == 2
    )
    assert not output.exists()
    assert "--yes" in capsys.readouterr().err


@pytest.mark.parametrize("exception, expected", [(EOFError, 0), (KeyboardInterrupt, 130)])
def test_cancelled_confirmation_never_writes(saved_run, tmp_path, exception, expected):
    def cancel(prompt):
        raise exception

    destination = tmp_path / "support"
    assert (
        support_cli.main(
            ["export", RUN_ID, "--output", str(destination)], interactive=True, input_fn=cancel
        )
        == expected
    )
    assert not destination.exists()


def test_project_output_and_existing_output_are_rejected_without_confirmation(saved_run, tmp_path):
    existing = tmp_path / "existing"
    existing.mkdir()
    (existing / "keep").write_text("keep")
    for output in [saved_run.root / "support", existing]:
        assert support_cli.main(["export", RUN_ID, "--output", str(output), "--yes"]) != 0
    assert not (saved_run.root / "support").exists()
    assert (existing / "keep").read_text() == "keep"


@pytest.mark.parametrize(
    "argv",
    [
        ["preview", "PRIVATE_INVALID_RUN_ID"],
        ["export", RUN_ID, "--output", "PRIVATE_RELATIVE_PATH", "--yes"],
        ["export", RUN_ID, "--output"],
    ],
)
def test_invalid_arguments_have_static_errors_without_echoing_private_values(argv, capsys):
    assert support_cli.main(argv) == 2
    captured = capsys.readouterr()
    assert "PRIVATE_" not in captured.out + captured.err


def test_session_and_unexpected_errors_are_sanitized(tmp_path, capsys, monkeypatch):
    assert support_cli.main(["preview", RUN_ID]) == 1
    assert RUN_ID not in capsys.readouterr().err

    def broken(run_id):
        raise RuntimeError("PRIVATE_EXCEPTION_MARKER " + str(tmp_path))

    monkeypatch.setattr(support_cli, "load_session", broken)
    assert support_cli.main(["preview", RUN_ID]) == 1
    captured = capsys.readouterr()
    assert "PRIVATE_" not in captured.err and str(tmp_path) not in captured.err


def test_parent_parser_registration_and_dispatch_do_not_require_cli_edits(saved_run, capsys):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command")
    support_cli.add_support_commands(commands)
    args = parser.parse_args(["support", "preview", RUN_ID])
    assert args.command == "support"
    assert support_cli.run_support(args) == 0
    assert _payload(capsys.readouterr().out)["stages"][0]["attempt"] == 2


def test_missing_stdin_and_confirmation_failures_do_not_write_or_leak(
    saved_run, tmp_path, capsys, monkeypatch
):
    destination = tmp_path / "support"
    monkeypatch.setattr(sys, "stdin", None)
    assert support_cli.main(["export", RUN_ID, "--output", str(destination)]) == 2

    def broken(prompt):
        raise OSError("PRIVATE_TERMINAL_MARKER " + str(tmp_path))

    assert (
        support_cli.main(
            ["export", RUN_ID, "--output", str(destination)], interactive=True, input_fn=broken
        )
        == 2
    )
    captured = capsys.readouterr()
    assert "PRIVATE_TERMINAL_MARKER" not in captured.out + captured.err
    assert not destination.exists()


def test_site_only_support_export_is_local_and_has_explicit_empty_target_context(
    tmp_path, monkeypatch, capsys
):
    plan = AssessmentPlan(
        None,
        tmp_path / "report",
        ProjectAssessmentProfile(
            ("website",),
            websites=(WebsiteTarget("site", "https://example.com/private-site-marker"),),
        ),
        run_id=RUN_ID,
        created_at="2026-12-10T12:00:00Z",
    )
    create_session(plan, at="2026-12-10T12:00:00Z")

    def no_network(*args, **kwargs):
        pytest.fail("Support commands must not contact the network")

    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    destination = tmp_path / "support"
    assert support_cli.main(["export", RUN_ID, "--output", str(destination), "--yes"]) == 0
    assert (destination / "support.zip").is_file()
    captured = capsys.readouterr()
    assert "example.com" not in captured.out + captured.err
    assert RUN_ID not in captured.out + captured.err
