"""Reconciled project composition and source-only priorities by language.

Repository-wide dependencies, tests and documentation are deliberately not
allocated to languages by ecosystem guesses. Evidence paths scope source rules.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, replace
from typing import Any

from codespyglass.analyzers.inventory import FileInventory
from codespyglass.languages.runner import SourceAnalysis
from codespyglass.models import AnalyzerStatus, Finding
from codespyglass.priorities import build_priority_assessments
from codespyglass.subprojects import (
    SubprojectDiscovery,
    build_project_composition,
    project_for_path,
)

_CALLABLE_PRIORITIES = {
    "maintainability.branching",
    "maintainability.function_length",
    "maintainability.nesting",
}
_SOURCE_PRIORITIES = {"security.source_patterns", "analysis.source_coverage"}
_INFRASTRUCTURE_PRIORITIES = {"infrastructure.configuration", "analysis.source_coverage"}


def _scoped_findings(findings: Sequence[Finding], paths: set[str]) -> list[Finding]:
    output = []
    for finding in findings:
        evidence = [item for item in finding.evidence if item.path in paths]
        if evidence:
            output.append(replace(finding, evidence=evidence))
    return output


def _enrich_language_metrics(
    rows: list[dict[str, Any]],
    items: Sequence[FileInventory],
    sources: Sequence[SourceAnalysis],
    findings: Sequence[Finding],
    analyzers: Sequence[AnalyzerStatus],
) -> None:
    for row in rows:
        language = row["language"]
        selected = [source for source in sources if source.language == language]
        paths = {source.path for source in selected}
        profile = row["metric_profile"]
        metric_ids = (
            _CALLABLE_PRIORITIES | _SOURCE_PRIORITIES
            if profile == "syntax-decisions-v1"
            else _INFRASTRUCTURE_PRIORITIES
            if profile == "infrastructure-static-v1"
            else _SOURCE_PRIORITIES
            if profile == "sql-static-v1"
            else set()
        )
        assessments = build_priority_assessments(
            items=[item for item in items if item.path in paths],
            findings=_scoped_findings(findings, paths),
            analyzers=[item for item in analyzers if item.name == f"language.{language}"],
            language_analysis=selected,
        )
        row["priority_assessments"] = [
            asdict(assessment) for assessment in assessments if assessment.metric_id in metric_ids
        ]


def _activity_coverage(
    discovery: SubprojectDiscovery, activity: dict[str, Any] | None
) -> dict[str, Any]:
    discovered = int(discovery.root_is_git) + sum(
        project.is_git_repository for project in discovery.projects
    )
    records = activity.get("repositories", []) if activity is not None else []
    if not isinstance(records, list):
        records = []
    measured = sum(
        isinstance(record, dict) and type(record.get("commits")) is int and record["commits"] >= 0
        for record in records
    )
    status = activity.get("status", "unknown") if activity is not None else "unknown"
    if status == "completed" and (measured < discovered or not records):
        status = "partial"
    return {
        "status": status,
        "display_mode": activity.get("display_mode") if activity is not None else None,
        "repositories_discovered": discovered,
        "repositories_listed": len(records),
        "repositories_measured": measured,
        "basis": "Exact local Git worktree roots; measured zero commits differs from unavailable history.",
    }


def build_report_context(
    items: Sequence[FileInventory],
    language_analysis: Sequence[SourceAnalysis],
    findings: Sequence[Finding],
    analyzers: Sequence[AnalyzerStatus],
    *,
    discovery: SubprojectDiscovery,
    root_label: str,
    repository_activity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build composition plus independently scoped per-language metric priorities."""
    composition = build_project_composition(
        items,
        projects=discovery.projects,
        language_analysis=language_analysis,
        root_label=root_label,
        root_is_git=discovery.root_is_git,
    )
    _enrich_language_metrics(
        composition["language_metrics"], items, language_analysis, findings, analyzers
    )
    for project in composition["projects"]:
        project_id = project["id"]
        selected = [
            source
            for source in language_analysis
            if project_for_path(source.path, discovery.projects) == project_id
        ]
        selected_paths = {source.path for source in selected}
        _enrich_language_metrics(
            project["language_metrics"],
            [item for item in items if item.path in selected_paths],
            selected,
            findings,
            analyzers,
        )
    composition["discovery"] = {
        "status": discovery.status,
        "limitations": list(discovery.limitations),
        "root_is_git": discovery.root_is_git,
        "visited_directories": discovery.visited_directories,
    }
    composition["repository_activity_coverage"] = _activity_coverage(discovery, repository_activity)
    composition["language_priority_basis"] = (
        "Source-only metrics use the same versioned metric rubric within each language and "
        "deepest project boundary. Raw measurements retain generated/vendor files; project-code "
        "priorities exclude generated/vendor/unknown origins. Dependencies, license obligations, "
        "tests and documentation are not attributed to a language without traceable evidence. "
        "No language or project grades are blended into an overall score."
    )
    return composition
