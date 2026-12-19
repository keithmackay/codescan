"""Hosted security alerts reported per source: Dependabot, each code-scanning tool, secrets.

GitHub's alert lists come from different scanners with different meanings: a Dependabot
alert is a known advisory on a dependency, a code-scanning alert is a static-analysis
candidate from one tool (CodeQL or another), and a secret-scanning alert is a credential
pattern with no severity. Their counts are never merged into one sentence that names one
tool; a combined figure, where one is kept, is labelled as a combined total.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

SEVERITIES = ("critical", "high", "medium", "low")
DEPENDABOT_LABEL = "Dependabot (dependencies)"
SECRET_LABEL = "secret scanning"

_SOURCE_ORDER = {"dependabot": 0, "code_scanning": 1, "secret_scanning": 2}
_HOW = {
    "dependabot": "for {label}, merge the Dependabot security updates or upgrade the "
    "vulnerable dependency",
    "code_scanning": "for {label}, fix the flagged code or dismiss false positives with a reason",
    "secret_scanning": "for {label}, revoke and rotate the exposed secrets",
}


def code_scanning_label(tool: str | None) -> str:
    return f"code scanning ({tool})" if tool else "code scanning"


def tool_name(row: Mapping[str, Any]) -> str | None:
    """The code-scanning tool's display name (CodeQL or another), bounded and stripped."""
    tool = row.get("tool")
    name = tool.get("name") if isinstance(tool, dict) else None
    text = str(name).strip()[:60] if isinstance(name, str) else ""
    return text or None


def source_entries(
    tools: Mapping[str, Mapping[str, Any]], per_tool: Mapping[str, Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """One entry per enabled source; code scanning is split by tool name.

    `tools` holds each scanner's summary ("dependabot", "code_scanning", "secret_scanning");
    `per_tool` holds code scanning's summary per tool name.
    """
    entries: list[dict[str, Any]] = []
    dependabot = tools.get("dependabot") or {}
    if dependabot.get("status") == "enabled":
        entries.append(
            {
                "source": "dependabot",
                "label": DEPENDABOT_LABEL,
                "open": dependabot.get("open", 0),
                "open_by_severity": dict(dependabot.get("open_by_severity") or {}),
                "oldest_open_high_days": dependabot.get("oldest_open_high_days"),
            }
        )
    code = tools.get("code_scanning") or {}
    if code.get("status") == "enabled":
        if per_tool:
            for name in sorted(per_tool):
                entry = per_tool[name]
                entries.append(
                    {
                        "source": "code_scanning",
                        "tool": name,
                        "label": code_scanning_label(name),
                        "open": entry.get("open", 0),
                        "open_by_severity": dict(entry.get("open_by_severity") or {}),
                        "oldest_open_high_days": entry.get("oldest_open_high_days"),
                    }
                )
        else:
            entries.append(
                {
                    "source": "code_scanning",
                    "tool": None,
                    "label": code_scanning_label(None),
                    "open": code.get("open", 0),
                    "open_by_severity": dict(code.get("open_by_severity") or {}),
                    "oldest_open_high_days": code.get("oldest_open_high_days"),
                }
            )
    secrets = tools.get("secret_scanning") or {}
    if secrets.get("status") == "enabled":
        entries.append(
            {
                "source": "secret_scanning",
                "label": SECRET_LABEL,
                "open": secrets.get("open", 0),
                "oldest_open_days": secrets.get("oldest_open_high_days"),
            }
        )
    return entries


def high_count(entry: Mapping[str, Any]) -> int:
    """Critical plus high alerts of a source; every open secret-scanning alert counts."""
    if entry.get("source") == "secret_scanning":
        return int(entry.get("open") or 0)
    severity = entry.get("open_by_severity") or {}
    return int(severity.get("critical", 0)) + int(severity.get("high", 0))


def merge_sources(groups: Iterable[Sequence[Mapping[str, Any]]]) -> list[dict[str, Any]]:
    """Add the same source (and code-scanning tool) across repositories; never across sources."""
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for entries in groups:
        for entry in entries:
            if not isinstance(entry, Mapping) or not isinstance(entry.get("source"), str):
                continue
            key = (entry["source"], str(entry.get("tool") or ""))
            start = {
                "source": entry["source"],
                "tool": entry.get("tool"),
                "label": entry.get("label") or entry["source"],
                "open": 0,
                "open_by_severity": Counter(),
            }
            into = merged.setdefault(key, start)
            into["open"] += int(entry.get("open") or 0)
            into["open_by_severity"].update(entry.get("open_by_severity") or {})
            for age_key in ("oldest_open_high_days", "oldest_open_days"):
                age = entry.get(age_key)
                if isinstance(age, (int, float)):
                    into[age_key] = max(float(age), float(into.get(age_key) or 0.0))
    rows = []
    for (source, tool), entry in sorted(
        merged.items(), key=lambda item: (_SOURCE_ORDER.get(item[0][0], 9), item[0][1])
    ):
        entry["open_by_severity"] = {
            name: entry["open_by_severity"][name]
            for name in (*SEVERITIES, "unknown")
            if entry["open_by_severity"].get(name)
        }
        if source == "secret_scanning":
            entry.pop("open_by_severity")
        rows.append(entry)
    return rows


def severity_text(severity: Mapping[str, Any]) -> str:
    """'2 critical, 146 high, 105 medium' (zero critical and high are always said)."""
    parts = [f"{int(severity.get('critical', 0))} critical", f"{int(severity.get('high', 0))} high"]
    parts += [f"{int(severity[name])} {name}" for name in ("medium", "low", "unknown")
              if severity.get(name)]  # fmt: skip
    return ", ".join(parts)


def describe_source(entry: Mapping[str, Any]) -> str:
    """'code scanning (CodeQL) 253 open: 2 critical, 146 high, 105 medium'."""
    label = str(entry.get("label") or entry.get("source"))
    count = int(entry.get("open") or 0)
    if entry.get("source") == "secret_scanning":
        return f"{label} {count} open"
    return f"{label} {count} open: {severity_text(entry.get('open_by_severity') or {})}"


def describe_sources(entries: Sequence[Mapping[str, Any]]) -> str:
    return "; ".join(describe_source(entry) for entry in entries)


def high_sources(entries: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Sources with critical, high or secret alerts, the most such alerts first."""
    found = [entry for entry in entries if high_count(entry) > 0]
    return sorted(found, key=lambda entry: (-high_count(entry), _SOURCE_ORDER.get(
        str(entry.get("source")), 9), str(entry.get("tool") or "")))  # fmt: skip


def _join(labels: Sequence[str]) -> str:
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]


def action_title(entries: Sequence[Mapping[str, Any]]) -> str:
    """'Resolve open code scanning (CodeQL) alerts', naming the sources of the high alerts."""
    sources = high_sources(entries)
    if not sources:
        return "Resolve open security alerts"
    labels = [str(entry.get("label")) for entry in sources]
    if len(labels) == 1:
        return f"Resolve open {labels[0]} alerts"
    return f"Resolve open security alerts from {_join(labels)}"


def alert_how(entries: Sequence[Mapping[str, Any]]) -> str:
    """Triage advice for the sources the critical, high and secret alerts come from."""
    sources = high_sources(entries)
    if not sources:
        return "Triage open alerts by severity, and dismiss false positives with a reason."
    counts = ", ".join(f"{high_count(entry)} in {entry.get('label')}" for entry in sources)
    steps = "; ".join(
        _HOW[str(entry["source"])].format(label=entry.get("label"))
        for entry in sources
        if entry.get("source") in _HOW
    )
    return (
        f"The critical, high and secret alerts come from: {counts}. Start with the largest source: "
        f"{steps}."
    )
