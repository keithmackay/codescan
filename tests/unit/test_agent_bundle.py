import json

import pytest

from codespyglass.agent_bundle import AgentBundleError, create_agent_bundle


@pytest.fixture
def results_json():
    return json.dumps(
        {
            "scan_id": "scan-123",
            "codespyglass_version": "0.1.0",
            "schema_version": "1.0",
            "started_at": "2026-11-12T12:00:00Z",
            "finished_at": "2026-11-12T12:01:00Z",
            "root_label": "/Users/private/project",
            "analyzers": [{"name": "quality", "status": "completed"}],
            "findings": [
                {
                    "id": "QUALITY-001",
                    "category": "quality",
                    "title": "High complexity",
                    "summary": "One method has elevated complexity.",
                    "severity": "medium",
                    "confidence": "high",
                    "limitations": [],
                    "evidence": [
                        {
                            "kind": "complexity",
                            "path": "src/app.py",
                            "detail": "DEV-0123456789ABCDEF changed by dev@example.com",
                        },
                        {
                            "kind": "absolute",
                            "path": "C:\\Users\\private\\project\\main.py",
                            "detail": "file at /home/private/project/main.py",
                        },
                    ],
                },
                {
                    "id": "DOCS-002",
                    "category": "documentation",
                    "title": "Missing API docs",
                    "summary": "Public interfaces lack documentation.",
                    "evidence": [],
                },
            ],
            "files": [{"path": "C:\\Users\\private\\project\\main.py"}],
        }
    )


def test_bundle_defaults_to_all_sections_and_redacts_paths_emails_and_developer_ids(
    results_json,
):
    bundle = json.loads(create_agent_bundle(results_json))
    serialized = json.dumps(bundle)
    assert bundle["bundle_version"] == "2.0"
    assert bundle["included_sections"] == [
        "brief",
        "priorities",
        "findings",
        "vulnerabilities",
        "dependencies",
        "scope",
        "analyzers",
    ]
    assert bundle["source"]["scan_id"] == "scan-123"
    assert "root_label" not in bundle
    assert "C:\\Users" not in serialized
    assert "/home/private" not in serialized
    assert "dev@example.com" not in serialized
    assert "DEV-0123456789ABCDEF" not in serialized
    assert "[developer ID redacted]" in serialized
    assert "src/app.py" in serialized
    assert "files" not in bundle


def test_bundle_selects_finding_ids_and_sections(results_json):
    bundle = json.loads(
        create_agent_bundle(
            results_json,
            finding_ids=["DOCS-002"],
            sections=("findings", "analyzers"),
        )
    )
    assert [finding["id"] for finding in bundle["findings"]] == ["DOCS-002"]
    assert bundle["analyzers"] == [{"name": "quality", "status": "completed"}]
    assert bundle["included_sections"] == ["findings", "analyzers"]


def test_bundle_only_includes_developer_ids_with_explicit_option(results_json):
    default = json.loads(create_agent_bundle(results_json))
    explicit = json.loads(create_agent_bundle(results_json, include_developer_ids=True))
    assert "DEV-0123456789ABCDEF" not in json.dumps(default)
    assert "DEV-0123456789ABCDEF" in json.dumps(explicit)
    assert explicit["redactions"]["developer_ids"] is False


def test_bundle_rejects_invalid_input_and_unknown_or_misapplied_finding_ids():
    with pytest.raises(AgentBundleError, match="valid UTF-8 JSON"):
        create_agent_bundle("not json")
    with pytest.raises(AgentBundleError, match="CodeSpyglass results.json"):
        create_agent_bundle('{"files": []}')
    with pytest.raises(AgentBundleError, match="unknown finding ID"):
        create_agent_bundle('{"findings": []}', finding_ids=["MISSING-1"])
    with pytest.raises(AgentBundleError, match="require the findings section"):
        create_agent_bundle('{"findings": []}', finding_ids=["ID-1"], sections=("analyzers",))


def _large_results(findings: int = 49, examples: int = 5_000) -> dict:
    return {
        "scan_id": "scan-large",
        "schema_version": "1.0",
        "analyzers": [
            {"name": "inventory", "status": "completed"},
            {"name": "osv_scanner", "status": "partial", "message": "Offline database."},
        ],
        "findings": [
            {
                "id": f"QUALITY-{index:03d}",
                "category": "quality",
                "title": f"Finding {index}",
                "summary": "Many files are affected.",
                "severity": "medium",
                "evidence": [
                    {
                        "kind": "file",
                        "path": f"src/module_{index}/very/long/directory/name/file_{row:05d}.py",
                        "detail": f"complexity {examples - row}",
                    }
                    for row in range(examples)
                ],
            }
            for index in range(1, findings + 1)
        ],
    }


def test_bundle_fits_default_budget_and_records_omitted_examples():
    result = _large_results()
    text = create_agent_bundle(json.dumps(result))
    bundle = json.loads(text)
    assert len(text.encode("utf-8")) <= 400_000
    assert bundle["budget"]["within_budget"] is True
    assert bundle["budget"]["max_bytes"] == 400_000
    kept = bundle["budget"]["examples_per_item"]
    assert 0 < kept <= 20
    assert len(bundle["findings"]) == 49
    for source, finding in zip(result["findings"], bundle["findings"], strict=True):
        assert finding["id"] == source["id"]
        assert finding["severity"] == "medium"
        assert finding["evidence_total"] == 5_000
        assert finding["evidence_omitted"] == 5_000 - kept
        # The worst examples are the first ones, in the order the report shows them.
        assert finding["evidence"] == source["evidence"][:kept]


def test_bundle_reduces_examples_progressively_and_records_each_step():
    text = create_agent_bundle(json.dumps(_large_results(examples=200)), max_bytes=60_000)
    bundle = json.loads(text)
    assert len(text.encode("utf-8")) <= 60_000
    assert bundle["budget"]["max_examples_requested"] == 20
    assert bundle["budget"]["examples_per_item"] < 20
    assert bundle["budget"]["reductions"][0] == (
        "examples per item reduced from 20 to 10 to fit the budget"
    )
    assert all(f["evidence_omitted"] == 200 - len(f["evidence"]) for f in bundle["findings"])


def test_bundle_honours_max_examples_and_reports_when_budget_cannot_be_met():
    small = json.loads(create_agent_bundle(json.dumps(_large_results(3, 50)), max_examples=4))
    assert small["budget"]["examples_per_item"] == 4
    assert small["budget"]["reductions"] == []
    assert [len(f["evidence"]) for f in small["findings"]] == [4, 4, 4]
    assert {f["evidence_omitted"] for f in small["findings"]} == {46}

    impossible = json.loads(
        create_agent_bundle(json.dumps(_large_results(300, 2)), max_bytes=1_000)
    )
    assert impossible["budget"]["within_budget"] is False
    assert impossible["budget"]["examples_per_item"] == 0
    assert "narrow it with --section or --finding-id" in impossible["budget"]["reductions"][-1]
    assert len(impossible["findings"]) == 300


def test_bundle_rejects_invalid_budget_options(results_json):
    with pytest.raises(AgentBundleError, match="max bytes"):
        create_agent_bundle(results_json, max_bytes=10)
    with pytest.raises(AgentBundleError, match="max examples"):
        create_agent_bundle(results_json, max_examples=-1)
    with pytest.raises(AgentBundleError, match="supported sections"):
        create_agent_bundle(results_json, sections=("files",))


def test_explicit_findings_section_keeps_the_earlier_shape(results_json):
    bundle = json.loads(create_agent_bundle(results_json, sections=("findings",)))
    assert bundle["included_sections"] == ["findings"]
    for absent in ("brief", "priorities", "vulnerabilities", "dependencies", "scope", "analyzers"):
        assert absent not in bundle
    assert bundle["full_data"]["paths"] == {
        "findings": ["findings", "findings[] | select(.id == ID) | .evidence"]
    }
    assert bundle["findings"][1] == {
        "id": "DOCS-002",
        "category": "documentation",
        "title": "Missing API docs",
        "summary": "Public interfaces lack documentation.",
        "evidence": [],
        "evidence_total": 0,
        "evidence_omitted": 0,
    }


@pytest.fixture
def rich_results():
    return {
        "scan_id": "scan-rich",
        "files": [{"path": "a.py"}, {"path": "b.py"}],
        "scope": {
            "analysis_profile": "full",
            "exclude_patterns": ["vendor/**"],
            "excluded_output_paths": ["/Users/private/out"],
            "include_hidden": False,
        },
        "analyzers": [
            {"name": "inventory", "status": "completed"},
            {"name": "package_license_lookup", "status": "skipped", "message": "Offline."},
        ],
        "findings": [],
        "insights": {
            "brief": {
                "version": "1.0",
                "overall": {"grade": "C", "label": "Fair"},
                "risks": [{"title": "Risk", "detail": "Owner ops@example.com"}],
                "actions": [
                    {
                        "rank": 1,
                        "title": "Fix",
                        "examples": [{"path": f"f{n}.py"} for n in range(30)],
                    }
                ],
                "unmeasured": [{"area": "tests", "reason": "No coverage report."}],
            }
        },
        "priority_assessments": [
            {
                "metric_id": "quality.complexity",
                "title": "Complexity",
                "kind": "product",
                "level": 3,
                "summary": "Some complex code.",
                "action": "Split functions.",
                "criteria": [{"level": 1, "criterion": "long text"}],
                "examples": [
                    {
                        "path": "/home/private/repo/x.py",
                        "line": 3,
                        "detail": "by DEV-0123456789ABCDEF",
                    }
                ],
            },
            {
                "metric_id": "security.advisories",
                "title": "Advisories",
                "kind": "product",
                "level": 1,
                "summary": "Critical advisory.",
                "action": "Upgrade.",
                "examples": [],
            },
            {"metric_id": "tests.coverage", "title": "Coverage", "level": None, "examples": []},
        ],
        "vulnerabilities": [
            {
                "advisory_id": "GHSA-aaaa",
                "ecosystem": "npm",
                "package": "left",
                "version": "1.0.0",
                "severity": "HIGH",
                "fixed_versions": ["1.0.1"],
                "source_path": "C:\\Users\\private\\package-lock.json",
                "cve_ids": ["CVE-2026-0001"],
                "summary": "Bad",
            },
            {
                "advisory_id": "GHSA-bbbb",
                "ecosystem": "npm",
                "package": "left",
                "version": "1.0.0",
                "severity": "CRITICAL",
                "fixed_versions": ["1.2.0"],
                "source_path": "package-lock.json",
                "origin": "vendored",
            },
            {
                "advisory_id": "GHSA-cccc",
                "ecosystem": "pypi",
                "package": "right",
                "version": "2.0",
                "severity": "LOW",
                "fixed_versions": [],
                "source_path": "requirements.txt",
            },
        ],
        "dependencies": [
            {"ecosystem": "npm", "name": "left", "version": "1.0.0", "version_kind": "resolved"},
            {"ecosystem": "npm", "name": "other", "version": "3.0.0", "version_kind": "resolved"},
            {"ecosystem": "pypi", "name": "right", "version": "2.0", "version_kind": "declared"},
        ],
        "declared_package_licenses": [
            {"ecosystem": "npm", "package": "left", "license": "MIT", "source_path": "p.json"}
        ],
        "package_licenses": [
            {
                "ecosystem": "pypi",
                "package": "right",
                "version": "2.0",
                "licenses": ["MIT", "Apache-2.0"],
                "violations": ["Apache-2.0"],
            }
        ],
    }


def test_bundle_new_sections_summarize_without_listing_every_row(rich_results):
    bundle = json.loads(create_agent_bundle(json.dumps(rich_results), max_examples=5))
    assert bundle["brief"]["available"] is True
    assert bundle["brief"]["overall"]["grade"] == "C"
    assert len(bundle["brief"]["actions"][0]["examples"]) == 5
    assert bundle["brief"]["actions"][0]["examples_omitted"] == 25

    assert [p["metric_id"] for p in bundle["priorities"]] == [
        "security.advisories",
        "quality.complexity",
        "tests.coverage",
    ]
    assert bundle["priorities"][0]["level_label"] == "Must fix"
    assert bundle["priorities"][2]["level_label"] == "Needs evidence"
    assert "criteria" not in bundle["priorities"][1]
    assert bundle["priorities"][1]["examples_total"] == 1

    vulnerabilities = bundle["vulnerabilities"]
    assert vulnerabilities["advisory_matches"] == 3
    assert vulnerabilities["packages_affected"] == 2
    assert vulnerabilities["by_severity"] == {"CRITICAL": 1, "HIGH": 1, "LOW": 1}
    first, second = vulnerabilities["groups"]
    assert (first["package"], first["highest_severity"], first["advisory_count"]) == (
        "left",
        "CRITICAL",
        2,
    )
    assert first["fixed_versions"] == ["1.0.1", "1.2.0"]
    assert first["origin"] == "vendored"
    assert [a["advisory_id"] for a in first["advisories"]] == ["GHSA-bbbb", "GHSA-aaaa"]
    assert "origin" not in second

    dependencies = bundle["dependencies"]
    assert dependencies["records"] == 3
    assert dependencies["by_ecosystem"] == {"npm": 2, "pypi": 1}
    assert dependencies["licenses"]["packages_with_license_evidence"] == 2
    assert dependencies["licenses"]["packages_without_license_evidence"] == 1
    assert dependencies["licenses"]["allowlist_violations"] == 1
    assert dependencies["licenses"]["online_lookup_status"] == "skipped"
    assert dependencies["licenses"]["top_licenses"][0] == {"license": "MIT", "records": 2}

    scope = bundle["scope"]
    assert scope["scope"]["exclude_patterns"] == ["vendor/**"]
    assert scope["analyzer_status_counts"] == {"completed": 1, "skipped": 1}
    assert scope["coverage_gaps"] == [
        {"name": "package_license_lookup", "status": "skipped", "message": "Offline."}
    ]
    assert scope["files_inventoried"] == 2
    assert bundle["full_data"]["paths"]["brief"] == ["insights.brief"]
    assert bundle["full_data"]["paths"]["vulnerabilities"] == [
        "vulnerabilities",
        "dependency_usage",
    ]


def test_bundle_redacts_new_sections(rich_results):
    text = create_agent_bundle(json.dumps(rich_results))
    for private in (
        "ops@example.com",
        "/Users/private",
        "/home/private",
        "C:\\\\Users",
        "DEV-0123456789ABCDEF",
    ):
        assert private not in text
    bundle = json.loads(text)
    assert bundle["scope"]["scope"]["excluded_output_paths"] == ["[absolute path redacted]"]
    assert "[developer ID redacted]" in json.dumps(bundle["priorities"])
    kept = json.loads(create_agent_bundle(json.dumps(rich_results), include_developer_ids=True))
    assert "DEV-0123456789ABCDEF" in json.dumps(kept["priorities"])


def test_bundle_marks_missing_brief_and_tolerates_absent_sections(results_json):
    bundle = json.loads(create_agent_bundle(results_json))
    assert bundle["brief"]["available"] is False
    assert bundle["priorities"] == []
    assert bundle["vulnerabilities"]["groups"] == []
    assert bundle["vulnerabilities"]["origin_recorded"] is False
    assert bundle["dependencies"]["licenses"]["coverage_share"] is None
