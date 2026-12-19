"""Create attributed, separately stored agent commentary artifacts."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from codespyglass.agent_bundle import SUPPORTED_BUNDLE_VERSIONS, redact_agent_text

COMMENTARY_VERSION = "1.0"
_FINDING_CITATION = re.compile(r"\[(?!CVE-\d{4}-)([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d{3})\]")


class AgentCommentaryError(ValueError):
    """Raised when commentary metadata or finding references are invalid."""


def _timestamp(value: str | None) -> str:
    if value is None:
        parsed = datetime.now(UTC)
    else:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise AgentCommentaryError("timestamp must be ISO 8601 with a timezone") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise AgentCommentaryError("timestamp must be ISO 8601 with a timezone")
        parsed = parsed.astimezone(UTC)
    return parsed.isoformat().replace("+00:00", "Z")


def create_agent_commentary(
    bundle_source: str,
    response: str,
    *,
    assistant: str,
    model: str = "unknown",
    prompt_version: str,
    created_at: str | None = None,
    review_status: str = "not_reviewed",
    reviewer: str | None = None,
    reviewed_at: str | None = None,
) -> str:
    """Validate references and return a redacted, attributed JSON artifact."""
    try:
        bundle: Any = json.loads(bundle_source)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise AgentCommentaryError("input is not valid UTF-8 JSON") from exc
    if not isinstance(bundle, dict) or not isinstance(bundle.get("source"), dict):
        raise AgentCommentaryError("input must be a CodeSpyglass agent bundle")
    if bundle.get("bundle_version") not in SUPPORTED_BUNDLE_VERSIONS:
        raise AgentCommentaryError("agent bundle has no supported bundle version")
    if not isinstance(response, str) or not response.strip():
        raise AgentCommentaryError("commentary response must not be empty")
    if not assistant.strip() or not prompt_version.strip():
        raise AgentCommentaryError("assistant and prompt version are required")
    if review_status not in {"not_reviewed", "reviewed", "rejected"}:
        raise AgentCommentaryError("review status must be not_reviewed, reviewed, or rejected")

    findings = bundle.get("findings", [])
    if not isinstance(findings, list):
        raise AgentCommentaryError("bundle findings must be a list")
    available_ids = {
        finding["id"]
        for finding in findings
        if isinstance(finding, dict) and isinstance(finding.get("id"), str)
    }
    references = list(dict.fromkeys(_FINDING_CITATION.findall(response)))
    invalid = [identifier for identifier in references if identifier not in available_ids]
    if invalid:
        raise AgentCommentaryError(f"finding reference is not in the supplied bundle: {invalid[0]}")
    if available_ids and not references:
        raise AgentCommentaryError("commentary must cite bundle findings as [FINDING-ID]")

    created_timestamp = _timestamp(created_at)
    reviewed_timestamp = _timestamp(reviewed_at) if reviewed_at else None
    if review_status != "not_reviewed" and reviewed_timestamp is None:
        raise AgentCommentaryError("reviewed_at is required for reviewed or rejected commentary")

    artifact = {
        "artifact_version": COMMENTARY_VERSION,
        "source": {
            "scan_id": bundle["source"].get("scan_id"),
            "bundle_version": bundle["bundle_version"],
        },
        "assistant": {"name": assistant.strip(), "model": model.strip() or "unknown"},
        "prompt_version": prompt_version.strip(),
        "created_at": created_timestamp,
        "referenced_finding_ids": references,
        "human_review": {
            "status": review_status,
            "reviewer": reviewer.strip() if reviewer and reviewer.strip() else None,
            "reviewed_at": reviewed_timestamp,
        },
        "redactions": {"absolute_paths": True, "emails": True, "developer_ids": True},
        "commentary_markdown": redact_agent_text(response),
    }
    return json.dumps(artifact, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
