"""Reviewed public overlays cannot accidentally publish arbitrary structured data."""

from __future__ import annotations

import copy
import json

import pytest

from codespyglass.remediation import apply_remediation_review, build_remediation_plan
from codespyglass.renderers.remediation import render_remediation_report


@pytest.fixture
def plan():
    result = build_remediation_plan(
        {
            "scan_id": "review-boundary",
            "root_label": "Example",
            "vulnerabilities": [
                {
                    "advisory_id": "GHSA-example",
                    "package": "example",
                    "version": "1.0.0",
                    "source_path": "apps/web/package-lock.json",
                    "severity": "CRITICAL",
                }
            ],
        }
    )
    assert result is not None
    return result


def _review(plan, **fields):
    return {
        "scan_id": plan["scan_id"],
        "findings": [{"id": plan["findings"][0]["id"], **fields}],
    }


def test_nested_public_shapes_drop_unknown_fields_from_json_and_html(plan):
    identity = plan["findings"][0]["id"]
    private = {"raw_secret": "SYNTHETIC_PRIVATE_SENTINEL"}
    review = _review(
        plan,
        title="Reviewed example",
        source_evidence=[
            {"path": "apps/web/package.json", "line": 2, "description": "Owner.", **private}
        ],
        projects=[{"id": "web", "name": "Web", "path": "apps/web", **private}],
        references=[{"title": "Publisher", "url": "https://example.com/advisory", **private}],
        **private,
    )
    review.update(
        {
            "project_actions": [
                {
                    "project": "Web",
                    "priority": "next",
                    "summary": "Update the owning dependency.",
                    "actions": ["Update the lockfile."],
                    "validation": ["Run approved checks."],
                    "finding_ids": [identity],
                    **private,
                }
            ],
            **private,
        }
    )
    original = copy.deepcopy(plan)
    result = apply_remediation_review(plan, review)
    assert "SYNTHETIC_PRIVATE_SENTINEL" not in json.dumps(result)
    assert "SYNTHETIC_PRIVATE_SENTINEL" not in render_remediation_report(result)
    assert plan == original
    assert result["findings"][0]["evidence"] == original["findings"][0]["evidence"]
    assert result["findings"][0]["original_severity"] == "CRITICAL"
    assert result["findings"][0]["source_evidence"] == [
        {"path": "apps/web/package.json", "line": 2, "description": "Owner."}
    ]


@pytest.mark.parametrize(
    "fields",
    [
        {"title": {"raw_secret": "SYNTHETIC_PRIVATE_SENTINEL"}},
        {"rationale": ["Wrong shape"]},
        {"confidence": True},
        {"verified_fix": {"version": "2.0.0"}},
        {"actions": "Not a list"},
        {"actions": [{"raw_secret": "SYNTHETIC_PRIVATE_SENTINEL"}]},
        {"validation": [None]},
        {"source_evidence": ["Not an object"]},
        {"source_evidence": [{"path": ["package.json"]}]},
        {"source_evidence": [{"path": "package.json", "line": True}]},
        {"source_evidence": [{"path": "package.json", "line": 0}]},
        {"source_evidence": [{"path": "package.json", "description": {"raw": "data"}}]},
        {"projects": "Not a list"},
        {"projects": [{"id": "web", "name": {}, "path": "apps/web"}]},
        {"references": [{"url": {"token": "SYNTHETIC_PRIVATE_SENTINEL"}}]},
        {"priority": "urgent"},
        {"disposition": ["conditional_exposure"]},
        {"related_ids": ["unknown-finding"]},
    ],
)
def test_invalid_known_finding_values_raise_fixed_error_without_changing_plan(plan, fields):
    original = copy.deepcopy(plan)
    with pytest.raises(ValueError, match="^Review contains an invalid public field$"):
        apply_remediation_review(plan, _review(plan, **fields))
    assert plan == original


@pytest.mark.parametrize(
    "fields",
    [
        {"findings": None},
        {"findings": [None]},
        {"review_summary": {"secret": "SYNTHETIC_PRIVATE_SENTINEL"}},
        {"review_method": ["Not prose"]},
        {"reviewed_at": "2026-12-03"},
        {"reviewed_at": "not a date"},
        {"project_actions": [None]},
        {"project_actions": [{"project": "Web", "priority": "urgent"}]},
        {"project_actions": [{"project": "Web", "actions": [{"raw": "data"}]}]},
        {"project_actions": [{"project": "Web", "finding_ids": ["unknown-finding"]}]},
    ],
)
def test_invalid_top_level_and_project_action_values_are_rejected(plan, fields):
    with pytest.raises(ValueError, match="^Review contains an invalid public field$"):
        apply_remediation_review(plan, _review(plan) | fields)


@pytest.mark.parametrize(
    "path",
    [
        "/private/source.py",
        "../source.py",
        "apps/../source.py",
        "C:/source.py",
        "C:\\source.py",
        "\\\\server\\source.py",
        "https://example.com/source.py",
        "apps\x00/source.py",
    ],
)
@pytest.mark.parametrize("field", ["source_evidence", "projects"])
def test_public_paths_must_stay_relative_and_cannot_contain_traversal(plan, path, field):
    value = {"path": path}
    if field == "projects":
        value.update(id="web", name="Web")
    with pytest.raises(ValueError, match="^Review contains an invalid public field$"):
        apply_remediation_review(plan, _review(plan, **{field: [value]}))


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "http://example.com/advisory",
        "https://user:token@example.com/advisory",
        "https://example.com/advisory?token=SYNTHETIC_PRIVATE_SENTINEL",
        "https://example.com/advisory#SYNTHETIC_PRIVATE_SENTINEL",
        "https://example.com:8443/advisory",
    ],
)
def test_unsafe_or_token_bearing_reference_links_are_dropped(plan, url):
    result = apply_remediation_review(plan, _review(plan, references=[{"url": url}]))
    assert result["findings"][0]["references"] == []
    assert "SYNTHETIC_PRIVATE_SENTINEL" not in json.dumps(result)


def test_review_accepts_root_project_optional_line_and_explicit_manual_text(plan):
    review = _review(
        plan,
        projects=[{"id": "root", "name": "Shared", "path": "."}],
        source_evidence=[{"path": "package.json", "line": None}],
        verified_fix=None,
        references=[{"url": "https://example.com:443/advisory"}],
        rationale="Publication-reviewed text remains the caller's responsibility.",
    )
    review["reviewed_at"] = "2026-12-03T22:00:00Z"
    result = apply_remediation_review(plan, review)
    assert result["reviewed_at"] == review["reviewed_at"]
    assert result["findings"][0]["projects"][0]["path"] == "."
    assert result["findings"][0]["source_evidence"][0]["line"] is None
    assert "Publication-reviewed text" in render_remediation_report(result)


def test_repeated_related_ids_are_rejected(plan):
    identity = plan["findings"][0]["id"]
    with pytest.raises(ValueError, match="^Review contains an invalid public field$"):
        apply_remediation_review(plan, _review(plan, related_ids=[identity, identity]))
