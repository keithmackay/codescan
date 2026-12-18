import copy
import html
import json
from html.parser import HTMLParser

import pytest

from codespyglass.renderers.external_tools import (
    EXTERNAL_TOOLS_STYLE,
    FINDING_PREVIEW_LIMIT,
    render_external_tool_results,
)


def _escape(value):
    return html.escape(str(value), quote=True)


def _run(**changes):
    run = {
        "tool_id": "ruff",
        "label": "Ruff",
        "version": "0.17.6",
        "license": "MIT",
        "homepage": "https://docs.astral.sh/ruff/",
        "status": "completed",
        "reason": None,
        "elapsed_seconds": 0.25,
        "matched_files": 5,
        "scanned_files": 3,
        "excluded_binary_files": 2,
        "omitted_files": 0,
        "adapter_version": "1.0",
        "execution_mode": "native_process",
        "configuration_mode": "codespyglass_managed",
        "network": "not_intended_not_os_enforced",
        "findings": [
            {
                "rule_id": "F401",
                "severity": "diagnostic",
                "message": "Unused import.",
                "path": "src/main.py",
                "line": 12,
                "rule_url": "https://docs.astral.sh/ruff/rules/unused-import/",
            }
        ],
        "metrics": [],
        "limitations": ["Only selected snapshot files were reviewed."],
    }
    return run | changes


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == "a":
            self.links.append(dict(attrs))


def test_attribution_scope_rule_location_and_original_severity_without_grade():
    rendered = render_external_tool_results([_run()], escape=_escape)
    assert 'id="external-tools"' in rendered
    assert 'id="external-tool-1-heading"' in rendered
    for value in [
        "Ruff",
        "0.17.6",
        "MIT",
        "5 matched; 3 supplied to tool; 0 omitted; 2 binary files excluded",
        "0.25 seconds",
        "F401",
        "diagnostic",
        "src/main.py:12",
        "Unused import.",
    ]:
        assert value in rendered
    assert "CodeSpyglass’s five-point metric ratings" in rendered
    assert "no additional grade is assigned" in rendered
    assert "Tool version" in rendered
    assert "Original tool severity" in rendered
    assert "What was covered and remaining limits" in rendered
    assert "Browse complete tool evidence" in rendered
    assert "not prevented from accessing the network" in rendered
    assert "upstream" not in rendered.casefold()
    assert "normalized" not in rendered.casefold()
    assert 'class="priority-level' not in rendered and 'class="rating-' not in rendered
    parsed = _Links()
    parsed.feed(rendered)
    official = [link for link in parsed.links if link["href"].startswith("https:")]
    assert len(official) == 2
    assert all(
        link["target"] == "_blank" and link["rel"] == "noopener noreferrer" for link in official
    )
    assert "details" in parsed.tags and "table" in parsed.tags
    assert "<script" not in rendered


@pytest.mark.parametrize(
    "status,expected",
    [
        ("completed", "Completed"),
        ("partial", "Partial — evidence incomplete"),
        ("skipped", "Not run"),
        ("failed", "Could not complete"),
        ("unsupported", "Unsupported"),
        ("missing", "Tool unavailable"),
        ("unexpected", "Status not supplied"),
    ],
)
def test_incomplete_run_states_are_explicit_and_never_green(status, expected):
    rendered = render_external_tool_results(
        [_run(status=status, reason="Selected files could not all be reviewed.", findings=[])],
        escape=_escape,
    )
    assert expected in rendered
    assert "Selected files could not all be reviewed." in rendered
    assert "an empty list is not proof of safety" in rendered
    assert "green" not in rendered and "success" not in rendered
    if status != "completed":
        assert 'class="ext-status ext-status-incomplete"' in rendered


def test_hostile_text_is_escaped_and_only_canonical_upstream_links_are_active():
    payload = '<img src=x onerror="alert(1)">'
    run = _run(label=payload, homepage="javascript:alert(1)", reason=payload, license=payload)
    run["findings"] = [
        {
            "rule_id": payload,
            "severity": payload,
            "message": payload,
            "path": payload,
            "line": "<script>alert(1)</script>",
            "rule_url": url,
        }
        for url in [
            "javascript:alert(1)",
            "https://docs.astral.sh.evil.invalid/ruff/",
            "https://user:secret@docs.astral.sh/ruff/",
            "https://docs.astral.sh/ruff/?secret=value",
            "https://github.com/unreviewed/ruff",
            "https://docs.astral.sh/%2f%2fevil.invalid/",
        ]
    ]
    rendered = render_external_tool_results([run], escape=_escape)
    parsed = _Links()
    parsed.feed(rendered)
    assert not any(link["href"].startswith(("https:", "javascript:")) for link in parsed.links)
    assert "img" not in parsed.tags and "script" not in parsed.tags
    assert "&lt;img" in rendered
    assert "secret@" not in rendered and "secret=value" not in rendered


def test_preview_bounds_preserve_input_and_link_to_complete_normalized_evidence():
    findings = [
        _run()["findings"][0] | {"rule_id": f"RULE-{index:03d}"}
        for index in range(FINDING_PREVIEW_LIMIT + 5)
    ]
    runs = [_run(findings=findings)]
    original = copy.deepcopy(runs)
    rendered = render_external_tool_results(runs, escape=_escape)
    assert "Tool findings (105)" in rendered
    assert "RULE-099" in rendered and "RULE-100" not in rendered
    assert "Preview shows up to 100 findings" in rendered
    assert 'data-explorer-section="other"' in rendered
    assert 'data-explorer-search="external_tool_runs"' in rendered
    assert '<a href="results.json">results.json</a>' in rendered
    assert runs == original
    # The renderer is a bounded preview. The original normalized payload remains
    # complete for the shared report JSON/evidence browser to embed losslessly.
    assert (
        len(
            json.loads(json.dumps({"external_tool_runs": runs}))["external_tool_runs"][0][
                "findings"
            ]
        )
        == 105
    )


def test_descriptive_measurements_preserve_definitions_and_ignore_raw_fields():
    run = _run(
        tool_id="scc",
        label="scc",
        homepage="https://github.com/boyter/scc",
        findings=[],
        metrics=[
            {
                "name": "Code lines",
                "value": 1234,
                "unit": "lines",
                "basis": "scc code-line classification, excluding comments and blanks.",
            }
        ],
        raw_stdout="PRIVATE RAW OUTPUT",
        credentials="PRIVATE TOKEN",
        source="PRIVATE SOURCE",
    )
    run["findings"] = [
        _run()["findings"][0] | {"snippet": "PRIVATE SNIPPET", "secret": "PRIVATE SECRET"}
    ]
    rendered = render_external_tool_results([run], escape=_escape)
    assert ">1k<" in rendered and "scc code-line classification" in rendered
    assert "not CodeSpyglass ratings" in rendered
    assert "Its line definitions can differ" in rendered
    for raw in [
        "PRIVATE RAW OUTPUT",
        "PRIVATE TOKEN",
        "PRIVATE SOURCE",
        "PRIVATE SNIPPET",
        "PRIVATE SECRET",
    ]:
        assert raw not in rendered


def test_supported_rule_overviews_and_baseline_note_stay_minimal():
    runs = [
        _run(
            tool_id="hadolint",
            homepage="https://github.com/hadolint/hadolint",
            findings=[
                {
                    "rule_id": "DL3006",
                    "rule_url": "https://github.com/hadolint/hadolint/wiki/DL3006",
                }
            ],
        ),
        _run(
            tool_id="bandit",
            homepage="https://bandit.readthedocs.io/",
            findings=[
                {
                    "rule_id": "B105",
                    "rule_url": "https://bandit.readthedocs.io/en/latest/plugins/b105_hardcoded_password_string.html",
                }
            ],
        ),
    ]
    rendered = render_external_tool_results(runs, escape=_escape)
    assert 'href="https://github.com/hadolint/hadolint/wiki/DL3006"' in rendered
    assert (
        'href="https://bandit.readthedocs.io/en/latest/plugins/b105_hardcoded_password_string.html"'
        in rendered
    )
    for empty in [None, []]:
        baseline = render_external_tool_results(empty, escape=_escape)
        assert "No optional tool run data" in baseline
        assert len(baseline) < 350
        assert "failed" not in baseline and "warning" not in baseline
    assert "focus-visible" in EXTERNAL_TOOLS_STYLE


def test_unavailable_or_oversized_numbers_cannot_break_the_whole_report():
    rendered = render_external_tool_results(
        [_run(elapsed_seconds=float("nan"), matched_files=10**400, scanned_files=None)],
        escape=_escape,
    )
    assert "Outside the numeric preview range" in rendered
    assert "Not supplied" in rendered


def test_line_units_change_display_without_changing_file_counts_or_source_coordinates():
    run = _run(
        tool_id="scc",
        label="scc",
        metrics=[
            {"name": "Code size", "value": 1234, "unit": "lines", "basis": "Own code definition"},
            {"name": "File count", "value": 1234, "unit": "files", "basis": "Files supplied"},
            {"name": "Unknown unit", "value": 1234, "unit": {}, "basis": "No unit supplied"},
        ],
    )
    run["findings"][0]["line"] = 1234
    rendered = render_external_tool_results([run], escape=_escape)
    assert "<td>Code size</td><td>1k</td><td>lines</td>" in rendered
    assert "<td>File count</td><td>1,234</td><td>files</td>" in rendered
    assert "<td>Unknown unit</td><td>1,234</td>" in rendered
    assert ":1234" in rendered


def test_runs_saved_before_the_rename_keep_their_managed_settings_label():
    rendered = render_external_tool_results(
        [_run(configuration_mode="codescan_managed")], escape=_escape
    )
    assert "Settings managed by CodeSpyglass" in rendered
