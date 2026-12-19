import json

import pytest

from codespyglass.agent_bundle import create_agent_bundle
from codespyglass.agent_commentary import AgentCommentaryError, create_agent_commentary


@pytest.fixture
def bundle_source():
    results = {
        "scan_id": "scan-123",
        "schema_version": "1.0",
        "findings": [
            {"id": "QUALITY-001", "title": "Complexity", "summary": "Review function."},
            {"id": "DOCS-002", "title": "Docs", "summary": "Review docs."},
        ],
    }
    return create_agent_bundle(json.dumps(results))


def test_commentary_records_attribution_review_state_and_valid_references(bundle_source):
    artifact = json.loads(
        create_agent_commentary(
            bundle_source,
            "## Summary\nThe function merits review [QUALITY-001].\n",
            assistant="Codex",
            model="gpt-test",
            prompt_version="1.0",
            created_at="2026-11-12T12:00:00-05:00",
            review_status="reviewed",
            reviewer="Reviewer A",
            reviewed_at="2026-11-12T18:00:00Z",
        )
    )
    assert artifact["artifact_version"] == "1.0"
    assert artifact["source"] == {"scan_id": "scan-123", "bundle_version": "2.0"}
    assert artifact["assistant"] == {"name": "Codex", "model": "gpt-test"}
    assert artifact["created_at"] == "2026-11-12T17:00:00Z"
    assert artifact["referenced_finding_ids"] == ["QUALITY-001"]
    assert artifact["human_review"] == {
        "status": "reviewed",
        "reviewer": "Reviewer A",
        "reviewed_at": "2026-11-12T18:00:00Z",
    }


def test_commentary_redacts_paths_emails_and_developer_ids(bundle_source):
    response = (
        "[QUALITY-001] [CVE-2024-001] /home/private/repo by person@example.com DEV-0123456789ABCDEF"
    )
    artifact = json.loads(
        create_agent_commentary(
            bundle_source,
            response,
            assistant="Gemini",
            prompt_version="1.0",
            created_at="2026-11-12T12:00:00Z",
        )
    )
    text = artifact["commentary_markdown"]
    assert "/home/private/repo" not in text
    assert "person@example.com" not in text
    assert "DEV-0123456789ABCDEF" not in text
    assert "[absolute path redacted]" in text
    assert artifact["redactions"] == {
        "absolute_paths": True,
        "emails": True,
        "developer_ids": True,
    }
    assert artifact["referenced_finding_ids"] == ["QUALITY-001"]


def test_commentary_rejects_unknown_or_uncited_findings(bundle_source):
    with pytest.raises(AgentCommentaryError, match="not in the supplied bundle"):
        create_agent_commentary(
            bundle_source,
            "Review [UNKNOWN-999].",
            assistant="Codex",
            prompt_version="1.0",
        )
    with pytest.raises(AgentCommentaryError, match="must cite bundle findings"):
        create_agent_commentary(
            bundle_source,
            "Review the function.",
            assistant="Codex",
            prompt_version="1.0",
        )


def test_commentary_rejects_invalid_metadata_and_unreviewed_timestamps(bundle_source):
    base = {"assistant": "Codex", "prompt_version": "1.0"}
    with pytest.raises(AgentCommentaryError, match="timezone"):
        create_agent_commentary(
            bundle_source, "[QUALITY-001]", **base, created_at="2026-11-12T12:00:00"
        )
    with pytest.raises(AgentCommentaryError, match="reviewed_at is required"):
        create_agent_commentary(
            bundle_source,
            "[QUALITY-001]",
            **base,
            review_status="reviewed",
        )
    with pytest.raises(AgentCommentaryError, match="valid UTF-8 JSON"):
        create_agent_commentary("bad", "response", **base)


def test_commentary_allows_empty_findings_bundle(bundle_source):
    empty_bundle = create_agent_bundle(
        json.dumps({"scan_id": "empty", "schema_version": "1.0", "findings": []})
    )
    artifact = json.loads(
        create_agent_commentary(
            empty_bundle,
            "No findings were supplied, so no finding-level conclusion is made.",
            assistant="Codex",
            prompt_version="1.0",
        )
    )
    assert artifact["referenced_finding_ids"] == []


def test_commentary_accepts_bundles_written_by_the_previous_version(bundle_source):
    previous = json.loads(bundle_source)
    previous["bundle_version"] = "1.0"
    artifact = json.loads(
        create_agent_commentary(
            json.dumps(previous),
            "Review [QUALITY-001].",
            assistant="Codex",
            prompt_version="1.0",
            created_at="2026-11-12T12:00:00Z",
        )
    )
    assert artifact["source"]["bundle_version"] == "1.0"
    previous["bundle_version"] = "0.9"
    with pytest.raises(AgentCommentaryError, match="supported bundle version"):
        create_agent_commentary(
            json.dumps(previous), "Review [QUALITY-001].", assistant="Codex", prompt_version="1.0"
        )
