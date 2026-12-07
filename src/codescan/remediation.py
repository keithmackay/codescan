"""Evidence-linked action plans; exposure is unknown until explicitly reviewed."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from copy import deepcopy
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

CONTRACT_VERSION = "1.0"
PRIORITIES = {
    "now": "Act now",
    "next": "Fix next",
    "scheduled": "Schedule",
    "none": "No fix indicated",
}
DISPOSITIONS = {
    "needs_review": "Needs review",
    "likely_exposed": "Likely exposure",
    "conditional_exposure": "Exposure depends on use",
    "likely_false_positive": "Likely false match",
    "duplicate": "Repeated copy",
}


def _identity(kind: str, evidence: Mapping[str, Any]) -> str:
    value = json.dumps([kind, evidence], sort_keys=True, ensure_ascii=True)
    return kind + "-" + hashlib.sha256(value.encode()).hexdigest()[:16]


def _project(path: str, projects: list[dict[str, Any]]) -> dict[str, str]:
    matches = [
        item
        for item in projects
        if isinstance(item.get("path"), str)
        and item["path"] != "."
        and (path == item["path"] or path.startswith(item["path"] + "/"))
    ]
    item = max(matches, key=lambda item: len(item["path"]), default={})
    return {
        "id": str(item.get("id", "root")),
        "name": str(item.get("name", "Shared / root files")),
        "path": str(item.get("path", ".")),
    }


def _safe_url(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2000 or any(ord(c) < 33 for c in value):
        return None
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme == "https"
            and parsed.hostname
            and not parsed.username
            and not parsed.password
            and not parsed.query
            and not parsed.fragment
            and parsed.port in (None, 443)
        ):
            return value
    except ValueError:
        pass
    return None


_INVALID_REVIEW = "Review contains an invalid public field"


def _review_text(value: object, *, nonempty: bool = False) -> str:
    if not isinstance(value, str) or (nonempty and not value.strip()):
        raise ValueError(_INVALID_REVIEW)
    return value


def _review_path(value: object) -> str:
    path = _review_text(value, nonempty=True)
    if (
        "\\" in path
        or ":" in path
        or any(ord(char) < 32 or 127 <= ord(char) < 160 for char in path)
        or PurePosixPath(path).is_absolute()
        or any(part in {"", ".."} for part in path.split("/"))
    ):
        raise ValueError(_INVALID_REVIEW)
    return path


def _review_objects(value: object) -> list[Mapping[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(item, Mapping) for item in value):
        raise ValueError(_INVALID_REVIEW)
    return value


def _review_strings(value: object, *, ids: set[str] | None = None) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(_INVALID_REVIEW)  # noqa: TRY004 - public review schema error
    values = [_review_text(item) for item in value]
    if ids is not None and (len(set(values)) != len(values) or any(v not in ids for v in values)):
        raise ValueError(_INVALID_REVIEW)
    return values


def _review_choice(value: object, choices: Mapping[str, str]) -> str:
    result = _review_text(value)
    if result not in choices:
        raise ValueError(_INVALID_REVIEW)
    return result


def _review_references(value: object) -> list[dict[str, str]]:
    result = []
    for item in _review_objects(value):
        title = _review_text(item.get("title", "Reference"))
        url = _review_text(item.get("url"))
        if safe := _safe_url(url):
            result.append({"title": title, "url": safe})
    return result


def _review_evidence(value: object) -> list[dict[str, Any]]:
    result = []
    for item in _review_objects(value):
        evidence: dict[str, Any] = {
            "path": _review_path(item.get("path")),
            "description": _review_text(item.get("description", "Evidence location.")),
        }
        if "line" in item:
            line = item["line"]
            if line is not None and (type(line) is not int or line < 1):
                raise ValueError(_INVALID_REVIEW)
            evidence["line"] = line
        result.append(evidence)
    return result


def _review_projects(value: object) -> list[dict[str, str]]:
    return [
        {
            "id": _review_text(item.get("id"), nonempty=True),
            "name": _review_text(item.get("name"), nonempty=True),
            "path": _review_path(item.get("path")),
        }
        for item in _review_objects(value)
    ]


def _review_timestamp(value: object) -> str | None:
    if value is None:
        return None
    result = _review_text(value, nonempty=True)
    try:
        parsed = datetime.fromisoformat(result)
    except ValueError:
        raise ValueError(_INVALID_REVIEW) from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(_INVALID_REVIEW)
    return result


def _review_update(item: Mapping[str, Any], ids: set[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key in ("title", "confidence", "rationale", "review_group"):
        if key in item:
            result[key] = _review_text(item[key])
    for key in ("actions", "validation"):
        if key in item:
            result[key] = _review_strings(item[key])
    if "verified_fix" in item:
        result["verified_fix"] = (
            None if item["verified_fix"] is None else _review_text(item["verified_fix"])
        )
    if "priority" in item:
        result["priority"] = _review_choice(item["priority"], PRIORITIES)
    if "disposition" in item:
        result["disposition"] = _review_choice(item["disposition"], DISPOSITIONS)
    if "source_evidence" in item:
        result["source_evidence"] = _review_evidence(item["source_evidence"])
    if "projects" in item:
        result["projects"] = _review_projects(item["projects"])
    if "related_ids" in item:
        result["related_ids"] = _review_strings(item["related_ids"], ids=ids)
    if "references" in item:
        result["references"] = _review_references(item["references"])
    return result


def _review_project_actions(value: object, ids: set[str]) -> list[dict[str, Any]]:
    return [
        {
            "project": _review_text(item.get("project"), nonempty=True),
            "priority": _review_choice(item.get("priority", "next"), PRIORITIES),
            "summary": _review_text(item.get("summary", "")),
            "actions": _review_strings(item.get("actions", [])),
            "validation": _review_strings(item.get("validation", [])),
            "finding_ids": _review_strings(item.get("finding_ids", []), ids=ids),
        }
        for item in _review_objects(value)
    ]


def build_remediation_plan(payload: Mapping[str, Any]) -> dict[str, Any] | None:
    """Create a conservative default plan only when critical advisory matches exist."""
    critical = [
        row
        for row in payload.get("vulnerabilities", [])
        if str(row.get("severity", "")).upper() == "CRITICAL"
    ]
    if not critical:
        return None
    projects = (payload.get("project_structure") or {}).get("projects", [])
    findings: list[dict[str, Any]] = []
    for row in critical:
        evidence = {
            key: row.get(key) for key in ("advisory_id", "package", "version", "source_path")
        }
        path = str(row.get("source_path") or "")
        references = [
            {"title": value.get("id", "CVE overview"), "url": value["url"]}
            for value in row.get("cve_overviews", [])
            if _safe_url(value.get("url"))
        ]
        if url := _safe_url(row.get("advisory_url")):
            references.append({"title": row["advisory_id"], "url": url})
        findings.append(
            {
                "id": _identity("advisory", evidence),
                "kind": "advisory",
                "evidence": evidence,
                "match_count": 1,
                "projects": [_project(path, projects)],
                "title": f"Review {row.get('package')} {row.get('version')}",
                "priority": "next",
                "disposition": "needs_review",
                "confidence": "unreviewed",
                "original_severity": "CRITICAL",
                "cve_ids": row.get("cve_ids", []),
                "rationale": "The scanner matched a critical advisory. Whether the affected feature is used or deployed has not been checked.",
                "source_evidence": [
                    {"path": path, "description": "Dependency file reported by the scanner."}
                ],
                "reported_fixed_versions": row.get("fixed_versions", []),
                "verified_fix": None,
                "references": references,
                "actions": [
                    "Confirm which app uses this dependency and whether it is used in production, development or tests.",
                    "Check the publisher's affected-version and exposure conditions. Choose a supported patched version of the correct package; a newer major release may require migration.",
                    "Update the owning dependency and regenerate the relevant lockfile together.",
                ],
                "validation": [
                    "Run the affected app's checks in an approved development environment and rescan the updated lockfile."
                ],
            }
        )
    candidates: dict[str, dict[str, Any]] = {}
    candidate_count = 0
    for run in payload.get("external_tool_runs", []):
        if run.get("tool_id") != "gitleaks":
            continue
        for row in run.get("findings", []):
            evidence = {key: row.get(key) for key in ("rule_id", "path", "line")}
            key = _identity("credential", evidence)
            candidate_count += 1
            if key in candidates:
                candidates[key]["match_count"] += 1
                continue
            path = str(row.get("path") or "")
            candidates[key] = {
                "id": key,
                "kind": "credential",
                "evidence": evidence,
                "match_count": 1,
                "projects": [_project(path, projects)],
                "title": "Review a possible exposed credential",
                "priority": "now",
                "disposition": "needs_review",
                "confidence": "unreviewed",
                "original_severity": row.get("severity", "not_supplied"),
                "cve_ids": [],
                "rationale": "A secret pattern matched. The value is deliberately absent from this report; validity, copies and placeholders need private review.",
                "source_evidence": [
                    {
                        "path": path,
                        "line": row.get("line"),
                        "description": "Scanner location; no credential value is included.",
                    }
                ],
                "reported_fixed_versions": [],
                "verified_fix": None,
                "references": [],
                "actions": [
                    "Privately check whether this is a credential or a harmless example.",
                    "If genuine, revoke or rotate it before removing it from source and generated files. Check access logs and use managed secret storage.",
                ],
                "validation": [
                    "Confirm old credentials are revoked without recording their values in the report, then rescan source and generated copies."
                ],
            }
    findings.extend(candidates.values())
    return {
        "contract_version": CONTRACT_VERSION,
        "scan_id": payload.get("scan_id"),
        "root_label": payload.get("root_label"),
        "created_at": payload.get("finished_at"),
        "review_status": "needs_review",
        "reviewed_at": None,
        "review_method": "Automatic evidence grouping; exposure and false matches require review.",
        "summary": {
            "critical_advisory_matches": len(critical),
            "credential_candidates": candidate_count,
        },
        "findings": sorted(findings, key=lambda item: (item["kind"], item["id"])),
        "project_actions": [],
        "limitations": [
            "A critical severity is the publisher/scanner rating, not proof of production exposure.",
            "Development-only and repeated matches are not automatically false positives.",
            "Reported patch versions can cover multiple packages or branches; verify the publisher's guidance before upgrading.",
            "Credential validity and deployed configuration are not tested by CodeScan.",
        ],
    }


def apply_remediation_review(plan: Mapping[str, Any], review: Mapping[str, Any]) -> dict[str, Any]:
    """Attach explicit analyst conclusions without changing or hiding scan evidence.

    Free text must already be reviewed for publication; this is not secret detection.
    Typed public fields and nested allowlists prevent accidental structured data
    such as identity maps, raw output or source snippets from being copied.
    """
    if not isinstance(review, Mapping):
        raise ValueError(_INVALID_REVIEW)  # noqa: TRY004 - public review schema error
    if not isinstance(review.get("scan_id"), str) or review.get("scan_id") != plan.get("scan_id"):
        raise ValueError("Review must identify the same scan")
    ids = {item["id"] for item in plan["findings"]}
    updates: dict[str, dict[str, Any]] = {}
    reviewed: set[str] = set()
    for item in _review_objects(review.get("findings", [])):
        identity = item.get("id")
        if not isinstance(identity, str) or identity not in ids or identity in reviewed:
            raise ValueError("Review contains an unknown or repeated evidence ID")
        updates[identity] = _review_update(item, ids)
        reviewed.add(identity)
    reviewed_at = _review_timestamp(review.get("reviewed_at"))
    review_summary = _review_text(review.get("review_summary", ""))
    review_method = _review_text(review.get("review_method", "Review method not recorded."))
    project_actions = _review_project_actions(review.get("project_actions", []), ids)

    # Validate the complete overlay before applying any of it. Original scanner
    # evidence, IDs, severity and record counts are not review-editable fields.
    result = deepcopy(dict(plan))
    for item in result["findings"]:
        item.update(updates.get(item["id"], {}))
    result["reviewed_at"] = reviewed_at
    result["review_summary"] = review_summary
    result["review_method"] = review_method
    conclusions = {
        item["id"]
        for item in result["findings"]
        if item["id"] in reviewed
        and reviewed_at is not None
        and item["disposition"] != "needs_review"
        and item["confidence"] not in {"", "unreviewed"}
    }
    result["review_status"] = (
        "reviewed" if conclusions == ids else "partly_reviewed" if conclusions else "needs_review"
    )
    result["summary"]["reviewed_findings"] = len(conclusions)
    result["project_actions"] = project_actions
    return result
