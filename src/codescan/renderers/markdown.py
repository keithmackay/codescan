"""Markdown report renderer."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from html import escape

from codescan.analyzers.application_layers import (
    LayerClassification,
    application_layer_summary,
)
from codescan.analyzers.dependencies import Dependency
from codescan.analyzers.inventory import FileInventory
from codescan.analyzers.osv_scanner import PackageLicense, Vulnerability
from codescan.analyzers.package_licenses import DeclaredPackageLicense
from codescan.languages.profiles import summary_value
from codescan.languages.runner import LIMITATIONS, SourceAnalysis, summaries
from codescan.models import AnalyzerStatus, Finding, ScanScope


def _table_cell(value: str) -> str:
    return _escape_markdown(value)


def _prose(value: str) -> str:
    return _escape_markdown(value)


def _escape_markdown(value: str) -> str:
    normalized = escape(value.replace("\r", " ").replace("\n", " "), quote=False)
    escaped = re.sub(r"([\\`*_{}\[\]()!|])", r"\\\1", normalized)
    escaped = re.sub(r"^([ \t]{0,3})(#{1,6}|>|[-+*])(?=\s)", r"\1\\\2", escaped)
    return re.sub(r"^([ \t]{0,3}\d+)([.)])(?=\s)", r"\1\\\2", escaped)


def _inline_code(value: str) -> str:
    normalized = value.replace("\r", " ").replace("\n", " ")
    longest_run = max((len(run) for run in re.findall(r"`+", normalized)), default=0)
    delimiter = "`" * (longest_run + 1)
    return f"{delimiter}{normalized}{delimiter}"


def render_report(
    root_label: str,
    items: Sequence[FileInventory],
    limitations: Sequence[str] = (),
    findings: Sequence[Finding] = (),
    dependencies: Sequence[Dependency] = (),
    vulnerabilities: Sequence[Vulnerability] = (),
    analyzers: Sequence[AnalyzerStatus] = (),
    package_licenses: Sequence[PackageLicense] = (),
    declared_package_licenses: Sequence[DeclaredPackageLicense] = (),
    scope: ScanScope | None = None,
    application_layers: Sequence[LayerClassification] | None = None,
    language_analysis: Sequence[SourceAnalysis] = (),
) -> str:
    scan_scope = scope or ScanScope()
    language_counts = Counter(item.language for item in items)
    loc_total = sum(item.loc for item in items)
    binary_count = sum(item.is_binary for item in items)
    lines = [
        "# CodeScan report",
        "",
        f"- Project: {_inline_code(root_label)}",
        f"- Files inventoried: {len(items)}",
        f"- Nonblank physical lines (LOC): {loc_total}",
        f"- Binary files excluded from line counts: {binary_count}",
        "",
        "## Scan scope",
        "",
        f"- Analysis profile: {scan_scope.analysis_profile}",
        f"- Include hidden files: {'yes' if scan_scope.include_hidden else 'no'}",
        f"- Follow symlinks: {'yes' if scan_scope.follow_symlinks else 'no'}",
        f"- Git history window: since={scan_scope.history_since or 'unbounded'}, until={scan_scope.history_until or 'unbounded'}",
        f"- Explicit SQL dialect: {scan_scope.sql_dialect or 'unknown/unselected'}; per-path overrides: "
        + (
            ", ".join(
                _inline_code(pattern + "=" + dialect)
                for pattern, dialect in scan_scope.sql_dialect_overrides
            )
            or "none"
        ),
        f"- Ambiguous C/C++ .h header selection: {scan_scope.c_header_language or 'unselected'}",
        "- User exclude patterns: "
        + (
            ", ".join(_inline_code(pattern) for pattern in scan_scope.exclude_patterns)
            if scan_scope.exclude_patterns
            else "none"
        ),
        "- CodeScan output excluded from scan inputs: "
        + (
            ", ".join(_inline_code(path) for path in scan_scope.excluded_output_paths)
            if scan_scope.excluded_output_paths
            else "no output paths overlap the project root"
        ),
        "- In-root developer mapping path excluded from scan inputs: "
        + (
            "yes (path omitted)"
            if scan_scope.identity_mapping_file_excluded
            else "not applicable (no in-root mapping path)"
        ),
        "- Default ignored directories: "
        + (
            ", ".join(_inline_code(name) for name in scan_scope.default_ignored_directories)
            if scan_scope.default_ignored_directories
            else "none"
        ),
        "",
        "## Language inventory",
        "",
        "| Language | Files | LOC |",
        "|---|---:|---:|",
    ]
    for language, count in sorted(language_counts.items(), key=lambda pair: pair[0].casefold()):
        language_loc = sum(item.loc for item in items if item.language == language)
        lines.append(f"| {_table_cell(language)} | {count} | {language_loc} |")
    if language_analysis:
        lines.extend(
            [
                "",
                "## Language pack metrics",
                "",
                LIMITATIONS,
                "",
                "Parsed/total counts refer to in-scope source files. Unavailable values are unknown.",
                "",
                "| Language | Status | Parsed/total | Functions | Hotspots | Security candidates |",
                "|---|---|---:|---:|---:|---:|",
            ]
        )
        for row in summaries(language_analysis):
            lines.append(
                f"| {row['name']} | {row['status']} | {row['files_analyzed']}/{row['files_total']} | "
                f"{summary_value(row, 'functions')} | "
                f"{summary_value(row, 'hotspots')} | "
                f"{summary_value(row, 'security_candidates')} |"
            )
        lines.extend(
            ["", "Per-file/function values, parser versions and rule IDs are in results.json."]
        )
        lines.extend(
            [
                "",
                "## Capability profile measurements",
                "",
                "Counts sum measured values; callable complexity/length/nesting use maxima. Partial values cover measured subsets only.",
                "",
                "| Pack | Profile | Metric | State | Value | Aggregation | Measured/applicable files |",
                "|---|---|---|---|---:|---|---:|",
            ]
        )
        for row in summaries(language_analysis):
            if not row["files_total"]:
                continue
            for metric in row["metrics"]:
                lines.append(
                    f"| {row['name']} | {row['metric_profile']} | {metric['metric_id']} | "
                    f"{metric['status']} | {metric['value'] if metric['value'] is not None else 'unavailable'} | "
                    f"{metric['aggregation']} | {metric['files_measured']}/{metric['files_applicable']} |"
                )
    if application_layers is not None:
        lines.extend(["", "## Application layer context", ""])
        layer_summary = application_layer_summary(list(items), list(application_layers))
        classified_count = sum(
            value["files"] for layer, value in layer_summary.items() if layer != "unknown"
        )
        lines.append(
            f"Classified **{classified_count}/{len(items)}** inventoried files; "
            "the denominator includes files of all types. Path and extension rules are heuristics."
        )
        lines.extend(["", "| Layer | Files | LOC |", "|---|---:|---:|"])
        for layer, values in layer_summary.items():
            lines.append(f"| {_table_cell(layer)} | {values['files']} | {values['loc']} |")
    lines.extend(["", "## Findings", ""])
    if findings:
        findings_by_category: dict[str, list[Finding]] = {}
        for finding in findings:
            findings_by_category.setdefault(finding.category, []).append(finding)
        for category, category_findings in findings_by_category.items():
            lines.extend([f"### {_prose(category)}", ""])
            for finding in category_findings:
                lines.extend(
                    [
                        f"#### {_prose(finding.title)} ({_inline_code(finding.id)})",
                        "",
                        _prose(finding.summary),
                        "",
                    ]
                )
                for evidence in finding.evidence:
                    location = (
                        _inline_code(evidence.path) if evidence.path else _prose(evidence.kind)
                    )
                    detail = f" — {_prose(evidence.detail)}" if evidence.detail else ""
                    lines.append(f"- Evidence: {location}{detail}")
                for limitation in finding.limitations:
                    lines.append(f"- Limitation: {_prose(limitation)}")
                lines.append("")
    else:
        lines.append("No findings were produced by the enabled analyzers.")
    lines.extend(["", "## Dependency inventory", ""])
    if dependencies:
        lines.extend(["| Ecosystem | Packages |", "|---|---:|"])
        ecosystem_counts = Counter(dependency.ecosystem for dependency in dependencies)
        lines.extend(
            f"| {_table_cell(ecosystem)} | {count} |"
            for ecosystem, count in sorted(ecosystem_counts.items())
        )
        lines.append("")
        lines.append(
            "CodeScan extracted these dependency records locally from supported manifests."
        )
    else:
        lines.append("No dependencies were extracted from supported manifests.")
    lines.extend(["", "## Known vulnerability results", ""])
    if vulnerabilities:
        lines.extend(
            [
                "| Advisory | Package | Version | Affected range(s) | Severity | Fixed version(s) | Advisory updated | Source |",
                "|---|---|---|---|---|---|---|---|",
            ]
        )
        for item in vulnerabilities:
            advisory = (
                f"[{item.advisory_id}](https://osv.dev/{item.advisory_id})"
                if re.fullmatch(r"[A-Za-z0-9._-]+", item.advisory_id)
                else _table_cell(item.advisory_id)
            )
            fixed = _table_cell(", ".join(item.fixed_versions) or "Not provided")
            affected = _table_cell("; ".join(item.affected_ranges) or "Not provided")
            source = _table_cell(item.source_path or "Not provided")
            lines.append(
                f"| {advisory} | {_table_cell(item.ecosystem + ':' + item.package)} | "
                f"{_table_cell(item.version)} | {affected} | {_table_cell(item.severity or 'Not provided')} | "
                f"{fixed} | {_table_cell(item.modified or 'Not provided')} | {source} |"
            )
        lines.append("")
    else:
        lines.append(
            "No vulnerability results are available; see analyzer status for whether scanning was disabled or incomplete."
        )
    lines.extend(["", "## Analyzer status", "", "| Analyzer | Status | Details |", "|---|---|---|"])
    for analyzer in analyzers:
        detail = _table_cell(analyzer.message or "")
        lines.append(
            f"| {_table_cell(analyzer.name)} | {_table_cell(analyzer.status)} | {detail} |"
        )
    lines.extend(["", "## Dependency license evidence", ""])
    if declared_package_licenses:
        lines.extend(
            [
                "### Manifest declarations",
                "",
                "| Ecosystem | Package | Version | Declared license | Source | Confidence |",
                "|---|---|---|---|---|---|",
            ]
        )
        for declaration in declared_package_licenses:
            lines.append(
                f"| {_table_cell(declaration.ecosystem)} | {_table_cell(declaration.package)} | "
                f"{_table_cell(declaration.version or 'Not specified')} | "
                f"{_table_cell(declaration.license)} | {_table_cell(declaration.source_path)} | "
                f"{_table_cell(declaration.confidence)} |"
            )
        lines.append("")
        lines.append(
            "Manifest declarations are reported as supplied; they are not independently verified or treated as legal conclusions."
        )
    if package_licenses:
        lines.extend(
            [
                "### Online registry metadata",
                "",
                "| Package | Version | License(s) | Source path | Provenance | Confidence |",
                "|---|---|---|---|---|---|",
            ]
        )
        for package_license in package_licenses:
            source_path = _table_cell(package_license.source_path or "Not provided")
            licenses = _table_cell(", ".join(package_license.licenses) or "Unknown")
            lines.append(
                f"| {_table_cell(package_license.ecosystem + ':' + package_license.package)} | "
                f"{_table_cell(package_license.version)} | {licenses} | {source_path} | "
                f"{_table_cell(package_license.source)} | {_table_cell(package_license.confidence)} |"
            )
            if package_license.violations:
                lines.append(
                    f"| **Reported allowlist violation(s)** |  | "
                    f"{_table_cell(', '.join(package_license.violations))} |  | "
                    f"OSV-Scanner | {package_license.confidence} |"
                )
        lines.append("")
        lines.append(
            "License identifiers are evidence for human/legal review, not a legal risk determination."
        )
    else:
        license_status = next(
            (item.status for item in analyzers if item.name == "package_license_lookup"),
            "not recorded",
        )
        lines.append(
            "No package license lookup records are available; "
            f"lookup status: {license_status}. See analyzer status to distinguish a completed lookup "
            "with no records from a skipped or incomplete lookup."
        )
    lines.extend(["", "## Project license files", ""])
    project_license_findings = [finding for finding in findings if finding.category == "licensing"]
    if project_license_findings:
        for finding in project_license_findings:
            lines.append(f"- **{_prose(finding.title)}:** {_prose(finding.summary)}")
            if finding.evidence:
                lines.append(
                    "  - Files: "
                    + ", ".join(
                        _table_cell(evidence.path or evidence.detail or "Unknown")
                        for evidence in finding.evidence
                    )
                )
    else:
        lines.append("No project license file assessment was produced.")
    lines.append("Presence only; CodeScan does not interpret the terms or make a legal conclusion.")
    lines.extend(["", "## Limitations", ""])
    lines.extend(f"- {_prose(limitation)}" for limitation in limitations)
    if not limitations:
        lines.append(
            "- Findings are heuristic indicators and should be reviewed with project context."
        )
    return "\n".join(lines) + "\n"
