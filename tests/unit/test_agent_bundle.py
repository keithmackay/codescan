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


def test_bundle_defaults_to_findings_and_redacts_paths_emails_and_developer_ids(results_json):
    bundle = json.loads(create_agent_bundle(results_json))
    serialized = json.dumps(bundle)
    assert bundle["bundle_version"] == "1.0"
    assert bundle["included_sections"] == ["findings"]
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
