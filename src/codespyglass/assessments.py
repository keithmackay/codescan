"""Construct conservative, score-free metric assessments from scan evidence."""

from __future__ import annotations

from collections.abc import Sequence

from codespyglass.models import (
    AnalyzerStatus,
    AssessmentState,
    ConfidenceState,
    CoverageState,
    Finding,
    MetricAssessment,
    MetricCoverage,
)

METRIC_ASSESSMENT_CONTRACT_VERSION = "1.0"


def _assessment(
    metric_id: str,
    analyzer_name: str,
    findings: Sequence[Finding],
    analyzers: Sequence[AnalyzerStatus],
    *,
    candidate_ids: frozenset[str],
    unavailable_reason: str,
    clean_interpretation: str,
    candidate_recommendation: str | None = None,
) -> MetricAssessment:
    analyzer = next((item for item in analyzers if item.name == analyzer_name), None)
    relevant_findings = [finding for finding in findings if finding.id in candidate_ids]
    references = [f"finding:{finding.id}" for finding in relevant_findings]
    limitations = [
        "This evidence status is not a numeric grade and does not establish product or operational outcomes."
    ]
    if analyzer is None or analyzer.status in {"skipped", "failed"}:
        status: AssessmentState = "not_assessed"
        confidence: ConfidenceState = "unknown"
        coverage_status: CoverageState = "unknown"
        reason = (
            unavailable_reason if analyzer is None else (analyzer.message or unavailable_reason)
        )
        limitations.append(reason)
        if analyzer is not None:
            references.append(f"analyzer:{analyzer_name}")
        interpretation = "This metric was not assessed in this scan."
    elif relevant_findings:
        status = "attention_candidate"
        confidence = "medium"
        coverage_status = "partial" if analyzer.status == "partial" else "unknown"
        reason = (
            analyzer.message or "The analyzer does not expose a complete applicable denominator."
        )
        limitations.extend(
            limitation for finding in relevant_findings for limitation in finding.limitations
        )
        references.append(f"analyzer:{analyzer_name}")
        interpretation = (
            f"{len(relevant_findings)} narrow rule finding(s) require human review; "
            "this is not a confirmed defect or impact determination."
        )
    elif analyzer.status == "partial":
        status = "insufficient_evidence"
        confidence = "low"
        coverage_status = "partial"
        reason = analyzer.message or "The analyzer completed only part of its intended scope."
        references.append(f"analyzer:{analyzer_name}")
        limitations.append(reason)
        interpretation = "Partial analyzer coverage cannot support a complete assessment."
    else:
        status = (
            "positive_evidence"
            if metric_id == "code.complexity.python"
            else "insufficient_evidence"
        )
        confidence = "low"
        coverage_status = "unknown"
        reason = (
            analyzer.message or "The analyzer does not expose a complete applicable denominator."
        )
        references.append(f"analyzer:{analyzer_name}")
        limitations.append(reason)
        interpretation = (
            clean_interpretation
            if status == "positive_evidence"
            else (
                "No rule candidate was reported, but available coverage is not sufficient to infer a broader positive outcome."
            )
        )

    return MetricAssessment(
        metric_id=metric_id,
        status=status,
        confidence=confidence,
        coverage=MetricCoverage(
            status=coverage_status,
            scope=metric_id,
            reason=reason,
        ),
        evidence_refs=list(dict.fromkeys(references)),
        limitations=list(dict.fromkeys(limitations)),
        interpretation=interpretation,
        recommendation=(candidate_recommendation if status == "attention_candidate" else None),
    )


def build_metric_assessments(
    findings: Sequence[Finding],
    analyzers: Sequence[AnalyzerStatus],
    vulnerability_refs: Sequence[str],
) -> list[MetricAssessment]:
    """Assess only narrow analyzer rules with explicit, bounded interpretations."""
    assessments = [
        _assessment(
            "code.complexity.python",
            "complexity",
            findings,
            analyzers,
            candidate_ids=frozenset({"COMPLEXITY-HOTSPOT-001"}),
            unavailable_reason="Python complexity analysis was not available.",
            clean_interpretation=(
                "No supported Python function exceeded the analyzer's configured review thresholds. "
                "This does not establish maintainability or low complexity in other languages."
            ),
            candidate_recommendation=(
                "Review the cited functions with maintainers; prioritize refactoring using change history, "
                "defect context, and business criticality rather than the threshold alone."
            ),
        ),
        _assessment(
            "code.security.python",
            "source_security",
            findings,
            analyzers,
            candidate_ids=frozenset(
                finding.id
                for finding in findings
                if finding.category == "security" and finding.id.startswith("SEC-PY-")
            ),
            unavailable_reason="Selected Python source security rules were not available.",
            clean_interpretation="No candidate was reported by the selected Python source rules.",
            candidate_recommendation=(
                "Review each cited call site for reachability, input control, and safer alternatives; "
                "validate any change with focused tests."
            ),
        ),
        _assessment(
            "accessibility.static_html_candidates",
            "frontend_accessibility",
            findings,
            analyzers,
            candidate_ids=frozenset(
                {
                    "FRONTEND-ACCESSIBILITY-HTML-IMG-ALT-001",
                    "FRONTEND-ACCESSIBILITY-HTML-FORM-NAME-001",
                    "FRONTEND-ACCESSIBILITY-HTML-IMAGE-LINK-NAME-001",
                }
            ),
            unavailable_reason="Static HTML accessibility checks were not available.",
            clean_interpretation="No static HTML naming candidate was reported by the supported checks.",
            candidate_recommendation=(
                "Review each cited element in the rendered interface, verify its accessible name and "
                "keyboard behavior, and confirm the issue before changing it."
            ),
        ),
    ]

    advisory_analyzer = next(
        (item for item in analyzers if item.name == "vulnerability_lookup"), None
    )
    if vulnerability_refs:
        if advisory_analyzer is None or advisory_analyzer.status in {"skipped", "failed"}:
            advisory_status: AssessmentState = "not_assessed"
            advisory_coverage: CoverageState = "unknown"
            advisory_reason = (
                "Advisory records exist, but the lookup analyzer status is unavailable."
            )
        else:
            advisory_status = "attention_candidate"
            advisory_coverage = "partial" if advisory_analyzer.status == "partial" else "unknown"
            advisory_reason = (
                advisory_analyzer.message or "Advisory coverage denominator is unknown."
            )
        assessments.append(
            MetricAssessment(
                metric_id="dependencies.advisories",
                status=advisory_status,
                confidence="medium" if advisory_status == "attention_candidate" else "unknown",
                coverage=MetricCoverage(
                    status=advisory_coverage,
                    scope="resolved dependency records checked by OSV-Scanner",
                    reason=advisory_reason,
                ),
                evidence_refs=[
                    "analyzer:vulnerability_lookup",
                    *(f"vulnerability:{item}" for item in vulnerability_refs),
                ],
                limitations=[
                    "Advisory records are limited by dependency resolution, ecosystem support, database contents, and scan mode.",
                    "A candidate is not an exploitability or runtime exposure determination.",
                ],
                recommendation=(
                    "Confirm affected versions and runtime reachability, then plan an upgrade to a fixed "
                    "version where available and validate compatibility."
                    if advisory_status == "attention_candidate"
                    else None
                ),
                interpretation=(
                    f"{len(vulnerability_refs)} advisory record(s) are available for review."
                    if advisory_status == "attention_candidate"
                    else "Vulnerability lookup status is unavailable; no conclusion is supported."
                ),
            )
        )
    else:
        assessments.append(
            _assessment(
                "dependencies.advisories",
                "vulnerability_lookup",
                (),
                analyzers,
                candidate_ids=frozenset(),
                unavailable_reason="OSV-Scanner vulnerability lookup was not enabled or unavailable.",
                clean_interpretation="No advisory records were returned.",
            )
        )
    return assessments
