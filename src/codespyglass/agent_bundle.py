"""Create a selective, redacted bundle for optional agent interpretation."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from codespyglass.legacy_names import LEGACY_RESULTS_VERSION_KEY, results_version

BUNDLE_VERSION = "1.0"
_EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_DEV_ID = re.compile(r"\bDEV-[A-Fa-f0-9]{16}\b")
_WINDOWS_PATH = re.compile(r"(?i)\b[A-Z]:[\\/][^\s,;]+")
_POSIX_PATH = re.compile(r"(?<![\w:])/(?!/)[^\s,;]+")


class AgentBundleError(ValueError):
    """Raised when a source result file cannot satisfy the bundle contract."""


def redact_agent_text(value: str, include_developer_ids: bool = False) -> str:
    value = _EMAIL.sub("[email redacted]", value)
    value = _WINDOWS_PATH.sub("[absolute path redacted]", value)
    value = _POSIX_PATH.sub("[absolute path redacted]", value)
    if not include_developer_ids:
        value = _DEV_ID.sub("[developer ID redacted]", value)
    return value


def _is_absolute(value: str) -> bool:
    return PurePosixPath(value).is_absolute() or PureWindowsPath(value).is_absolute()


def _redact(value: Any, include_developer_ids: bool, key: str | None = None) -> Any:
    if isinstance(value, str):
        if key in {"path", "root_label"} and _is_absolute(value):
            return "[absolute path redacted]"
        return redact_agent_text(value, include_developer_ids)
    if isinstance(value, list):
        return [_redact(item, include_developer_ids) for item in value]
    if isinstance(value, dict):
        return {
            name: _redact(item, include_developer_ids, name)
            for name, item in value.items()
            if not (name == "path" and isinstance(item, str) and _is_absolute(item))
        }
    return value


def create_agent_bundle(
    source: str,
    finding_ids: Iterable[str] = (),
    sections: Iterable[str] = ("findings",),
    include_developer_ids: bool = False,
) -> str:
    """Return a versioned bundle with selected sections and conservative redaction."""
    try:
        result = json.loads(source)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise AgentBundleError("input is not valid UTF-8 JSON") from exc
    if not isinstance(result, dict) or not isinstance(result.get("findings"), list):
        raise AgentBundleError("input must be a CodeSpyglass results.json object")
    selected_sections = tuple(dict.fromkeys(sections))
    if not selected_sections or any(
        section not in {"findings", "analyzers"} for section in selected_sections
    ):
        raise AgentBundleError("select one or more supported sections: findings, analyzers")

    findings_by_id: dict[str, dict[str, Any]] = {}
    for finding in result["findings"]:
        if isinstance(finding, dict) and isinstance(finding.get("id"), str):
            findings_by_id[finding["id"]] = finding
    requested_ids = tuple(dict.fromkeys(finding_ids))
    if requested_ids and "findings" not in selected_sections:
        raise AgentBundleError("finding IDs require the findings section")
    missing_ids = [identifier for identifier in requested_ids if identifier not in findings_by_id]
    if missing_ids:
        raise AgentBundleError(f"unknown finding ID: {missing_ids[0]}")

    bundle: dict[str, Any] = {
        "bundle_version": BUNDLE_VERSION,
        "source": {
            key: result[key]
            for key in ("scan_id", "schema_version", "started_at", "finished_at")
            if key in result
        },
        "included_sections": list(selected_sections),
    }
    # Results saved before the rename carry the same value as ``codescan_version``.
    if "codespyglass_version" in result or LEGACY_RESULTS_VERSION_KEY in result:
        bundle["source"]["codespyglass_version"] = results_version(result)
    bundle |= {
        "redactions": {
            "absolute_paths": True,
            "emails": True,
            "developer_ids": not include_developer_ids,
        },
    }
    if "findings" in selected_sections:
        selected_findings = (
            [findings_by_id[identifier] for identifier in requested_ids]
            if requested_ids
            else list(findings_by_id.values())
        )
        bundle["findings"] = _redact(selected_findings, include_developer_ids)
    if "analyzers" in selected_sections:
        analyzers = result.get("analyzers", [])
        if not isinstance(analyzers, list):
            raise AgentBundleError("analyzers section must be a list")
        bundle["analyzers"] = _redact(analyzers, include_developer_ids)
    return json.dumps(bundle, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
