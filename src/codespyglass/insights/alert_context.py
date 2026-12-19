"""The configuration that explains why hosted security alerts are still open.

Three read-only views beside the alert counts of the advanced-security group:

- code-scanning enforcement on the default branch: whether a required status check or a
  ruleset `code_scanning` rule makes analysis results a merge requirement, whether
  administrators can bypass classic protection, and the default setup's state;
- Dependabot automation: whether security updates are on, whether the checkout carries a
  version-update configuration (`.github/dependabot.yml`, read as data, never executed),
  which manifest directories it covers, and how many open alerts lie outside it;
- open-alert age: the oldest and median age per source and severity.

Every block is either read (`status: completed`) or `unavailable` with the reason; a value
the token could not read is never guessed.
"""

from __future__ import annotations

import fnmatch
import posixpath
import re
import statistics
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from importlib import import_module
from pathlib import Path
from typing import Any

from codespyglass.insights.security_alerts import (
    DEPENDABOT_LABEL,
    SECRET_LABEL,
    code_scanning_label,
)

DIRECTORY_CAP = 10  # uncovered manifest directories listed by name
CONFIG_DIRECTORY_CAP = 20  # configured update directories listed by name
CONFIG_BYTES = 256 * 1024
CONFIG_FILES = (".github/dependabot.yml", ".github/dependabot.yaml")
# A required check whose name reads as a code-scanning analysis (names are not stored).
_ANALYSIS_CHECK = re.compile(
    r"codeql|code[\s_-]?scanning|\banaly[sz]e\b|\bsast\b|semgrep", re.IGNORECASE
)
# Dependabot alert ecosystems and the configuration ecosystems that update them.
_ECOSYSTEMS = {
    "npm": {"npm", "yarn", "pnpm", "bun"},
    "pip": {"pip", "pipenv", "poetry", "uv"},
    "rubygems": {"bundler"},
    "go": {"gomod"},
    "rust": {"cargo"},
    "erlang": {"mix"},
    "actions": {"github-actions"},
    "maven": {"maven", "gradle"},
}
_SEVERITY_ORDER = ("critical", "high", "medium", "low", "unknown", "secret")


def unavailable(reason: str) -> dict[str, Any]:
    return {"status": "unavailable", "reason": reason}


def _read(block: Mapping[str, Any] | None) -> bool:
    return isinstance(block, Mapping) and block.get("status") == "completed"


# --- code-scanning enforcement ------------------------------------------------------------


def _check_names(checks: object) -> list[str]:
    """Context names from a classic or ruleset required-status-checks block."""
    if not isinstance(checks, Mapping):
        return []
    names = [str(name) for name in checks.get("contexts") or [] if isinstance(name, str)]
    for row in checks.get("checks") or checks.get("required_status_checks") or []:
        if isinstance(row, Mapping) and isinstance(row.get("context"), str):
            names.append(row["context"])
    return names


def required_check_block(
    branch: Mapping[str, Any] | None, protection: Mapping[str, Any] | None, reason: str | None
) -> dict[str, Any]:
    """Whether a classic required status check names a code-scanning analysis.

    `protection` is the admin-only protection object; without it the branch object's own
    protection summary is used. `reason` explains why neither could be read.
    """
    if branch is None and protection is None:
        return unavailable(reason or "The default branch could not be read.")
    summary = (branch or {}).get("protection")
    if protection is not None:
        names = _check_names(protection.get("required_status_checks"))
    elif (branch or {}).get("protected") is not True:
        names = []
    elif isinstance(summary, Mapping):
        names = _check_names(summary.get("required_status_checks"))
    else:
        return unavailable(reason or "The branch's required status checks were not returned.")
    analysis = sum(1 for name in names if _ANALYSIS_CHECK.search(name))
    return {"status": "completed", "required": analysis > 0, "analysis_checks": analysis,
            "required_checks": len(names)}  # fmt: skip


def ruleset_block(rows: Sequence[Mapping[str, Any]] | None, reason: str | None) -> dict[str, Any]:
    """Active ruleset rules: a `code_scanning` rule (tools and thresholds) or an analysis check."""
    if rows is None:
        return unavailable(reason or "The default branch's ruleset rules could not be read.")
    tools: list[dict[str, Any]] = []
    analysis = 0
    for rule in rows:
        raw = rule.get("parameters")
        parameters: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}
        if rule.get("type") == "code_scanning":
            for tool in parameters.get("code_scanning_tools") or []:
                if isinstance(tool, Mapping):
                    tools.append(
                        {key: str(tool[key])[:60] if isinstance(tool.get(key), str) else None
                         for key in ("tool", "security_alerts_threshold", "alerts_threshold")}
                    )  # fmt: skip
        elif rule.get("type") == "required_status_checks":
            names = _check_names({"checks": parameters.get("required_status_checks")})
            analysis += sum(1 for name in names if _ANALYSIS_CHECK.search(name))
    return {"status": "completed", "code_scanning_rule": bool(tools), "tools": tools,
            "analysis_checks": analysis, "required": bool(tools) or analysis > 0}  # fmt: skip


def admin_block(
    protected: bool | None, protection: Mapping[str, Any] | None, reason: str | None
) -> dict[str, Any]:
    """Whether administrators are held to classic protection (ruleset bypass lists not read)."""
    if protected is False:
        return {"status": "not_applicable", "reason": "The default branch has no classic "
                "branch protection; ruleset bypass lists are not read."}  # fmt: skip
    if protection is None:
        return unavailable(reason or "Classic branch protection could not be read.")
    block = protection.get("enforce_admins")
    enforced = isinstance(block, Mapping) and block.get("enabled") is True
    return {"status": "completed", "admins_enforced": enforced, "admins_can_bypass": not enforced}


def setup_block(
    payload: Mapping[str, Any] | None, reason: str | None, code_scanning: str
) -> dict[str, Any]:
    """Default setup's state, query suite, schedule and languages; advanced setup otherwise."""
    if payload is None:
        return unavailable(reason or "The code-scanning default setup could not be read.")
    configured = payload.get("state") == "configured"
    kind = "default" if configured else "advanced" if code_scanning == "enabled" else "none"
    languages = payload.get("languages")
    return {
        "status": "completed",
        "type": kind,
        "query_suite": _enum(payload.get("query_suite")) if configured else None,
        "schedule": _enum(payload.get("schedule")) if configured else None,
        "languages": sorted({_enum(item) or "" for item in languages} - {""})
        if configured and isinstance(languages, list)
        else [],
    }


def _enum(value: object) -> str | None:
    return value.strip()[:40] or None if isinstance(value, str) else None


def enforcement(
    status_check: dict[str, Any], ruleset: dict[str, Any], admins: dict[str, Any],
    setup: dict[str, Any],
) -> dict[str, Any]:  # fmt: skip
    """The four blocks and `required`: True, False, or None when it cannot be told."""
    required: bool | None
    if status_check.get("required") or ruleset.get("required"):
        required = True
    elif _read(status_check) and _read(ruleset):
        required = False
    else:
        required = None
    return {"required": required, "required_status_check": status_check, "ruleset": ruleset,
            "admin_bypass": admins, "setup": setup}  # fmt: skip


# --- Dependabot automation ----------------------------------------------------------------


def security_updates_block(
    payload: Mapping[str, Any] | None, reason: str | None, setting: str
) -> dict[str, Any]:
    """`GET /automated-security-fixes`; the repository settings answer when it cannot."""
    if payload is not None and isinstance(payload.get("enabled"), bool):
        paused = payload.get("paused")
        return {"status": "completed", "enabled": payload["enabled"],
                "paused": paused if isinstance(paused, bool) else None, "source": "api"}  # fmt: skip
    if setting in {"enabled", "not_enabled"}:
        return {"status": "completed", "enabled": setting == "enabled", "paused": None,
                "source": "settings"}  # fmt: skip
    return unavailable(reason or "Dependabot security updates could not be read.")


def _directories(entry: Mapping[str, Any]) -> list[str]:
    raw = entry.get("directories")
    values = raw if isinstance(raw, list) else [entry.get("directory")]
    return [_norm_dir(value) for value in values if isinstance(value, str) and value.strip()]


def _norm_dir(value: str) -> str:
    text = "/" + value.strip().replace("\\", "/").strip("/")
    return posixpath.normpath(text) if text != "/" else "/"


def read_config(checkout: Path | None) -> dict[str, Any]:
    """The checkout's Dependabot version-update configuration, parsed as data only."""
    if checkout is None:
        return unavailable("The scanned checkout is not available to read.")
    found = next((checkout / name for name in CONFIG_FILES if (checkout / name).is_file()), None)
    if found is None:
        return {"status": "completed", "configured": False, "entries": 0, "updates": [],
                "directories": [], "ecosystems": []}  # fmt: skip
    yaml = import_module("yaml")
    try:
        if found.stat().st_size > CONFIG_BYTES:
            return unavailable(f"{found.name} is larger than {CONFIG_BYTES // 1024} KiB.")
        document = yaml.safe_load(found.read_text(encoding="utf-8", errors="replace"))
    except (OSError, yaml.YAMLError):
        return unavailable(f"{found.name} could not be parsed as YAML.")
    return parse_config(document)


def parse_config(document: object) -> dict[str, Any]:
    """Update entries reduced to (ecosystem, directories)."""
    rows = document.get("updates") if isinstance(document, Mapping) else None
    if not isinstance(rows, list):
        return unavailable("The Dependabot configuration has no readable `updates` list.")
    updates = [
        {"ecosystem": str(row.get("package-ecosystem") or "").strip()[:40].casefold(),
         "directories": _directories(row)}
        for row in rows if isinstance(row, Mapping)
    ]  # fmt: skip
    directories = sorted({item for update in updates for item in update["directories"]})
    return {
        "status": "completed",
        "configured": bool(updates),
        "entries": len(updates),
        "updates": updates,
        "directories": directories[:CONFIG_DIRECTORY_CAP],
        "directories_total": len(directories),
        "ecosystems": sorted({update["ecosystem"] for update in updates if update["ecosystem"]}),
    }


def _ecosystem_matches(alert: str | None, configured: str) -> bool:
    if not alert or not configured:
        return True
    alert = alert.casefold()
    return configured == alert or configured in _ECOSYSTEMS.get(alert, set())


def _dir_matches(pattern: str, directory: str) -> bool:
    if pattern == directory:
        return True
    if any(char in pattern for char in "*?["):
        return fnmatch.fnmatchcase(directory, pattern) or (
            pattern.endswith("/**") and directory == pattern[:-3]
        )
    return False


def is_covered(record: Mapping[str, Any], updates: Sequence[Mapping[str, Any]]) -> bool:
    """An update entry of a matching ecosystem names the manifest's directory."""
    path = record.get("path")
    directory = _norm_dir(posixpath.dirname(path)) if isinstance(path, str) else None
    if directory is None:
        return False
    return any(
        _ecosystem_matches(record.get("ecosystem"), str(update.get("ecosystem") or ""))
        and any(_dir_matches(pattern, directory) for pattern in update.get("directories") or [])
        for update in updates
    )


def coverage_block(
    config: Mapping[str, Any], records: Sequence[Mapping[str, Any]] | None
) -> dict[str, Any]:
    """Open Dependabot alerts in manifests no update entry covers, by directory."""
    if records is None:
        return unavailable("Open Dependabot alerts were not read.")
    if not _read(config):
        return unavailable(str(config.get("reason") or "No configuration was read."))
    updates = config.get("updates") or []
    uncovered = [record for record in records if not is_covered(record, updates)]
    by_dir = Counter(
        _norm_dir(posixpath.dirname(record["path"]))
        if isinstance(record.get("path"), str)
        else "(unknown)"
        for record in uncovered
    )
    ordered = sorted(by_dir.items(), key=lambda item: (-item[1], item[0]))
    return {
        "status": "completed",
        "open": len(records),
        "covered": len(records) - len(uncovered),
        "uncovered": len(uncovered),
        "uncovered_by_directory": dict(ordered[:DIRECTORY_CAP]),
        "uncovered_directories_total": len(by_dir),
    }


_BUMP = re.compile(r"\b(?:bump|update|upgrade)\s+(\S+)\s+(?:from|to|requirement)", re.IGNORECASE)


def pull_request_block(
    pulls: Sequence[Mapping[str, Any]] | None, more: bool, reason: str | None,
    records: Sequence[Mapping[str, Any]] | None,
) -> dict[str, Any]:  # fmt: skip
    """Open Dependabot pull requests, and open alerts whose package one of them bumps.

    Matched by package name in the pull request's title or head branch; titles and branch
    names are read in memory only.
    """
    if pulls is None:
        return unavailable(reason or "Open pull requests could not be read.")
    bots = [pull for pull in pulls if _is_dependabot(pull)]
    names: set[str] = set()
    for pull in bots:
        title = str(pull.get("title") or "")
        names.update(match.casefold() for match in _BUMP.findall(title))
        head = pull.get("head")
        ref = head.get("ref") if isinstance(head, Mapping) else None
        if isinstance(ref, str):
            names.update(part.casefold() for part in re.split(r"[/]", ref) if part)
    matched = None
    if records is not None:
        matched = sum(1 for record in records if _bumped(record.get("package"), names))
    return {"status": "completed", "open": len(bots), "alerts_with_pull_request": matched,
            "sampled": more, "basis": "matched by package name"}  # fmt: skip


def _is_dependabot(pull: Mapping[str, Any]) -> bool:
    user = pull.get("user")
    login = user.get("login") if isinstance(user, Mapping) else None
    return isinstance(login, str) and login.casefold() in {"dependabot[bot]", "dependabot"}


def _bumped(package: object, names: set[str]) -> bool:
    if not isinstance(package, str) or not package:
        return False
    name = package.casefold()
    return name in names or any(part.startswith(name + "-") for part in names)


# --- alert age ----------------------------------------------------------------------------


def _source_key(record: Mapping[str, Any]) -> tuple[str, str]:
    return str(record.get("source")), str(record.get("tool") or "")


def _label(source: str, tool: str) -> str:
    if source == "dependabot":
        return DEPENDABOT_LABEL
    if source == "secret_scanning":
        return SECRET_LABEL
    return code_scanning_label(tool or None)


def age_block(records: Iterable[Mapping[str, Any]], complete: bool) -> dict[str, Any]:
    """Oldest and median open-alert age in days, per source (code scanning per tool) and severity."""
    groups: dict[tuple[str, str], dict[str, list[float]]] = {}
    for record in records:
        age = record.get("age_days")
        if not isinstance(age, (int, float)):
            continue
        severities = groups.setdefault(_source_key(record), {})
        severities.setdefault(str(record.get("severity") or "unknown"), []).append(float(age))
    rows = []
    for (source, tool), severities in sorted(groups.items()):
        rows.append(
            {
                "source": source,
                "tool": tool or None,
                "label": _label(source, tool),
                "by_severity": {
                    name: _age_stats(severities[name])
                    for name in _SEVERITY_ORDER
                    if name in severities
                },
            }
        )
    return {"status": "completed" if complete else "partial", "by_source": rows}


def _age_stats(ages: Sequence[float]) -> dict[str, Any]:
    return {"open": len(ages), "oldest_days": round(max(ages), 1),
            "median_days": round(statistics.median(ages), 1)}  # fmt: skip


# --- brief wording ------------------------------------------------------------------------


def enforcement_text(block: Mapping[str, Any] | None, code_scanning: object) -> str | None:
    """Whether code-scanning results are a merge requirement, in one clause."""
    if not isinstance(block, Mapping) or code_scanning != "enabled":
        return None
    setup = block.get("setup") or {}
    runs = (
        "Code scanning runs on every push and pull request to the default branch"
        if setup.get("type") == "default"
        else "Code scanning runs"
    )
    required = block.get("required")
    if required is None:
        return f"{runs}; whether a branch rule requires its results is not readable with this token"
    if not required:
        return f"{runs}, but no branch rule requires its results"
    admins = block.get("admin_bypass") or {}
    ruleset = (block.get("ruleset") or {}).get("required")
    text = "A branch rule requires code-scanning results before merging"
    if admins.get("admins_can_bypass") and not ruleset:
        text += ", but administrators can bypass it"
    return text


def dependabot_text(block: Mapping[str, Any] | None, dependabot: object) -> str | None:
    """Dependabot security updates, version updates and alert coverage, in one sentence."""
    if not isinstance(block, Mapping) or dependabot != "enabled":
        return None
    parts = []
    updates = block.get("security_updates") or {}
    if _read(updates):
        state = "enabled" if updates.get("enabled") else "disabled"
        parts.append(f"Dependabot security updates are {state}"
                     + (" but paused" if updates.get("paused") else ""))  # fmt: skip
    config = block.get("version_updates") or {}
    if _read(config) and not config.get("configured"):
        parts.append("no Dependabot version-update configuration is present")
    coverage = block.get("coverage") or {}
    if _read(coverage) and coverage.get("open"):
        uncovered, total = int(coverage.get("uncovered") or 0), int(coverage["open"])
        if uncovered * 2 > total:
            parts.append(
                f"most open Dependabot alerts ({uncovered} of {total}) are in manifests no "
                "update configuration covers"
            )
        elif uncovered:
            parts.append(f"{uncovered} of {total} open Dependabot alerts are in manifests no "
                         "update configuration covers")  # fmt: skip
    if not parts:
        return None
    text = "; ".join(parts)
    return text[0].upper() + text[1:]


def age_text(block: Mapping[str, Any] | None) -> str | None:
    """'Open critical and high alert age: Dependabot ... high oldest 400 days, median 120'."""
    if not isinstance(block, Mapping):
        return None
    parts = []
    for row in block.get("by_source") or []:
        stats = [
            f"{name} oldest {_n(row['by_severity'][name]['oldest_days'])} days, median "
            f"{_n(row['by_severity'][name]['median_days'])}"
            for name in ("critical", "high", "secret")
            if name in (row.get("by_severity") or {})
        ]
        if stats:
            parts.append(f"{row.get('label')} {', '.join(stats)}")
    return "Open critical, high and secret alert age: " + "; ".join(parts) if parts else None


def _n(value: float) -> str:
    return f"{value:g}"


def context_sentences(context: Mapping[str, Any] | None, features: Mapping[str, Any]) -> list[str]:
    """The clauses that connect enforcement, automation and age to the open alerts."""
    if not isinstance(context, Mapping):
        return []
    found = [
        enforcement_text(context.get("code_scanning_enforcement"), features.get("code_scanning")),
        dependabot_text(context.get("dependabot_automation"), features.get("dependabot_alerts")),
        age_text(context.get("alert_age")),
    ]
    return [text for text in found if text]
