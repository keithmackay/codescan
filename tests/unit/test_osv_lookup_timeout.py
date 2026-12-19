"""OSV-Scanner call analysis is disabled and the lookup time limit is configurable."""

import subprocess
from inspect import signature
from pathlib import Path

import pytest

from codespyglass.analyzers.osv_scanner import (
    DEFAULT_LOOKUP_TIMEOUT_SECONDS,
    MAX_LOOKUP_TIMEOUT_SECONDS,
    OsvScanResult,
    _osv_command,
    run_osv_scanner,
)
from codespyglass.cli import main


def _fake_scanner(version: str, calls: list[tuple[list[str], dict]], stdout='{"results": []}'):
    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        if "--version" in command:
            return subprocess.CompletedProcess(command, 0, f"osv-scanner version: {version}", "")
        return subprocess.CompletedProcess(command, 0, stdout, "")

    return fake_run


@pytest.mark.parametrize(
    ("mode", "include_licenses"), [("offline", False), ("online", False), ("online", True)]
)
def test_v2_command_always_disables_call_analysis(tmp_path, mode, include_licenses):
    command = _osv_command("osv-scanner", tmp_path, mode, include_licenses, 2)
    assert command[:3] == ["osv-scanner", "scan", "source"]
    assert "--no-call-analysis=all" in command
    assert command[-2:] == ["--format", "json"]


def test_v1_command_is_unchanged_and_has_no_call_analysis_flag(tmp_path):
    command = _osv_command("osv-scanner", tmp_path, "online", True, 1)
    assert command == [
        "osv-scanner",
        "--licenses",
        "scan",
        "source",
        "-r",
        str(tmp_path.resolve()),
        "--format",
        "json",
    ]
    assert not any("call-analysis" in part for part in command)


def test_runner_passes_no_call_analysis_to_v2_scanner(tmp_path, monkeypatch):
    calls: list[tuple[list[str], dict]] = []
    monkeypatch.setattr(subprocess, "run", _fake_scanner("2.2.4", calls))
    result = run_osv_scanner(tmp_path, executable="osv-scanner", mode="online")
    assert result.status == "completed"
    assert "--no-call-analysis=all" in calls[-1][0]


def test_runner_omits_no_call_analysis_for_v1_scanner(tmp_path, monkeypatch):
    calls: list[tuple[list[str], dict]] = []
    monkeypatch.setattr(subprocess, "run", _fake_scanner("1.9.2", calls))
    result = run_osv_scanner(tmp_path, executable="osv-scanner", mode="online")
    assert result.status == "completed"
    assert not any("call-analysis" in part for part in calls[-1][0])


def test_runner_uses_default_and_explicit_timeout(tmp_path, monkeypatch):
    calls: list[tuple[list[str], dict]] = []
    monkeypatch.setattr(subprocess, "run", _fake_scanner("2.2.4", calls))
    run_osv_scanner(tmp_path, executable="osv-scanner", mode="online")
    assert DEFAULT_LOOKUP_TIMEOUT_SECONDS == 600
    assert calls[-1][1]["timeout"] == 600
    run_osv_scanner(tmp_path, executable="osv-scanner", mode="online", timeout_seconds=1500)
    assert calls[-1][1]["timeout"] == 1500


def test_timeout_message_names_the_limit_and_the_option(tmp_path, monkeypatch):
    def fake_run(command, **kwargs):
        if "--version" in command:
            return subprocess.CompletedProcess(command, 0, "osv-scanner 2.2.4", "")
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = run_osv_scanner(
        tmp_path, executable="osv-scanner", mode="online", timeout_seconds=1200
    )
    assert result.status == "partial"
    assert result.message == (
        "OSV-Scanner did not finish within 1,200 seconds (set --lookup-timeout to allow longer)."
    )


def test_license_fallback_after_scanner_error_uses_the_lookup_timeout(tmp_path, monkeypatch):
    def fake_run(command, **kwargs):
        if "--version" in command:
            return subprocess.CompletedProcess(command, 0, "osv-scanner 2.2.4", "")
        return subprocess.CompletedProcess(
            command, 0, '{"results": []}', "deps.dev license request failed"
        )

    fallback_kwargs: list[dict] = []

    def fallback(dependencies, **kwargs):
        fallback_kwargs.append(kwargs)
        return [], "partial", "fallback ran", []

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(
        "codespyglass.analyzers.osv_scanner._deps_dev_http_batch_fallback", fallback
    )
    run_osv_scanner(
        tmp_path,
        executable="osv-scanner",
        mode="online",
        include_licenses=True,
        timeout_seconds=900,
    )
    assert fallback_kwargs == [{"timeout_seconds": 900}]


def test_license_only_route_uses_the_lookup_timeout(tmp_path, monkeypatch):
    fallback_kwargs: list[dict] = []

    def fallback(dependencies, **kwargs):
        fallback_kwargs.append(kwargs)
        return [], "completed", "ok", []

    monkeypatch.setattr(
        "codespyglass.analyzers.osv_scanner._deps_dev_http_batch_fallback", fallback
    )
    run_osv_scanner(
        tmp_path,
        executable="osv-scanner",
        mode="online",
        include_licenses=True,
        include_vulnerabilities=False,
        timeout_seconds=42,
    )
    assert fallback_kwargs == [{"timeout_seconds": 42}]


def _capture_cli_scan(monkeypatch) -> dict:
    from codespyglass.scan import write_scan

    captured: dict = {}

    def capture_scan(*args, **kwargs):
        captured.update(signature(write_scan).bind(*args, **kwargs).arguments)

    monkeypatch.setattr("codespyglass.cli.write_scan", capture_scan)
    return captured


def test_cli_lookup_timeout_defaults_to_600(tmp_path, monkeypatch):
    project = tmp_path / "repo"
    project.mkdir()
    captured = _capture_cli_scan(monkeypatch)
    assert main(["scan", str(project), "--minimal"]) == 0
    assert captured["lookup_timeout"] == 600


def test_cli_lookup_timeout_is_threaded_to_write_scan(tmp_path, monkeypatch):
    project = tmp_path / "repo"
    project.mkdir()
    captured = _capture_cli_scan(monkeypatch)
    assert main(["scan", str(project), "--minimal", "--lookup-timeout", "1800"]) == 0
    assert captured["lookup_timeout"] == 1800


@pytest.mark.parametrize("value", ["0", "-5", "abc", "1.5", str(MAX_LOOKUP_TIMEOUT_SECONDS + 1)])
def test_cli_rejects_invalid_lookup_timeout(tmp_path, monkeypatch, capsys, value):
    project = tmp_path / "repo"
    project.mkdir()
    monkeypatch.setattr(
        "codespyglass.cli.write_scan",
        lambda *_args, **_kwargs: pytest.fail("scan should not run"),
    )
    assert main(["scan", str(project), "--minimal", "--lookup-timeout", value]) == 2
    assert "--lookup-timeout" in capsys.readouterr().err


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "source"
    root.mkdir()
    (root / "main.py").write_text("def run(value):\n    return value\n")
    (root / "requirements.txt").write_text("demo-package==1.2.3\n")
    return root


def test_write_scan_passes_lookup_timeout_to_osv_scanner(tmp_path, monkeypatch):
    from codespyglass.scan import write_scan

    calls: list[dict] = []

    def lookup(*args, **kwargs):
        calls.append(kwargs)
        return OsvScanResult("completed", "online")

    monkeypatch.setattr("codespyglass.scan.run_osv_scanner", lookup)
    write_scan(_project(tmp_path), tmp_path / "report", lookup_timeout=777)
    assert [call["timeout_seconds"] for call in calls] == [777]


def test_write_scan_default_lookup_timeout_is_600(tmp_path, monkeypatch):
    from codespyglass.scan import write_scan

    calls: list[dict] = []

    def lookup(*args, **kwargs):
        calls.append(kwargs)
        return OsvScanResult("completed", "online")

    monkeypatch.setattr("codespyglass.scan.run_osv_scanner", lookup)
    write_scan(_project(tmp_path), tmp_path / "report")
    assert [call["timeout_seconds"] for call in calls] == [600]
