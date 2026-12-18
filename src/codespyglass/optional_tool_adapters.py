"""Whitelisted, snippet-free adapters for reviewed static native analyzers."""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

MAX_FINDINGS = 10_000
_RULE = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")
_BANDIT_TITLES = {
    "B101": "Use of assert requires review in production code.",
    "B102": "Dynamic exec usage requires security review.",
    "B105": "Possible hardcoded password requires review.",
    "B106": "Possible password argument requires review.",
    "B107": "Possible password default requires review.",
    "B301": "Pickle deserialization requires review of input trust.",
    "B307": "Dynamic eval usage requires security review.",
    "B501": "TLS certificate verification configuration requires review.",
    "B602": "Shell execution requires review of input handling.",
    "B608": "SQL query construction requires injection review.",
}
_RUFF_TITLES = {
    "F401": "Unused import.",
    "F403": "Wildcard import limits static name analysis.",
    "F405": "Name may originate from a wildcard import.",
    "F811": "Redefinition of an unused name.",
    "F821": "Undefined name.",
    "F822": "Undefined export.",
    "F823": "Local variable referenced before assignment.",
    "F841": "Local variable assigned but unused.",
    "E402": "Import is not at the top of the module.",
    "E701": "Multiple statements appear on one line.",
    "E702": "Multiple statements are separated by semicolons.",
    "E711": "Comparison with None requires review.",
    "E712": "Comparison with a Boolean literal requires review.",
    "invalid-syntax": "Python syntax could not be parsed.",
}


def _count(value: object) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("Analyzer output contains an invalid count")
    return value


def _location(value: object, snapshot: Path, files: set[str]) -> str | None:
    if not isinstance(value, str) or len(value) > 4096 or any(ord(c) < 32 for c in value):
        return None
    path = Path(value)
    if path.is_absolute():
        try:
            relative = path.relative_to(snapshot).as_posix()
        except ValueError:
            return None
    else:
        relative = value.replace("\\", "/")
        while relative.startswith("./"):
            relative = relative[2:]
    if PurePosixPath(relative).is_absolute() or ".." in PurePosixPath(relative).parts:
        return None
    return relative if relative in files else None


def _url(value: object, host: str, prefix: str) -> str | None:
    if not isinstance(value, str) or len(value) > 1000:
        return None
    try:
        parsed = urlsplit(value)
        if parsed.scheme == "https" and parsed.netloc == host and parsed.path.startswith(prefix):
            return "https://" + host + parsed.path
    except ValueError:
        pass
    return None


def normalize_tool_output(
    tool: str, content: str, snapshot: Path, files: set[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Retain positions/rules/counts only; never retain raw tool messages/snippets."""
    payload = json.loads(content)
    findings: list[dict[str, Any]] = []
    metrics: list[dict[str, Any]] = []
    omitted = 0
    if tool == "scc":
        if not isinstance(payload, list):
            raise ValueError("scc output must be an array")
        fields = {
            "Count": "Files",
            "Code": "Code lines",
            "Comment": "Comment lines",
            "Blank": "Blank lines",
            "Lines": "Physical lines",
        }
        if any(not isinstance(row, dict) or not fields.keys() <= row.keys() for row in payload):
            raise ValueError("scc output contains incomplete language rows")
        for field, label in fields.items():
            total = sum(_count(row[field]) for row in payload)
            metrics.append(
                {
                    "name": label,
                    "value": total,
                    "unit": "files" if field == "Count" else "lines",
                    "basis": "scc definitions over the materialized eligible snapshot; independent of CodeSpyglass LOC.",
                }
            )
        if any(not isinstance(row, dict) for row in payload):
            raise ValueError("scc output contains invalid language rows")
        return findings, metrics, omitted
    if tool == "bandit":
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise ValueError("Bandit output has an unsupported shape")
        rows = payload["results"]
        omitted += len(payload.get("errors", [])) if isinstance(payload.get("errors"), list) else 0
    else:
        if not isinstance(payload, list):
            raise ValueError("Analyzer output must be an array")
        rows = payload
    for row in rows:
        severity: Any
        if len(findings) >= MAX_FINDINGS:
            omitted += 1
            continue
        if not isinstance(row, dict):
            omitted += 1
            continue
        if tool == "ruff":
            rule, path, line = (
                row.get("code"),
                row.get("filename"),
                (row.get("location") or {}).get("row")
                if isinstance(row.get("location"), dict)
                else None,
            )
            severity = "not_supplied"
            title = _RUFF_TITLES.get(
                str(rule), "Python lint diagnostic; review the identified rule and location."
            )
            link = _url(row.get("url"), "docs.astral.sh", "/ruff/rules/")
            if rule == "invalid-syntax":
                omitted += 1
        elif tool == "bandit":
            rule, path, line = row.get("test_id"), row.get("filename"), row.get("line_number")
            severity = (
                row.get("issue_severity")
                if row.get("issue_severity") in {"LOW", "MEDIUM", "HIGH"}
                else "not_supplied"
            )
            title = _BANDIT_TITLES.get(
                str(rule), "Python security pattern; review the identified rule and location."
            )
            link = _url(row.get("more_info"), "bandit.readthedocs.io", "/")
        elif tool == "gitleaks":
            rule, path, line = row.get("RuleID"), row.get("File"), row.get("StartLine")
            severity, title = (
                "not_supplied",
                "Potential embedded secret; confirm exposure and rotate if necessary.",
            )
            link = "https://github.com/gitleaks/gitleaks"
        elif tool == "hadolint":
            rule, path, line = row.get("code"), row.get("file"), row.get("line")
            severity = (
                row.get("level")
                if row.get("level") in {"error", "warning", "info", "style"}
                else "not_supplied"
            )
            title = "Dockerfile best-practice diagnostic; review the identified rule and location."
            link = None
            if isinstance(rule, str) and re.fullmatch(r"DL[0-9]{4}", rule):
                link = "https://github.com/hadolint/hadolint/wiki/" + rule
            elif isinstance(rule, str) and re.fullmatch(r"SC[0-9]{4}", rule):
                link = "https://www.shellcheck.net/wiki/" + rule
        else:
            raise ValueError("No reviewed adapter exists for this analyzer")
        relative = _location(path, snapshot, files)
        if (
            not isinstance(rule, str)
            or not _RULE.fullmatch(rule)
            or relative is None
            or type(line) is not int
            or not 1 <= line <= 10_000_000
        ):
            omitted += 1
            continue
        findings.append(
            {
                "rule_id": rule,
                "severity": severity,
                "message": title,
                "path": relative,
                "line": line,
                "rule_url": link,
            }
        )
    return findings, metrics, omitted
