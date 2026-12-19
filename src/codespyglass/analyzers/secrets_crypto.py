"""Combine the secret and cryptography reviews into report-ready, privacy-safe evidence.

The result holds rule IDs, relative paths, line numbers, categories, confidence, flags and,
for secrets, a short fingerprint keyed by a random per-scan salt that is discarded. No
matched value, fragment or source line is kept.
"""

from __future__ import annotations

import os
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from codespyglass.analyzers.crypto_review import (
    CATEGORIES,
    CryptoMatch,
    CryptoResult,
    CryptoRules,
    crypto_file_type,
    crypto_rules,
    scan_crypto,
)
from codespyglass.analyzers.inventory import FileInventory
from codespyglass.analyzers.review_rules import MAX_FILE_BYTES, MAX_LINE_CHARS
from codespyglass.analyzers.secret_scan import (
    DEFAULT_HISTORY_COMMITS,
    HistoryResult,
    SecretMatch,
    SecretRules,
    WorkingTreeResult,
    scan_history,
    scan_working_tree,
    secret_rules,
)
from codespyglass.discovery import IGNORED_DIRECTORIES, is_excluded_path
from codespyglass.models import AnalyzerState, AnalyzerStatus, Evidence, Finding

CONTRACT_VERSION = "1.0"
MAX_SECRET_ROWS = 500
MAX_CRYPTO_ROWS = 1_000
MAX_KEY_MATERIAL_ROWS = 200
MAX_EVIDENCE_PER_FINDING = 50
ANALYZER_NAMES = ("secret_scan", "secret_history", "crypto_review")
_SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
REMEDIATION = {
    "live": (
        "Treat it as exposed: revoke or rotate the credential, remove it from the code, purge it "
        "from Git history (for example with git filter-repo) and load it from a secrets manager."
    ),
    "history": (
        "The value is no longer in the working tree but stays exposed in history: rotate it, "
        "then purge the history and force-update every clone and fork you control."
    ),
    "placeholder": (
        "Confirm privately that this is a test or placeholder value; keep real values out of "
        "source control and examples."
    ),
}
_HISTORY_MESSAGES = {
    "completed": (
        "Scanned the lines added in every non-merge commit reachable from HEAD ({scanned} "
        "commit(s) added or changed files)."
    ),
    "no_commits": "The repository has no commits, so there is no history to scan.",
    "limit_reached": (
        "History partly scanned: the most recent {scanned} of {available} non-merge commits "
        "(limit {limit}). Older commits were not checked; raise --secret-history-commits to "
        "scan more."
    ),
    "shallow": (
        "History partly scanned: this is a shallow clone, so only {scanned} locally available "
        "commit(s) were checked."
    ),
    "partial_clone": (
        "History not scanned: this is a partial clone and missing objects would need a network "
        "fetch, which CodeSpyglass does not make."
    ),
    "not_repository": "History not scanned: the scan root is not a Git repository.",
    "disabled": "History not scanned: disabled with --secret-history-commits 0.",
    "not_requested": "Not requested for this scan.",
    "timed_out": ("History partly scanned: the time limit was reached after {scanned} commit(s)."),
    "output_limit": (
        "History partly scanned: the output limit was reached after {scanned} commit(s)."
    ),
    "failed": "History not scanned: Git history could not be read.",
}
_SECRET_LIMITATIONS = [
    (
        "A match shows a known format or a secret-like assignment, not that a credential is valid, "
        "live or exploitable. Validity is never tested and no network request is made."
    ),
    (
        "Values are never recorded. Each row carries a 12-character fingerprint keyed by a random "
        "per-scan salt that is not stored, so it groups repeats within this report only."
    ),
    (
        "Test, example and placeholder markings are path and value heuristics; review them privately "
        "before dismissing a row."
    ),
    (
        f"Files larger than {MAX_FILE_BYTES // (1024 * 1024)} MiB and binary files are not read; lines "
        f"longer than {MAX_LINE_CHARS:,} characters are skipped."
    ),
    (
        "Only the scan root's Git history is checked; nested repositories, other branches, stashes "
        "and hosted forks are not."
    ),
]
_CRYPTO_LIMITATIONS = [
    (
        "Rules match recognized API names, literals and settings line by line. Data flow, runtime "
        "configuration, library defaults and whether the use protects sensitive data are not "
        "established."
    ),
    "Quantum-vulnerable public-key use is a migration-planning item, not a weakness today.",
    (
        "Python MD5/SHA-1 and Requests/urllib3 TLS-verification rules, and the C#, Go, Java, Kotlin "
        "and Scala weak-hash rules, stay in the source-security results and are referenced here "
        "rather than counted twice."
    ),
]


@dataclass
class SecretsCryptoReview:
    section: dict[str, Any]
    findings: list[Finding]
    analyzers: list[AnalyzerStatus]


def unavailable_review(status: AnalyzerState, reason: str) -> SecretsCryptoReview:
    """A skipped or failed review: explicit state, never an empty 'none found' result."""
    return SecretsCryptoReview(
        section={
            "contract_version": CONTRACT_VERSION,
            "status": status,
            "reason": reason,
            "secrets": None,
            "cryptography": None,
        },
        findings=[],
        analyzers=[AnalyzerStatus(name, status, reason) for name in ANALYZER_NAMES],
    )


def _history_message(result: HistoryResult) -> str:
    return _HISTORY_MESSAGES[result.state].format(
        scanned=result.commits_scanned,
        available=result.commits_available if result.commits_available is not None else "unknown",
        limit=result.commit_limit,
    )


def _path_filter(
    excludes: tuple[str, ...], include_hidden: bool, excluded_relative: tuple[str, ...]
) -> Callable[[str], bool]:
    def allowed(path: str) -> bool:
        parts = PurePosixPath(path).parts
        if any(part in IGNORED_DIRECTORIES or part.endswith(".egg-info") for part in parts[:-1]):
            return False
        if not include_hidden and any(part.startswith(".") for part in parts):
            return False
        if any(
            path == item or path.startswith(item.rstrip("/") + "/") for item in excluded_relative
        ):
            return False
        return not is_excluded_path(path, excludes)

    return allowed


def _secret_sort_key(match: SecretMatch) -> tuple[Any, ...]:
    return (
        not match.live_looking,
        match.confidence != "confirmed_pattern",
        _SEVERITY_RANK.get(match.severity, 9),
        match.source != "working_tree",
        match.path,
        match.line or 0,
        match.rule_id,
    )


def _merge_secret_matches(
    working: WorkingTreeResult, history: HistoryResult
) -> tuple[list[SecretMatch], int]:
    """History rows that repeat a working-tree value (or an earlier commit) are counted once."""
    seen = {
        (match.category, match.fingerprint)
        for match in working.matches
        if match.fingerprint is not None
    }
    merged = list(working.matches)
    repeated = 0
    for match in history.matches:
        if match.fingerprint is not None:
            key = (match.category, match.fingerprint)
            if key in seen:
                repeated += 1
                continue
            seen.add(key)
        merged.append(match)
    return sorted(merged, key=_secret_sort_key), repeated


def _secret_row(match: SecretMatch) -> dict[str, Any]:
    return {
        "rule_id": match.rule_id,
        "title": match.title,
        "category": match.category,
        "confidence": match.confidence,
        "severity": match.severity,
        "path": match.path,
        "line": match.line,
        "source": match.source,
        "commit": match.commit,
        "fingerprint": match.fingerprint,
        "likely_placeholder": match.likely_placeholder,
        "test_or_example": match.test_or_example,
        "live_looking": match.live_looking,
    }


def _secret_detail(match: SecretMatch) -> str:
    where = (
        f"commit {match.commit}, line {match.line}"
        if match.source == "history"
        else (f"line {match.line}" if match.line is not None else "file name")
    )
    flags = [
        "confirmed pattern" if match.confidence == "confirmed_pattern" else "heuristic",
        "live-looking" if match.live_looking else "test, example or placeholder",
    ]
    if match.fingerprint:
        flags.append(f"fingerprint {match.fingerprint}")
    return f"{where}; " + "; ".join(flags)


def _secret_findings(matches: Sequence[SecretMatch], rules: SecretRules) -> list[Finding]:
    by_rule: dict[str, list[SecretMatch]] = defaultdict(list)
    for match in matches:
        by_rule[match.rule_id].append(match)
    sources = {rule.id: rule.source for rule in rules.rules}
    sources[rules.key_container_rule["id"]] = rules.key_container_rule["source"]
    findings = []
    for rule_id in sorted(by_rule):
        group = by_rule[rule_id]
        live = sum(match.live_looking for match in group)
        history = sum(match.source == "history" for match in group)
        first = group[0]
        findings.append(
            Finding(
                id=rule_id,
                category="secrets",
                title=first.title,
                summary=(
                    f"{len(group)} location(s) matched ({live} live-looking, "
                    f"{len(group) - live} marked test, example or placeholder; {history} only in "
                    "Git history). The value is never recorded."
                ),
                severity=first.severity if live else "low",
                confidence="high" if first.confidence == "confirmed_pattern" else "low",
                evidence=[
                    Evidence(
                        kind="secret_history_match"
                        if match.source == "history"
                        else "secret_match",
                        path=match.path,
                        detail=_secret_detail(match),
                    )
                    for match in group[:MAX_EVIDENCE_PER_FINDING]
                ],
                limitations=[
                    *(
                        [
                            (
                                f"{len(group) - MAX_EVIDENCE_PER_FINDING} further location(s) are in "
                                "results.json (secrets_crypto_review)."
                            )
                        ]
                        if len(group) > MAX_EVIDENCE_PER_FINDING
                        else []
                    ),
                    _SECRET_LIMITATIONS[0],
                    f"Rule reference: {sources.get(rule_id, 'unavailable')}",
                ],
            )
        )
    return findings


def _crypto_row(match: CryptoMatch) -> dict[str, Any]:
    return {
        "rule_id": match.rule_id,
        "category": match.category,
        "algorithm": match.algorithm,
        "severity": match.severity,
        "confidence": match.confidence,
        "path": match.path,
        "line": match.line,
        "file_type": match.file_type,
        "key_bits": match.key_bits,
        "test_or_example": match.test_or_example,
        "likely_placeholder": match.likely_placeholder,
    }


def _crypto_findings(matches: Sequence[CryptoMatch]) -> list[Finding]:
    by_rule: dict[str, list[CryptoMatch]] = defaultdict(list)
    for match in matches:
        if match.category in {"weak", "quantum_vulnerable"}:
            by_rule[match.rule_id].append(match)
    findings = []
    for rule_id in sorted(by_rule):
        group = by_rule[rule_id]
        first = group[0]
        outside_tests = sum(not match.test_or_example for match in group)
        quantum = first.category == "quantum_vulnerable"
        findings.append(
            Finding(
                id=rule_id,
                category="cryptography",
                title=first.title,
                summary=(
                    f"{len(group)} location(s) ({outside_tests} outside test and example paths). "
                    + (
                        "Quantum-vulnerable public-key use to include in a post-quantum migration "
                        "plan; it is not broken today."
                        if quantum
                        else f"Suggested replacement: {first.replacement}"
                    )
                ),
                severity=first.severity if outside_tests else "low",
                confidence="medium" if first.confidence == "pattern" else "low",
                evidence=[
                    Evidence(
                        kind="crypto_match",
                        path=match.path,
                        detail=(
                            f"line {match.line}; {match.algorithm}"
                            + (f"; {match.key_bits}-bit key" if match.key_bits else "")
                            + ("; test or example path" if match.test_or_example else "")
                        ),
                    )
                    for match in group[:MAX_EVIDENCE_PER_FINDING]
                ],
                limitations=[
                    *(
                        [
                            (
                                f"{len(group) - MAX_EVIDENCE_PER_FINDING} further location(s) are in "
                                "results.json (secrets_crypto_review)."
                            )
                        ]
                        if len(group) > MAX_EVIDENCE_PER_FINDING
                        else []
                    ),
                    _CRYPTO_LIMITATIONS[0],
                    f"Rule reference: {first.source}",
                ],
            )
        )
    return findings


def _secrets_section(
    rules: SecretRules,
    working: WorkingTreeResult,
    history: HistoryResult,
    merged: list[SecretMatch],
    repeated: int,
    include_hidden: bool,
) -> dict[str, Any]:
    live = [match for match in merged if match.live_looking]
    by_category = Counter(match.category for match in merged)
    limitations = list(_SECRET_LIMITATIONS)
    if not include_hidden:
        limitations.append(
            "Hidden files and folders (for example .env files or .github workflows) were outside "
            "the scan scope; rerun with --include-hidden to check them."
        )
    return {
        # The key-container filename rule sits beside the line rules in the catalogue.
        "catalogue": {
            **rules.catalogue.summary(len(rules.rules) + 1),
            "rule_count": len(rules.rules) + 1,
        },
        "working_tree": {
            "status": working.status,
            "files_scanned": working.files_scanned,
            "files_skipped_binary": working.skipped_binary,
            "files_skipped_size": len(working.skipped_size),
            "files_unreadable": len(working.unreadable),
            "files_not_reached": working.files_not_reached,
            "lines_skipped_too_long": working.lines_truncated,
            "skipped_paths": sorted([*working.skipped_size, *working.unreadable])[:50],
            "max_file_bytes": MAX_FILE_BYTES,
            "max_line_chars": MAX_LINE_CHARS,
            "include_hidden": include_hidden,
        },
        "history": {
            "state": history.state,
            "status": history.status,
            "message": _history_message(history),
            "commits_scanned": history.commits_scanned,
            "commit_limit": history.commit_limit,
            "commits_available": history.commits_available,
            "lines_skipped_too_long": history.lines_truncated,
            "repeats_of_other_rows": repeated,
        },
        "counts": {
            "total": len(merged),
            "confirmed_pattern": sum(m.confidence == "confirmed_pattern" for m in merged),
            "heuristic": sum(m.confidence == "heuristic" for m in merged),
            "live_looking": len(live),
            "live_looking_confirmed_critical": sum(
                m.confidence == "confirmed_pattern" and m.severity == "critical" for m in live
            ),
            "placeholder_or_test": len(merged) - len(live),
            "working_tree": sum(m.source == "working_tree" for m in merged),
            "history_only": sum(m.source == "history" for m in merged),
            "by_category": dict(sorted(by_category.items())),
        },
        "findings": [_secret_row(match) for match in merged[:MAX_SECRET_ROWS]],
        "findings_truncated": max(len(merged) - MAX_SECRET_ROWS, 0)
        + working.matches_dropped
        + history.matches_dropped,
        "remediation": REMEDIATION,
        "limitations": limitations,
    }


def _crypto_section(
    rules: CryptoRules,
    result: CryptoResult,
    existing_findings: Sequence[Finding],
) -> dict[str, Any]:
    present = set(result.files_by_type)
    applicable = rules.applicable(present)
    category_order = {category: index for index, category in enumerate(CATEGORIES)}
    matches = sorted(
        result.matches,
        key=lambda item: (
            category_order[item.category],
            item.test_or_example,
            _SEVERITY_RANK.get(item.severity, 9),
            item.path,
            item.line,
            item.rule_id,
        ),
    )
    covered = {
        finding_id
        for rule in rules.rules
        for file_type, ids in rule.covered_by.items()
        if file_type in present
        for finding_id in ids
    }
    related = [
        {
            "finding_id": finding.id,
            "title": finding.title,
            "occurrences": len(finding.evidence),
            "counted_in": "security.source_patterns",
        }
        for finding in sorted(existing_findings, key=lambda item: item.id)
        if finding.id in covered
    ]
    quantum_types = sorted(
        {match.file_type for match in matches if match.category == "quantum_vulnerable"}
    )
    matched_rules = {match.rule_id for match in matches}
    counts = Counter(match.category for match in matches)
    return {
        "catalogue": rules.catalogue.summary(len(applicable)),
        "authorities": rules.catalogue.data.get("authorities", []),
        "status": result.status,
        "files_scanned": result.files_scanned,
        "file_types_present": [
            {"id": key, "label": rules.label(key), "files": result.files_by_type[key]}
            for key in sorted(present)
        ],
        "files_skipped_size": len(result.skipped_size),
        "files_unreadable": len(result.unreadable),
        "files_not_reached": result.files_not_reached,
        "lines_skipped_too_long": result.lines_truncated,
        "counts": {
            "weak": counts["weak"],
            "weak_outside_tests": sum(
                m.category == "weak" and not m.test_or_example for m in matches
            ),
            "quantum_vulnerable": counts["quantum_vulnerable"],
            "post_quantum": counts["post_quantum"],
        },
        "inventory": [
            {"algorithm": algorithm, "category": category, **values}
            for (algorithm, category), values in sorted(
                result.inventory.items(),
                key=lambda pair: (category_order[pair[0][1]], pair[0][0].casefold()),
            )
        ],
        "key_material_files": [
            {"path": path, "kind": kind}
            for path, kind in sorted(result.key_material)[:MAX_KEY_MATERIAL_ROWS]
        ],
        "key_material_total": len(result.key_material),
        "rules": {
            rule.id: {
                "title": rule.title,
                "category": rule.category,
                "algorithm": rule.algorithm,
                "replacement": rule.replacement,
                "source": rule.source,
            }
            for rule in applicable
            if rule.id in matched_rules
        },
        "findings": [_crypto_row(match) for match in matches[:MAX_CRYPTO_ROWS]],
        "findings_truncated": max(len(matches) - MAX_CRYPTO_ROWS, 0) + result.matches_dropped,
        "related_existing_findings": related,
        "post_quantum_options": [
            {"file_type": key, "label": rules.label(key), **rules.post_quantum_options[key]}
            for key in quantum_types
            if key in rules.post_quantum_options
        ],
        "limitations": list(_CRYPTO_LIMITATIONS),
    }


def _worst(*states: AnalyzerState) -> AnalyzerState:
    for state in ("failed", "partial"):
        if state in states:
            return state
    return "completed" if "completed" in states else "skipped"


def review_secrets_and_crypto(
    root: Path,
    items: Sequence[FileInventory],
    *,
    existing_findings: Sequence[Finding] = (),
    scan_git_history: bool = True,
    history_commits: int = DEFAULT_HISTORY_COMMITS,
    excludes: tuple[str, ...] = (),
    include_hidden: bool = False,
    excluded_relative: tuple[str, ...] = (),
    salt: bytes | None = None,
) -> SecretsCryptoReview:
    """Run both local reviews over the inventoried scope; never executes or uploads anything."""
    key = salt if salt is not None else os.urandom(32)
    secrets = secret_rules()
    crypto = crypto_rules()
    working = scan_working_tree(root, items, rules=secrets, salt=key)
    if history_commits <= 0:
        history = HistoryResult("disabled", history_commits)
    elif not scan_git_history:
        history = HistoryResult("not_repository", history_commits)
    else:
        history = scan_history(
            root,
            rules=secrets,
            salt=key,
            commit_limit=history_commits,
            path_allowed=_path_filter(excludes, include_hidden, excluded_relative),
        )
    merged, repeated = _merge_secret_matches(working, history)
    crypto_result = scan_crypto(root, items, rules=crypto)
    secrets_section = _secrets_section(secrets, working, history, merged, repeated, include_hidden)
    crypto_section = _crypto_section(crypto, crypto_result, existing_findings)
    counts = secrets_section["counts"]
    secret_message = (
        f"Checked {working.files_scanned} text file(s) with secret catalogue "
        f"{secrets.catalogue.version} ({secrets.catalogue.reviewed}); {counts['total']} "
        f"candidate(s): {counts['confirmed_pattern']} confirmed pattern, {counts['heuristic']} "
        f"heuristic, {counts['placeholder_or_test']} marked test, example or placeholder."
        + (
            f" {len(working.skipped_size)} oversized and {len(working.unreadable)} unreadable "
            "file(s) were not checked."
            if working.skipped_size or working.unreadable
            else ""
        )
        + (
            f" Time limit reached; {working.files_not_reached} file(s) not checked."
            if working.files_not_reached
            else ""
        )
    )
    crypto_status: AnalyzerState = crypto_result.status
    crypto_message = (
        f"Checked {crypto_result.files_scanned} source/configuration file(s) with cryptography "
        f"catalogue {crypto.catalogue.version} ({crypto.catalogue.reviewed}); "
        f"{crypto_section['counts']['weak']} weak/deprecated and "
        f"{crypto_section['counts']['quantum_vulnerable']} quantum-vulnerable use(s)."
        if crypto_result.files_scanned
        else "No source or configuration file types covered by the cryptography catalogue "
        "were found."
    )
    analyzers = [
        AnalyzerStatus("secret_scan", working.status, secret_message),
        AnalyzerStatus("secret_history", history.status, _history_message(history)),
        AnalyzerStatus("crypto_review", crypto_status, crypto_message),
    ]
    section = {
        "contract_version": CONTRACT_VERSION,
        "status": _worst(working.status, history.status, crypto_status),
        "reason": None,
        "secrets": secrets_section,
        "cryptography": crypto_section,
    }
    findings = [*_secret_findings(merged, secrets), *_crypto_findings(crypto_result.matches)]
    return SecretsCryptoReview(section, findings, analyzers)


__all__ = [
    "ANALYZER_NAMES",
    "CONTRACT_VERSION",
    "SecretsCryptoReview",
    "crypto_file_type",
    "review_secrets_and_crypto",
    "unavailable_review",
]
