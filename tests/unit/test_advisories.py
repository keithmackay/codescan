"""Canonical advisory identifiers stay useful without trusting supplied URLs."""

import json

import pytest

from codespyglass.advisories import advisory_url, cve_ids, cve_overviews, vulnerability_sort_key
from codespyglass.analyzers.osv_scanner import Vulnerability
from codespyglass.priorities import build_priority_assessments
from codespyglass.renderers.json import render_results
from codespyglass.renderers.markdown import render_report


def _vulnerability(identifier="GHSA-abcd-1234-efgh", *, aliases=(), severity="CRITICAL", **kwargs):
    return Vulnerability(
        advisory_id=identifier,
        aliases=list(aliases),
        package=kwargs.get("package", "example-package"),
        ecosystem="npm",
        version="1.0.0",
        fixed_versions=["1.0.1"],
        affected_ranges=["introduced=0, fixed=1.0.1"],
        source_path="package-lock.json",
        summary=kwargs.get("summary", "Synthetic advisory description."),
        severity=severity,
    )


def test_cve_ids_come_from_primary_and_all_aliases_without_mutating_raw_evidence():
    aliases = ["cve-2025-12345", "CVE-2024-1234", "CVE-2025-12345", "OSV-2025-1"]
    vulnerability = _vulnerability("cve-2023-9876", aliases=aliases)
    record = vulnerability.to_dict()

    assert record["advisory_id"] == "cve-2023-9876"
    assert record["aliases"] == aliases
    assert record["cve_ids"] == ["CVE-2023-9876", "CVE-2024-1234", "CVE-2025-12345"]
    assert record["cve_status"] == "available"
    assert record["cve_overviews"] == [
        {"id": value, "url": f"https://nvd.nist.gov/vuln/detail/{value}", "source": "NVD"}
        for value in record["cve_ids"]
    ]
    assert record["advisory_url"] == "https://nvd.nist.gov/vuln/detail/CVE-2023-9876"
    assert record["fixed_versions"] == ["1.0.1"]
    assert record["affected_ranges"] == ["introduced=0, fixed=1.0.1"]


@pytest.mark.parametrize(
    "identifier",
    [
        "CVE-2026-123",
        "CVE-26-1234",
        "CVE-2026-1234/../../",
        "CVE-2026-1234\n",
        " CVE-2026-1234",
        "CVE-2026-１２３４",
        "prefix-CVE-2026-1234",
        "https://nvd.nist.gov/vuln/detail/CVE-2026-1234",
        'CVE-2026-1234" onclick=alert(1)',
        "javascript:alert(1)",
    ],
)
def test_cve_detection_requires_an_exact_ascii_identifier(identifier):
    assert cve_ids(identifier, [identifier]) == []
    assert cve_overviews(identifier) == []
    if identifier.startswith(("CVE-", " ", "https:", "javascript:")):
        assert advisory_url(identifier) is None


@pytest.mark.parametrize(
    "identifier,expected",
    [
        ("gHsA-AbCd-1234-EfGh", "https://github.com/advisories/GHSA-abcd-1234-efgh"),
        ("PYSEC-2025-123", "https://osv.dev/vulnerability/PYSEC-2025-123"),
        ("GO-2025-1234", "https://osv.dev/vulnerability/GO-2025-1234"),
        ("CVE-2025-12345", "https://nvd.nist.gov/vuln/detail/CVE-2025-12345"),
        ("GHSA-malformed", None),
        ("//evil.example/", None),
        ('advisory"onmouseover=alert(1)', None),
        ("", None),
    ],
)
def test_advisory_links_use_only_canonical_trusted_hosts(identifier, expected):
    assert advisory_url(identifier) == expected


def test_missing_cve_is_explicit_and_retains_a_readable_advisory_fallback():
    vulnerability = _vulnerability(aliases=["CVE-not-a-real-id"])
    record = vulnerability.to_dict()
    assert record["cve_ids"] == []
    assert record["cve_overviews"] == []
    assert record["cve_status"] == "not_supplied"
    assert record["advisory_url"] == "https://github.com/advisories/GHSA-abcd-1234-efgh"
    report = render_report("sample", [], vulnerabilities=[vulnerability])
    assert "No CVE ID supplied; review the advisory." in report
    assert "https://github.com/advisories/GHSA-abcd-1234-efgh" in report


def test_json_and_markdown_expose_critical_cve_aliases_and_fix_context():
    low = _vulnerability("PYSEC-2026-1", severity="low")
    critical = _vulnerability(
        aliases=["CVE-2026-1234", "cve-2026-56789"],
        severity="cRiTiCaL",
        summary="Fix this example. | <script>bad()</script>\n## Forged heading",
    )
    payload = json.loads(render_results("sample", [], "scan", vulnerabilities=[low, critical]))
    critical_record = payload["vulnerabilities"][1]
    assert critical_record["cve_ids"] == ["CVE-2026-1234", "CVE-2026-56789"]
    assert critical_record["cve_overviews"][0]["url"].endswith("/CVE-2026-1234")
    report = render_report("sample", [], vulnerabilities=[low, critical])
    section = report.split("## Known vulnerability results", 1)[1]
    assert section.index("GHSA-abcd-1234-efgh") < section.index("PYSEC-2026-1")
    assert "[CVE-2026-1234](https://nvd.nist.gov/vuln/detail/CVE-2026-1234)" in section
    assert "[CVE-2026-56789](https://nvd.nist.gov/vuln/detail/CVE-2026-56789)" in section
    assert "1.0.1" in section and "package-lock.json" in section
    assert "Fix this example." in section
    assert "<script>" not in section
    assert "\n## Forged heading" not in section


def test_critical_priority_examples_include_cve_aliases_from_merged_records():
    first = _vulnerability(aliases=["CVE-2026-1234"])
    second = _vulnerability("CVE-2026-1234", aliases=[first.advisory_id, "CVE-2026-56789"])
    priority = next(
        item
        for item in build_priority_assessments(vulnerabilities=[first, second])
        if item.metric_id == "dependencies.known_advisories"
    )
    assert priority.level == 1
    assert len(priority.examples) == 1
    assert "CVE-2026-1234, CVE-2026-56789" in priority.examples[0].detail
    assert priority.examples[0].ref.startswith("advisory:")


def test_vulnerability_sorting_places_all_critical_matches_before_lower_severities():
    vulnerabilities = [
        _vulnerability("PYSEC-2026-1", severity="unknown"),
        _vulnerability("PYSEC-2026-2", severity="low"),
        _vulnerability("PYSEC-2026-3", severity="HIGH"),
        _vulnerability("PYSEC-2026-4", severity="moderate"),
        _vulnerability("PYSEC-2026-5", severity=" Critical "),
    ]
    assert [v.advisory_id for v in sorted(vulnerabilities, key=vulnerability_sort_key)] == [
        "PYSEC-2026-5",
        "PYSEC-2026-3",
        "PYSEC-2026-4",
        "PYSEC-2026-2",
        "PYSEC-2026-1",
    ]
