"""Interactive and unattended contact entry precedes all project discovery."""

import io

import pytest

from codescan import cli
from codescan.run_contact import RunContact


class _InteractiveInput(io.StringIO):
    def isatty(self):
        return True


@pytest.fixture
def scan(tmp_path, monkeypatch):
    root = tmp_path / "客户 project"
    root.mkdir()
    calls, events = [], []
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO())

    def reporting(*args, **kwargs):
        from codescan.project_preferences import ProjectPreferences

        events.append("discovery")
        return ProjectPreferences("overall", "aggregate"), None

    def write(*args, **kwargs):
        events.append("scan")
        calls.append(kwargs)

    monkeypatch.setattr(cli, "_resolve_project_reporting", reporting)
    monkeypatch.setattr(cli, "write_scan", write)
    return ["scan", str(root), "--minimal"], calls, events


def test_unattended_scan_without_contact_flags_keeps_legacy_none(scan):
    arguments, calls, events = scan
    assert cli.main(arguments) == 0
    assert calls[0]["run_contact"] is None
    assert events == ["discovery", "scan"]


def test_unattended_contact_is_validated_and_forwarded(scan):
    arguments, calls, _ = scan
    assert (
        cli.main(
            arguments
            + [
                "--contact-name",
                " Ada ",
                "--contact-email",
                "ada@example.com",
                "--contact-phone",
                "+44 20 1234 5678",
            ]
        )
        == 0
    )
    assert calls[0]["run_contact"] == RunContact("Ada", "ada@example.com", "+44 20 1234 5678")


@pytest.mark.parametrize(
    "fields",
    [
        ["--contact-name", "Ada"],
        ["--contact-email", "ada@example.com"],
        ["--contact-phone", "+44 20 1234 5678"],
        ["--contact-name", "", "--contact-email", "ada@example.com"],
        ["--contact-name", "Ada", "--contact-email", "invalid"],
    ],
)
def test_invalid_or_partial_unattended_contact_rejects_before_discovery(scan, capsys, fields):
    arguments, calls, events = scan
    assert cli.main(arguments + fields) == 2
    assert calls == events == []
    assert "codescan:" in capsys.readouterr().err


def test_interactive_contact_retry_finishes_before_discovery(scan, monkeypatch):
    arguments, calls, events = scan
    monkeypatch.setattr(cli.sys, "stdin", _InteractiveInput())
    answers = iter(["", "Report Contact", "invalid", "contact@example.com", ""])

    def ask():
        events.append("contact")
        return next(answers)

    monkeypatch.setattr("builtins.input", ask)
    assert cli.main(arguments) == 0
    assert calls[0]["run_contact"] == RunContact("Report Contact", "contact@example.com")
    assert events == ["contact"] * 5 + ["discovery", "scan"]


def test_interactive_partial_contact_uses_supplied_name(scan, monkeypatch):
    arguments, calls, events = scan
    monkeypatch.setattr(cli.sys, "stdin", _InteractiveInput())
    answers = iter(["contact@example.com", ""])
    monkeypatch.setattr("builtins.input", lambda: next(answers))
    assert cli.main(arguments + ["--contact-name", "Report Contact"]) == 0
    assert calls[0]["run_contact"] == RunContact("Report Contact", "contact@example.com")
    assert events == ["discovery", "scan"]


def test_interactive_complete_flags_skip_prompts(scan, monkeypatch):
    arguments, calls, _ = scan
    monkeypatch.setattr(cli.sys, "stdin", _InteractiveInput())
    monkeypatch.setattr("builtins.input", lambda: pytest.fail("Complete contact must not prompt"))
    assert (
        cli.main(
            arguments
            + ["--contact-name", "Report Contact", "--contact-email", "contact@example.com"]
        )
        == 0
    )
    assert calls[0]["run_contact"] == RunContact("Report Contact", "contact@example.com")


@pytest.mark.parametrize("answer", ["q", EOFError, KeyboardInterrupt])
def test_interactive_cancel_starts_no_discovery_or_scan(scan, monkeypatch, capsys, answer):
    arguments, calls, events = scan
    monkeypatch.setattr(cli.sys, "stdin", _InteractiveInput())

    def ask():
        if isinstance(answer, str):
            return answer
        raise answer

    monkeypatch.setattr("builtins.input", ask)
    assert cli.main(arguments) == 2
    assert calls == events == []
    assert "no analysis was started" in capsys.readouterr().err


def test_scan_help_groups_contact_flags_and_explains_unattended_use(capsys):
    assert cli.main(["scan", "--help"]) == 0
    help_text = capsys.readouterr().out
    assert "report contact:" in help_text
    assert "--contact-name" in help_text and "--contact-email" in help_text
    assert "For unattended scans" in help_text
