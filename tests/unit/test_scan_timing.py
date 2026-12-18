"""Runtime comparisons distinguish local analysis from network and optional tools."""

import json

import pytest

from codespyglass.analyzers.osv_scanner import OsvScanResult
from codespyglass.renderers.json import render_results
from codespyglass.scan import write_scan


@pytest.mark.parametrize("extras", [False, True])
def test_runtime_boundaries_reconcile_and_survive_in_embedded_json(tmp_path, monkeypatch, extras):
    root = tmp_path / "input"
    root.mkdir()
    (root / "example.py").write_text("print('inert input')\n")
    clock = iter([100.0, 110.0, 130.0, 150.0, 180.0, 200.0])
    monkeypatch.setattr("codespyglass.scan.perf_counter", lambda: next(clock))
    monkeypatch.setattr(
        "codespyglass.scan.run_osv_scanner",
        lambda *args, **kwargs: OsvScanResult("partial", "online", message="fixture lookup"),
    )
    monkeypatch.setattr("codespyglass.optional_tools.run_optional_tools", lambda *a, **kw: [])
    output = tmp_path / "output"
    write_scan(
        root,
        output,
        vulnerability_mode="online" if extras else None,
        include_package_licenses=extras,
        external_tools=("scc",) if extras else (),
    )
    raw = (output / "results.json").read_text()
    timing = json.loads(raw)["scan_timing"]
    # Disabled blocks do not consume an end timestamp or manufacture tool runtime.
    assert timing["collection_seconds"] == (100.0 if extras else 50.0)
    assert timing["advisory_license_seconds"] == (20.0 if extras else 0.0)
    assert timing["optional_static_tools_seconds"] == (30.0 if extras else 0.0)
    assert timing["local_analysis_seconds"] == 50.0
    assert timing["collection_seconds"] == sum(
        timing[key]
        for key in (
            "local_analysis_seconds",
            "advisory_license_seconds",
            "optional_static_tools_seconds",
        )
    )
    html = (output / "evidence.html").read_text()
    assert '"scan_timing"' in html
    assert "fixture lookup" in raw or not extras
    assert "excluded_from_collection" in html
    assert set(timing["environment"]) == {"os", "architecture", "logical_cpu_count"}


def test_old_or_renderer_only_evidence_does_not_invent_base_runtime():
    assert "scan_timing" not in json.loads(render_results("old report", [], "example"))
