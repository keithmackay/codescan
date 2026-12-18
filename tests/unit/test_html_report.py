import json
import re
from datetime import UTC, datetime
from html.parser import HTMLParser

from codespyglass.analyzers.dependencies import Dependency
from codespyglass.analyzers.inventory import FileInventory
from codespyglass.analyzers.osv_scanner import PackageLicense, Vulnerability
from codespyglass.analyzers.package_licenses import DeclaredPackageLicense
from codespyglass.models import (
    AnalyzerStatus,
    Evidence,
    Finding,
    MetricAssessment,
    MetricCoverage,
    ScanScope,
)
from codespyglass.renderers.html import render_html_report


def _static_html(report):
    # The full evidence payload deliberately retains entries beyond preview limits.
    return re.sub(r"<script\b[^>]*>.*?</script>", "", report, flags=re.DOTALL | re.IGNORECASE)


def test_assessment_header_keeps_project_source_date_and_sibling_pages():
    report = render_html_report(
        "sample-project",
        [FileInventory("src/app.py", "Python", 120, 4, 124, 900)],
        started_at=datetime(2026, 1, 1, 23, 50, tzinfo=UTC),
        finished_at=datetime(2026, 1, 2, 15, 45, tzinfo=UTC),
        results_json=json.dumps({"remediation_plan": {"schema_version": "1.0"}}),
    )
    header = re.search(r"<header\b[^>]*>(.*?)</header>", report, flags=re.DOTALL).group(1)
    text = re.sub(r"<[^>]+>", " ", header)
    assert text.split() == [
        "sample-project",
        "2026-01-02",
        "CodeSpyglass",
        "assessment",
        "Brings",
        "coding",
        "details",
        "into",
        "focus",
        "Assessment",
        "Complete",
        "evidence",
    ]
    assert "<h1>sample-project</h1>" in header
    for previous in [
        "Repository assessment",
        "Code review priorities",
        "Files",
        "120",
        "UTC",
        "15:45",
    ]:
        assert previous.casefold() not in header.casefold()
    assert 'href="remediation.html"' in report
    assert "Action plan" in report


def test_header_does_not_turn_a_missing_date_into_an_unexplained_not():
    report = render_html_report("sample-project", [])
    header = re.search(r"<header\b[^>]*>(.*?)</header>", report, flags=re.DOTALL).group(1)
    assert "Date not recorded" in header
    assert "<p>Not</p>" not in header


def test_report_uses_clear_labels_without_changing_coverage_limits():
    report = _static_html(
        render_html_report(
            "sample-project",
            [],
            analyzers=[
                AnalyzerStatus("developer_activity", "skipped"),
                AnalyzerStatus("frontend_accessibility", "completed"),
            ],
        )
    )
    assert "code-pattern review candidate(s)" in report
    assert "Optional developer activity with generic names" in report
    assert "Usability research files" in report
    assert "Nonblank lines</th>" in report
    assert "Check status</h2>" in report
    assert (
        "No supported test-coverage file was found. This does not mean tests lack coverage."
        in report
    )
    assert (
        "The scan does not run tests or verify that coverage reports match all source files"
        in report
    )


def test_html_report_renders_taxonomy_evidence_and_offline_links():
    finding = Finding(
        id="SECURITY-TEST-001",
        category="security",
        title="Source security review candidate",
        summary="A candidate was found for manual review.",
        evidence=[Evidence(kind="source_rule", path="src/example.py", detail="line 7")],
        limitations=["This is not a confirmed vulnerability."],
    )
    report = render_html_report(
        "sample-project",
        [FileInventory("src/example.py", "Python", 12, 2, 14, 250)],
        findings=[finding],
        analyzers=[AnalyzerStatus("source_security", "completed", "1 candidate")],
        scope=ScanScope(),
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
    )

    assert report.startswith("<!doctype html>")
    assert '<html lang="en">' in report
    assert "Security &amp; privacy" in report
    assert "Linked observations" in report
    assert "Source security review candidate" in report
    assert "src/example.py" in report
    assert 'href="files.csv"' in report
    assert 'href="results.json"' in report
    assert "1. Composition" in report
    assert "2. Analysis" in report
    assert "3. What is missing" in report
    assert (
        report.index("1. Composition")
        < report.index("2. Analysis")
        < report.index("3. What is missing")
    )
    assert "What to do next" in report
    assert "Must fix" in report
    assert "does not assign numeric scores" not in report
    assert "no combined overall score" in report
    assert "Diligence context for technical reviewers" in report
    assert '<details class="technical-evidence"' in report
    assert "Confirm shipped components, license obligations, and exceptions" in report
    assert "inventory alone does not establish infringement or exposure" in report
    assert "Browse all 15 assessment dimensions" in report
    assert 'class="investor-table"' in report
    assert 'data-label="What to confirm"' in report
    assert ".investor-table td::before{content:attr(data-label)" in report
    assert 'id="codespyglass-evidence-data"' in report
    assert 'id="codespyglass-evidence-controller"' in report
    assert "<script src=" not in report
    assert "<script" not in _static_html(report)
    assert 'href="#evidence-explorer"' in report


def test_html_report_escapes_project_controlled_values_and_keeps_evidence_expandable():
    finding = Finding(
        id="HOSTILE-001",
        category="code_quality",
        title='<img src=x onerror="alert(1)">',
        summary="</article><script>alert('x')</script>",
        evidence=[Evidence(kind="file", path="src/<script>.py", detail='line 3 "unsafe"')],
        limitations=["<svg onload=alert(1)>"],
    )
    report = render_html_report(
        "<b>project</b>",
        [FileInventory("src/<script>.py", "Python", 1, 0, 1, 10)],
        findings=[finding],
    )

    assert "<title>CodeSpyglass report — &lt;b&gt;project&lt;/b&gt;</title>" in report
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in report
    assert "&lt;/article&gt;&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;" in report
    assert "src/&lt;script&gt;.py" in report
    assert "&lt;svg onload=alert(1)&gt;" in report
    assert '<details class="finding" id="finding-hostile-001-' in report
    assert "— &lt;img src=x onerror=&quot;alert(1)&quot;&gt;</summary>" in report
    assert "<details><summary>Evidence (1 record(s))</summary>" in report
    assert "<details><summary>Limitations</summary>" in report


def test_html_report_includes_dependency_advisory_and_license_evidence():
    report = render_html_report(
        "project",
        [],
        dependencies=[Dependency("pypi", "demo-pkg", "1.2.0", "requirements.txt")],
        vulnerabilities=[
            Vulnerability(
                advisory_id="PYSEC-2026-10",
                aliases=["CVE-2026-1000"],
                package="demo-pkg",
                ecosystem="PyPI",
                version="1.2.0",
                fixed_versions=["1.2.1"],
                affected_ranges=["ECOSYSTEM: introduced=0, fixed=1.2.1"],
                source_path="requirements.txt",
                summary="Not rendered as raw source content.",
                severity="High",
            )
        ],
        analyzers=[AnalyzerStatus("vulnerability_lookup", "completed", "Lookup completed.")],
        package_licenses=[
            PackageLicense(
                package="demo-pkg",
                ecosystem="pypi",
                version="1.2.0",
                licenses=["MIT"],
                violations=[],
                source_path="requirements.txt",
            )
        ],
        declared_package_licenses=[
            DeclaredPackageLicense(
                ecosystem="pypi",
                package="project",
                version="1.0",
                license="Apache-2.0",
                source_path="pyproject.toml",
                confidence="declared",
            )
        ],
    )

    assert "PYSEC-2026-10" in report
    assert "1 known advisory match(es) (0 critical, 1 high)" in report
    assert "Lookup status: completed" in report
    assert "demo-pkg@1.2.0" in report
    assert "1.2.1" in report
    assert "Apache-2.0" in report
    assert "No allowlist violation reported" in report
    assert "These records are evidence for review, not a legal conclusion." in report


def test_html_report_shows_actionable_assessment_and_coverage_details():
    finding = Finding(
        id="issue-1",
        category="security",
        title="Review candidate",
        summary="A narrow pattern needs a maintainer review.",
        evidence=[Evidence(kind="source_rule", path="src/app.py")],
    )
    assessment = MetricAssessment(
        metric_id="code.security.python",
        status="attention_candidate",
        confidence="medium",
        coverage=MetricCoverage(
            status="partial",
            numerator=3,
            denominator=5,
            unit="Python files",
            scope="source files",
            reason="Two files could not be analyzed.",
        ),
        evidence_refs=["finding:issue-1", "analyzer:source_security"],
        interpretation="One source candidate requires human review.",
        recommendation="Check call reachability before changing code.",
    )

    report = render_html_report(
        "project",
        [],
        findings=[finding],
        analyzers=[AnalyzerStatus("source_security", "partial", "Two files skipped.")],
        metric_assessments=[assessment],
    )

    assert "Current metric evidence states:" in report
    assert "1 attention candidate" in report
    assert "Check call reachability before changing code." in report
    assert "<strong>Recommendation:</strong>" in report
    assert "<strong>Analyst recommendation:</strong>" in report
    assert "Coverage: partial. Measured 3 of 5 Python files." in report
    assert "Scope: source files." in report
    assert "confidence in the evidence interpretation" in report
    assert 'href="#finding-issue-1"' in report
    assert 'href="#analyzer-source_security"' in report
    assert 'id="analyzer-source_security"' in report
    assert "How to read assessment statuses" in report
    assert "it is not a score." in report

    class FragmentAudit(HTMLParser):
        def __init__(self):
            super().__init__()
            self.ids: list[str] = []
            self.fragments: list[str] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            attributes = dict(attrs)
            if identifier := attributes.get("id"):
                self.ids.append(identifier)
            href = attributes.get("href")
            if tag == "a" and href and href.startswith("#"):
                self.fragments.append(href[1:])

    audit = FragmentAudit()
    audit.feed(report)
    assert set(audit.fragments) <= set(audit.ids)
    assert len(audit.ids) == len(set(audit.ids))


def test_html_report_distinguishes_unassessed_clean_and_partially_skipped_groups():
    cases = (
        ([], "Requires additional assessment"),
        (
            [AnalyzerStatus("source_security", "completed", "0 candidates")],
            "No matching observations in this scope",
        ),
        (
            [
                AnalyzerStatus("source_security", "completed", "0 candidates"),
                AnalyzerStatus("vulnerability_lookup", "skipped", "OSV-Scanner unavailable."),
            ],
            "Some checks skipped · see reasons",
        ),
        (
            [
                AnalyzerStatus("source_security", "skipped", "Disabled."),
                AnalyzerStatus("vulnerability_lookup", "skipped", "Disabled."),
            ],
            "Check skipped · see reason",
        ),
    )

    for analyzers, expected_state in cases:
        report = render_html_report("project", [], analyzers=analyzers)
        security_card = report.split('id="group-security-privacy"', 1)[0]
        assert expected_state in security_card

    clean_report = render_html_report(
        "project", [], analyzers=[AnalyzerStatus("source_security", "completed", "0 candidates")]
    )
    assert (
        "A zero linked-record count is not a conclusion that issues or risks are absent."
        in clean_report
    )


def test_html_report_normalizes_controls_and_marks_clipped_text():
    long_summary = "Before\x85after " + ("x" * 2_100) + "TAIL_SENTINEL"
    finding = Finding(
        id="issue-2",
        category="code_quality",
        title="Long text",
        summary=long_summary,
    )

    report = render_html_report("project", [], findings=[finding])

    assert "Before\ufffdafter" in report
    assert "\x85" not in report
    assert "[truncated; browse full evidence below]" in report
    assert "TAIL_SENTINEL" not in _static_html(report)
    assert "TAIL_SENTINEL" in report  # Full evidence remains available in the browser.


def test_html_report_bounds_dependency_rows_and_links_json_overflow():
    dependencies = [
        Dependency("pypi", f"package-{index:03}", "1.0", "requirements.txt") for index in range(101)
    ]

    report = render_html_report("project", [], dependencies=dependencies)

    assert "<td>package-099</td>" in report
    assert "<td>package-100</td>" not in report
    assert '1 additional record(s) are in <a href="#evidence-explorer"' in report
    assert 'data-explorer-section="dependencies"' in report


def test_html_report_bounds_finding_advisory_and_license_evidence():
    finding = Finding(
        id="other-1",
        category="other",
        title="Bounded evidence",
        summary="Large evidence collection.",
        evidence=[Evidence(kind="file", path=f"evidence-{index:03}.txt") for index in range(101)],
    )
    vulnerabilities = [
        Vulnerability(
            advisory_id=f"CVE-2026-{index:04}",
            aliases=[],
            package=f"vulnerable-{index:03}",
            ecosystem="PyPI",
            version="1.0",
            fixed_versions=[],
            affected_ranges=[],
            source_path="requirements.txt",
            summary=None,
            severity=None,
        )
        for index in range(101)
    ]
    declared_licenses = [
        DeclaredPackageLicense(
            ecosystem="pypi",
            package=f"declared-{index:03}",
            version="1.0",
            license="MIT",
            source_path="pyproject.toml",
            confidence="declared",
        )
        for index in range(101)
    ]
    package_licenses = [
        PackageLicense(
            package=f"registry-{index:03}",
            ecosystem="pypi",
            version="1.0",
            licenses=["MIT"],
            violations=[],
            source_path="requirements.txt",
        )
        for index in range(101)
    ]

    report = render_html_report(
        "project",
        [],
        findings=[finding],
        vulnerabilities=vulnerabilities,
        declared_package_licenses=declared_licenses,
        package_licenses=package_licenses,
    )

    complete_report = report
    report = _static_html(report)
    assert "evidence-100.txt" in complete_report
    assert "evidence-099.txt" in report
    assert "evidence-100.txt" not in report
    assert "1 additional evidence record(s) are available in" in report
    assert "CVE-2026-0099" in report
    assert "CVE-2026-0100" not in report
    assert "Showing 100 of 101 matches" in report
    assert "declared-099" in report
    assert "declared-100" not in report
    assert "1 additional manifest license record(s) are in" in report
    assert "registry-099" in report
    assert "registry-100" not in report
    assert "1 additional registry license record(s) are in" in report


def test_critical_cve_links_and_all_evidence_are_available_in_report():
    advisory = Vulnerability(
        advisory_id="GHSA-abcd-2345-6789",
        aliases=["CVE-2026-12345", "cve-2026-45678", 'CVE-2026-1234" onclick=evil'],
        package="affected-package",
        ecosystem="npm",
        version="1.0.0",
        fixed_versions=["1.0.1"],
        affected_ranges=["introduced=0, fixed=1.0.1"],
        source_path="package-lock.json",
        summary="Unsafe dependency behavior & a maintainer-described remedy.",
        severity="CRITICAL",
    )
    report = render_html_report("project", [], vulnerabilities=[advisory])
    static = _static_html(report)
    assert 'href="https://nvd.nist.gov/vuln/detail/CVE-2026-12345"' in static
    assert 'href="https://nvd.nist.gov/vuln/detail/CVE-2026-45678"' in static
    assert 'target="_blank" rel="noopener noreferrer"' in static
    assert "Unsafe dependency behavior &amp; a maintainer-described remedy." in static
    assert 'data-explorer-severity="critical"' in static
    assert 'href="https://nvd.nist.gov/vuln/detail/CVE-2026-1234&quot;' not in static
    data = re.search(
        r'<script[^>]+id="codespyglass-evidence-data"[^>]*>(.*?)</script>', report, re.DOTALL
    )
    assert data
    payload = json.loads(data.group(1))
    assert payload["vulnerabilities"][0]["cve_ids"] == ["CVE-2026-12345", "CVE-2026-45678"]
    assert payload["vulnerabilities"][0]["affected_ranges"] == ["introduced=0, fixed=1.0.1"]


def test_critical_matches_are_not_hidden_by_a_large_low_severity_preview():
    from dataclasses import replace

    low = Vulnerability("CVE-2026-1000", [], "aaa-low", "npm", "1", [], [], None, None, "low")
    critical = replace(
        low, advisory_id="CVE-2026-99999", package="zzz-critical", severity="Critical"
    )
    report = render_html_report(
        "project",
        [],
        vulnerabilities=[replace(low, package=f"aaa-{i}") for i in range(105)] + [critical],
    )
    static = _static_html(report)
    assert 'href="https://nvd.nist.gov/vuln/detail/CVE-2026-99999"' in static
    preview = static.split('id="known-vulnerability-results"')[1]
    assert preview.index("zzz-critical") < preview.index("aaa-0")
    assert "Browse all 106 advisory matches" in preview
