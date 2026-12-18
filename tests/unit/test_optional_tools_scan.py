import json

from codespyglass.cli import main
from codespyglass.scan import write_scan


def test_scan_consolidates_optional_evidence_without_installing_or_changing_native_grades(
    tmp_path, monkeypatch
):
    root = tmp_path / "target"
    root.mkdir()
    (root / "main.py").write_text("print('static input')\n")
    calls = []

    def run(path, ids, **kwargs):
        calls.append((path, ids, kwargs))
        return [
            {
                "tool_id": "ruff",
                "label": "Ruff",
                "version": "0.17.6",
                "status": "completed",
                "findings": [
                    {
                        "rule_id": "F821",
                        "severity": "unspecified",
                        "path": "main.py",
                        "line": 1,
                        "message": "Review this upstream Python rule.",
                    }
                ],
                "metrics": [],
            }
        ]

    monkeypatch.setattr("codespyglass.optional_tools.run_optional_tools", run)
    monkeypatch.setattr(
        "codespyglass.optional_tools.prepare_tools",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("scans must not install tools")
        ),
    )
    baseline, extra = tmp_path / "baseline", tmp_path / "extra"
    write_scan(root, baseline, vulnerability_mode=None, include_package_licenses=False)
    write_scan(
        root,
        extra,
        vulnerability_mode=None,
        include_package_licenses=False,
        external_tools=("ruff",),
        external_tool_preparations=(
            {
                "id": "ruff",
                "status": "failed",
                "executable": "/private/cache/tool",
                "reason": "PRIVATE_RAW_LOG",
            },
        ),
    )
    result = json.loads((extra / "results.json").read_text())
    assert calls[0][0] == root and calls[0][1] == ("ruff",)
    assert calls[0][2]["include_hidden"] is False
    assert result["external_tool_runs"][0]["findings"][0]["rule_id"] == "F821"
    assert (
        result["priority_assessments"]
        == json.loads((baseline / "results.json").read_text())["priority_assessments"]
    )
    html = (extra / "report.html").read_text()
    assert (
        html.index('id="what-it-is"')
        < html.index('id="summary"')
        < html.index('id="external-tools"')
        < html.index('id="what-is-missing"')
    )
    for name in ["report.html", "report.md", "results.json"]:
        content = (extra / name).read_text()
        assert "F821" in content or name == "report.md"
        assert "PRIVATE_RAW_LOG" not in content and "/private/cache/tool" not in content


def test_requested_osv_install_failure_stays_visible_in_report(tmp_path):
    root = tmp_path / "target"
    root.mkdir()
    output = tmp_path / "out"
    write_scan(
        root,
        output,
        vulnerability_mode=None,
        include_package_licenses=False,
        external_tool_preparations=(
            {"id": "osv", "status": "failed", "reason": "private failure detail"},
        ),
    )
    run = json.loads((output / "results.json").read_text())["external_tool_runs"][0]
    assert run["tool_id"] == "osv" and run["status"] == "skipped"
    assert run["preparation"]["status"] == "failed"
    assert "not run" in run["reason"]
    assert "private failure detail" not in (output / "results.json").read_text()


def test_no_argument_cli_is_nonblocking_without_terminal_and_guided_with_terminal(
    monkeypatch, capsys
):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert main([]) == 0
    assert "start" in capsys.readouterr().out
    called = []
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr(
        "codespyglass.setup_wizard.run_setup_wizard", lambda path: called.append(path) or 0
    )
    assert main([]) == 0 and called == [None]
