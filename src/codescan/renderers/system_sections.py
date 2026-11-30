"""Plain-language system composition, language metrics and missing evidence."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Sequence
from typing import Any

from codescan.languages.runner import SourceAnalysis
from codescan.models import AnalyzerStatus
from codescan.priorities import PRIORITY_LABELS, PriorityAssessment

MAX_SECTION_ROWS = 30

SYSTEM_STYLE = """
.sys-section{margin:1rem 0 1.4rem}.sys-section h2{margin:.35rem 0;font-size:1.55rem}
.sys-section h3{font-size:1.05rem;margin:.5rem 0}.sys-section p{margin:.45rem 0}
.sys-kpis{display:flex;flex-wrap:wrap;gap:.55rem;margin:.7rem 0}.sys-kpi{background:#fff;border:1px solid var(--line);border-radius:7px;padding:.45rem .7rem;font-size:.83rem;color:#34485b}.sys-kpi strong{font-size:1.1rem;color:#10283f}
.sys-grid{display:grid;grid-template-columns:minmax(0,.85fr) minmax(0,1.4fr);gap:.8rem}
.sys-panel{padding:.75rem;background:#fff;border:1px solid var(--line);border-radius:8px;min-width:0}
.sys-table{min-width:0;width:100%;table-layout:fixed;font-size:.82rem}.sys-table th,.sys-table td{padding:.4rem .45rem;overflow-wrap:anywhere}
.sys-table caption{text-align:left;font-weight:750;font-size:.95rem;padding:.4rem;color:#10283f}
.sys-scroll{overflow:auto;max-width:100%;border:1px solid var(--line);border-radius:7px;background:#fff}.sys-scroll:focus-visible{outline:3px solid #f1a82b;outline-offset:3px}
.sys-language{font-weight:650}.sys-small{font-size:.8rem;color:#526579}.sys-number{font-variant-numeric:tabular-nums}
.sys-section details{margin:.55rem 0!important;padding-top:.45rem!important}.sys-section summary{font-size:.9rem}
.sys-language-table{min-width:800px}.sys-language-table th:first-child{width:125px}
.sys-metric-value{display:block;margin-bottom:.2rem;font-weight:650}.sys-metric-badge{display:inline-block;font-size:.72rem;font-weight:750;line-height:1.25;padding:.2rem .35rem;border-radius:4px}
.sys-gap{padding:.65rem .8rem;border:1px solid #cbd5e1;border-left:4px solid #94a3b8;border-radius:6px;background:#fff;margin:.5rem 0}.sys-gap h3{margin:.1rem 0 .3rem}.sys-gap p{font-size:.9rem}
.sys-gap-list{padding-left:1.2rem}.sys-gap-list li{margin:.4rem 0;overflow-wrap:anywhere}.sys-context{border-left:3px solid #075985;padding:.5rem .75rem;background:#eff6ff;font-size:.9rem}
@media(max-width:850px){.sys-grid{grid-template-columns:1fr}.sys-language-table{min-width:740px}.sys-section h2{font-size:1.35rem}.sys-panel{padding:.55rem}.sys-table{font-size:.78rem}}
"""


def _number(value: Any) -> str:
    return f"{value:,}" if isinstance(value, int | float) and not isinstance(value, bool) else "—"


def _percentage(value: Any) -> str:
    return f"{value:.1f}%" if isinstance(value, int | float) else "—"


def _language(value: Any) -> str:
    return "Other / unrecognized" if value == "unknown" else str(value)


def _table_start(
    label: str, headings: Sequence[str], e: Callable[[object], str], *, wide: bool = False
) -> str:
    return (
        f'<div class="sys-scroll" role="group" aria-label="{e(label)}" tabindex="0">'
        f'<table class="sys-table{" sys-language-table" if wide else ""}"><caption>{e(label)}</caption>'
        "<thead><tr>"
        + "".join(f'<th scope="col">{e(heading)}</th>' for heading in headings)
        + "</tr></thead><tbody>"
    )


def _browser(label: str, e: Callable[[object], str], section: str = "other", **filters: str) -> str:
    attributes = "".join(f' data-explorer-{key}="{e(value)}"' for key, value in filters.items())
    return f'<a href="#evidence-explorer" data-explorer-section="{e(section)}"{attributes}>{e(label)}</a>'


def render_system_overview(
    project_structure: dict[str, Any],
    repository_activity: dict[str, Any] | None,
    *,
    escape: Callable[[object], str],
) -> str:
    """Describe size and composition before ratings, without grading code volume."""
    e = escape
    projects = project_structure.get("projects", [])
    applications = [project for project in projects if project.get("path") != "."]
    languages = project_structure.get("languages", [])
    repositories = (repository_activity or {}).get("repositories", [])
    out = [
        '<section class="sys-section" id="what-it-is" aria-labelledby="what-it-is-heading">',
        '<h2 id="what-it-is-heading">1. Composition</h2>',
        '<div class="sys-kpis">',
        f'<span class="sys-kpi"><strong>{_number(project_structure.get("files"))}</strong> files</span>',
        f'<span class="sys-kpi"><strong>{_number(project_structure.get("loc"))}</strong> nonblank lines</span>',
        f'<span class="sys-kpi"><strong>{len(applications) if applications else 1}</strong> application / project scopes</span>',
        f'<span class="sys-kpi"><strong>{len(languages)}</strong> language / file categories</span>',
        f'<span class="sys-kpi"><strong>{len(repositories)}</strong> repositories reviewed</span>',
        '</div><div class="sys-grid"><div class="sys-panel">',
        _table_start(
            "Overall language composition", ("Language", "Nonblank lines", "% of system"), e
        ),
    ]
    for row in languages[:MAX_SECTION_ROWS]:
        out.append(
            f'<tr><th scope="row">{e(_language(row.get("language")))}</th><td>{_number(row.get("loc"))}</td><td>{_percentage(row.get("percentage_of_system"))}</td></tr>'
        )
    if not languages:
        out.append('<tr><td colspan="3">No inventoried language rows were supplied.</td></tr>')
    out.extend(
        [
            "</tbody></table></div>",
            '<p class="sys-small">Percentages use all inventoried nonblank text lines, including configuration, documentation and generated files. Binary files add no lines.</p>',
            '</div><div class="sys-panel">',
            _table_start(
                "Composition by application / project",
                ("Scope", "Lines / % of system", "Languages: lines (% of scope)"),
                e,
            ),
        ]
    )
    for project in projects[:MAX_SECTION_ROWS]:
        language_parts = [
            f"{_language(row.get('language'))}: {_number(row.get('loc'))} ({_percentage(row.get('percentage'))})"
            for row in project.get("languages", [])[:3]
        ]
        remaining = len(project.get("languages", [])) - len(language_parts)
        if remaining:
            language_parts.append(f"+{remaining} more; expand below")
        out.append(
            f'<tr><th scope="row">{e(project.get("name", project.get("path", "Scope")))}</th><td>{_number(project.get("loc"))}<br>{_percentage(project.get("percentage_of_system"))}</td><td>{e(" · ".join(language_parts) or "No inventoried lines")}</td></tr>'
        )
    out.extend(
        [
            "</tbody></table></div>",
            "<details><summary>Application languages, file counts and boundary details</summary>",
        ]
    )
    for project in projects[:MAX_SECTION_ROWS]:
        anchor = hashlib.sha256(
            str(project.get("id", "root")).encode("utf-8", errors="replace")
        ).hexdigest()[:12]
        out.extend(
            [
                f'<details id="system-project-{anchor}"><summary>{e(project.get("name", "Scope"))} · {_number(project.get("files"))} files</summary>',
                f'<p class="sys-small">Path: <code>{e(project.get("path", "."))}</code>. Boundary: {e(project.get("detection", "scan_root"))}.</p>',
                _table_start(
                    "Languages in " + str(project.get("name", "scope")),
                    ("Language", "Files", "Lines", "% of scope", "% of system"),
                    e,
                ),
            ]
        )
        for row in project.get("languages", [])[:MAX_SECTION_ROWS]:
            out.append(
                f'<tr><th scope="row">{e(_language(row.get("language")))}</th><td>{_number(row.get("files"))}</td><td>{_number(row.get("loc"))}</td><td>{_percentage(row.get("percentage"))}</td><td>{_percentage(row.get("percentage_of_system"))}</td></tr>'
            )
        out.extend(
            [
                "</tbody></table></div>",
                _browser(
                    "Browse this scope’s files",
                    e,
                    "inventory",
                    project=str(project.get("id", "root")),
                ),
                "</details>",
            ]
        )
    if len(projects) > MAX_SECTION_ROWS or len(languages) > MAX_SECTION_ROWS:
        out.append(
            f'<p class="sys-small">Previews show up to {MAX_SECTION_ROWS} scopes/languages. {_browser("Browse the complete composition", e, "other", search="project_structure")}</p>'
        )
    reports = project_structure.get("subproject_reports", [])
    if reports:
        out.append("<details><summary>Open separate project reports</summary><ul>")
        for report in reports[:MAX_SECTION_ROWS]:
            path = report.get("report_path", "")
            safe = (
                isinstance(path, str)
                and re.fullmatch(r"subprojects/[A-Za-z0-9_-]+/report\.html", path) is not None
            )
            label = e(report.get("name", report.get("id", "Project")))
            if safe and report.get("status") == "completed":
                out.append(f'<li><a href="{e(path)}">{label}</a></li>')
            else:
                out.append(
                    f"<li>{label}: {e(report.get('message') or report.get('status', 'Unavailable'))}</li>"
                )
        out.append("</ul></details>")
    out.extend(
        [
            "</details></div></div>",
            f'<p class="sys-small">{e(project_structure.get("boundaries", "Detected scopes describe checkout/package structure, not verified deployed applications."))}</p>',
            '<p class="sys-small">Counts reconcile across the system and its non-overlapping scopes. Percentages are rounded independently; a size count is descriptive.</p>',
            "</section>",
        ]
    )
    return "\n".join(out)


def render_repository_activity(
    payload: dict[str, Any] | None, *, escape: Callable[[object], str]
) -> str:
    """Respect the selected activity display while retaining per-repository data."""
    if payload is None:
        return ""
    e = escape
    repositories = payload.get("repositories", [])
    aggregate = payload.get("aggregate")
    combined = payload.get("display_mode") == "aggregate"
    out = [
        '<section class="sys-section" id="repository-activity" aria-labelledby="repository-activity-heading">',
        '<h3 id="repository-activity-heading">Repository activity</h3>',
        f'<p class="sys-small">Read-only local history · UTC window {e(payload.get("since") or "unbounded")} to {e(payload.get("until") or "unbounded")}.</p>',
    ]
    if combined and isinstance(aggregate, dict):
        out.extend(
            [
                f'<p class="sys-context"><strong>{_number(aggregate.get("commit_records"))} observed repository-commit records</strong> across {_number(aggregate.get("repositories_measured"))}/{_number(aggregate.get("repositories_total"))} measured repositories.</p>',
                f'<p class="sys-small">{e(aggregate.get("basis", "Shared history may be counted more than once; author accounts are not added across repositories."))}</p>',
                "<details><summary>See each repository separately</summary>",
            ]
        )
    out.append(
        _table_start(
            "Activity by repository",
            ("Repository", "Observed commits", "Author accounts", "Latest commit", "Coverage"),
            e,
        )
    )
    for repository in repositories[:MAX_SECTION_ROWS]:
        reason = repository.get("reason") or (
            "Shallow history" if repository.get("shallow") else "Selected history window"
        )
        if repository.get("commit_limit_reached"):
            reason = str(reason) + "; commit cap reached"
        out.append(
            f'<tr><th scope="row">{e(repository.get("path", "."))}</th><td>{_number(repository.get("commits"))}</td><td>{_number(repository.get("author_accounts"))}</td><td>{e(repository.get("last_commit_at") or "Not supplied")}</td><td>{e(repository.get("status", "unknown"))}: {e(reason)}</td></tr>'
        )
    if not repositories:
        out.append(
            '<tr><td colspan="5">No applicable repository history was available in the selected scope.</td></tr>'
        )
    out.append("</tbody></table></div>")
    if combined and isinstance(aggregate, dict):
        out.append("</details>")
    if len(repositories) > MAX_SECTION_ROWS:
        out.append(
            f"<p>{_browser('Browse all repository activity records', e, 'other', search='repository_activity')}</p>"
        )
    out.append(
        '<p class="sys-small">Author accounts are not employees. These observations do not measure productivity or effective review.</p></section>'
    )
    return "\n".join(out)


def _score_cell(
    row: dict[str, Any], metric_id: str, key: str, e: Callable[[object], str], project: str | None
) -> str:
    assessment = next(
        (
            item
            for item in row.get("priority_assessments", [])
            if item.get("metric_id") == metric_id
        ),
        None,
    )
    value = _number(row.get(key))
    if row.get(key) is None:
        metric_key = {
            "branching_max": "complexity.cyclomatic.syntax",
            "function_length_max": "complexity.function.physical_lines",
            "nesting_max": "complexity.nesting.syntax",
            "project_security_candidates": "security.code.candidates",
        }.get(key)
        metric = next(
            (
                item
                for item in row.get("project_metrics", [])
                if item.get("metric_id") == metric_key
            ),
            None,
        )
        value = (
            "No project-source scope"
            if not row.get("project_files_total")
            else "Not applicable"
            if metric and metric.get("status") == "not_applicable"
            else "Unsupported"
            if metric and metric.get("status") == "unsupported"
            else "Needs evidence"
        )
    badge = ""
    if assessment and assessment.get("level") in PRIORITY_LABELS:
        level = assessment["level"]
        badge = f'<span class="sys-metric-badge priority-{level}">{level} · {e(PRIORITY_LABELS[level])}</span>'
    elif assessment and row.get(key) is not None:
        badge = '<span class="sys-metric-badge priority-unknown">Needs evidence</span>'
    filters = {"language": str(row.get("language", ""))}
    if project:
        filters["project"] = project
    if metric_id.startswith("maintainability."):
        section = "functions"
        filters["metric"] = metric_id
    else:
        section = "security"
        filters["infrastructure"] = (
            "true" if row.get("metric_profile") == "infrastructure-static-v1" else "false"
        )
    link = _browser(value, e, section, **filters) if row.get(key) is not None else e(value)
    return f'<td><span class="sys-metric-value">{link}</span>{badge}</td>'


def _language_table(
    rows: list[dict[str, Any]], e: Callable[[object], str], project: str | None = None
) -> str:
    out = [
        _table_start(
            "Project-source metrics by language",
            (
                "Language",
                "Functions",
                "Branching max / priority",
                "Function lines max / priority",
                "Nesting max / priority",
                "Source candidates / priority",
                "File coverage",
            ),
            e,
            wide=True,
        )
    ]
    for row in rows[:MAX_SECTION_ROWS]:
        out.append(
            f'<tr><th scope="row">{e(row.get("name", row.get("language", "Language")))}</th><td>{_number(row.get("project_functions"))}</td>'
        )
        for metric_id, field in (
            ("maintainability.branching", "branching_max"),
            ("maintainability.function_length", "function_length_max"),
            ("maintainability.nesting", "nesting_max"),
            ("security.source_patterns", "project_security_candidates"),
        ):
            if (
                field == "project_security_candidates"
                and row.get("metric_profile") == "infrastructure-static-v1"
            ):
                metric_id = "infrastructure.configuration"
            out.append(_score_cell(row, metric_id, field, e, project))
        out.append(
            f"<td>{_number(row.get('project_files_completed'))}/{_number(row.get('project_files_total'))} completed</td></tr>"
        )
    if not rows:
        out.append(
            '<tr><td colspan="7">No language-pack measurements are available for this scope.</td></tr>'
        )
    out.append("</tbody></table></div>")
    if len(rows) > MAX_SECTION_ROWS:
        out.append(
            f'<p class="sys-small">Showing {MAX_SECTION_ROWS} of {len(rows)} language rows. {_browser("Browse all language measurements", e, "source")}</p>'
        )
    return "".join(out)


def render_language_scorecards(
    project_structure: dict[str, Any], *, escape: Callable[[object], str]
) -> str:
    e = escape
    rows = project_structure.get("language_metrics", [])
    out = [
        '<section class="sys-section" id="language-scorecards" aria-labelledby="language-scorecards-heading">',
        '<h3 id="language-scorecards-heading">How the metrics differ by language</h3>',
        '<p class="sys-small">Each colored label grades its named metric. There is no combined language grade. Measurements below use project-origin source; raw inventory retains generated/vendor code.</p>',
        _language_table(rows, e),
    ]
    out.append("<details><summary>Language metrics within each application / project</summary>")
    for project in project_structure.get("projects", [])[:MAX_SECTION_ROWS]:
        out.extend(
            [
                f"<details><summary>{e(project.get('name', 'Scope'))}</summary>",
                _language_table(
                    project.get("language_metrics", []), e, str(project.get("id", "root"))
                ),
                "</details>",
            ]
        )
    out.extend(
        [
            "</details><details><summary>SQL, infrastructure and complete measurement profiles</summary>",
            '<p class="sys-small">SQL uses statements, joins, schema and routine-envelope measures. Infrastructure uses documents, resources, commands and dependencies. Inapplicable callable metrics stay ungraded.</p>',
        ]
    )
    for row in rows[:MAX_SECTION_ROWS]:
        out.extend(
            [
                f"<details><summary>{e(row.get('name', 'Language'))} · {e(row.get('metric_profile', 'unknown profile'))}</summary>",
                _table_start(
                    "Measurement profile: " + str(row.get("name", "Language")),
                    ("Metric", "Project value", "Unit / aggregation", "Result / file coverage"),
                    e,
                ),
            ]
        )
        for metric in row.get("project_metrics", [])[:MAX_SECTION_ROWS]:
            value = (
                _number(metric.get("value"))
                if metric.get("value") is not None
                else str(metric.get("status", "unknown")).replace("_", " ")
            )
            out.append(
                f'<tr><th scope="row">{e(metric.get("metric_id", "Metric"))}</th><td>{e(value)}</td><td>{e(metric.get("unit", "count"))} / {e(metric.get("aggregation", "unknown"))}</td><td>{e(metric.get("status", "unknown"))} · {_number(metric.get("files_measured"))}/{_number(metric.get("files_applicable"))} applicable files</td></tr>'
            )
        out.extend(
            [
                "</tbody></table></div>",
                _browser(
                    "Browse every source measurement",
                    e,
                    "source",
                    language=str(row.get("language", "")),
                ),
                "</details>",
            ]
        )
    out.append("</details></section>")
    return "\n".join(out)


def render_missing_evidence(
    priorities: Sequence[PriorityAssessment],
    analyzers: Sequence[AnalyzerStatus],
    language_analysis: Sequence[SourceAnalysis],
    repository_activity: dict[str, Any] | None,
    *,
    escape: Callable[[object], str],
    collection_reports: Sequence[dict[str, Any]] = (),
) -> str:
    e = escape
    out = [
        '<section class="sys-section" id="what-is-missing" aria-labelledby="what-is-missing-heading">',
        '<h2 id="what-is-missing-heading">3. What is missing</h2>',
        '<p class="sys-small">Information gaps and incomplete checks limit what the ratings can establish. They are separate from observed problems and optional checks you chose to omit.</p>',
    ]
    callable_sources = [
        source
        for source in language_analysis
        if source.source_origin == "project" and source.metric_profile == "syntax-decisions-v1"
    ]
    callable_scope = any(source.functions for source in callable_sources) or any(
        source.status != "completed" for source in callable_sources
    )

    def is_information_gap(item: PriorityAssessment) -> bool:
        if item.kind == "context":
            return False
        if item.level is None:
            return not item.metric_id.startswith("maintainability.") or callable_scope
        if item.metric_id == "dependencies.license_visibility":
            return item.level < 5
        if item.metric_id == "testing.coverage_evidence":
            return item.coverage.lstrip().startswith("0/") or "no usable" in item.summary.casefold()
        return item.metric_id == "delivery.ci_evidence" and item.level == 4

    gaps = [item for item in priorities if is_information_gap(item)]
    for item in gaps[:MAX_SECTION_ROWS]:
        out.append(
            f'<article class="sys-gap"><h3>{e(item.title)}</h3><p>{e(item.summary)}</p><p><strong>Next step:</strong> {e(item.action)}</p></article>'
        )
    incomplete = [
        item
        for item in analyzers
        if item.status in {"partial", "failed"} and not item.name.startswith("language.")
    ]
    if incomplete:
        out.append(
            '<details><summary>Checks with incomplete results</summary><ul class="sys-gap-list">'
        )
        for analyzer in incomplete[:MAX_SECTION_ROWS]:
            out.append(
                f"<li><strong>{e(analyzer.name)} ({e(analyzer.status)}):</strong> {e(analyzer.message or 'Review the selected scope and complete the missing check.')} {_browser('Review this check', e, 'analyzers', search=analyzer.name)}</li>"
            )
        out.append("</ul></details>")
    source_gaps = [source for source in language_analysis if source.status != "completed"]
    for label, origins in [
        ("Project-source checks to complete", {"project"}),
        ("Generated/vendor artifact checks kept separate", {"generated", "vendor"}),
        ("Source-origin classification needs review", {"unknown"}),
    ]:
        selected = [source for source in source_gaps if source.source_origin in origins]
        if not selected:
            continue
        out.append(
            f'<details><summary>{label} ({len(selected):,})</summary><ul class="sys-gap-list">'
        )
        for source in selected[:MAX_SECTION_ROWS]:
            out.append(
                f"<li><code>{e(source.path)}</code>: {e(source.reason or 'One or more selected checks could not complete.')}</li>"
            )
        out.append(
            f"</ul><p>{_browser('Browse source results and parser reasons', e, 'source')}</p></details>"
        )
    repositories = [
        repository
        for repository in (repository_activity or {}).get("repositories", [])
        if repository.get("status") != "completed"
    ]
    if repositories:
        out.append(
            '<details><summary>Repository history to complete</summary><ul class="sys-gap-list">'
        )
        for repository in repositories[:MAX_SECTION_ROWS]:
            out.append(
                f"<li><code>{e(repository.get('path', '.'))}</code>: {e(repository.get('reason') or 'History is unavailable or incomplete.')} Use an appropriate complete checkout and rerun the chosen history window.</li>"
            )
        out.append("</ul></details>")
    failed_reports = [
        report for report in collection_reports if report.get("status") != "completed"
    ]
    if failed_reports:
        out.append('<article class="sys-gap"><h3>Separate project reports to complete</h3><ul>')
        for report in failed_reports[:MAX_SECTION_ROWS]:
            out.append(
                f"<li>{e(report.get('name', report.get('id', 'Project')))}: {e(report.get('message') or 'The separate report could not complete.')}</li>"
            )
        out.append(
            "</ul><p><strong>Next step:</strong> Rerun these project reports and inspect the reported output or access errors.</p></article>"
        )
    optional = [
        item for item in analyzers if item.name == "developer_activity" and item.status == "skipped"
    ]
    if optional:
        out.append(
            '<details><summary>Optional identity-based analysis not selected</summary><p class="sys-small">Pseudonymous developer identity tracking was omitted. Repository-level activity above does not require collecting or publishing developer identities. This choice is not a failed product metric.</p></details>'
        )
    if not gaps and not incomplete and not source_gaps and not repositories and not failed_reports:
        out.append(
            '<p class="sys-context">The supplied selected checks have no recorded incomplete results. Unsupported capabilities and unmeasured runtime behavior remain outside that conclusion.</p>'
        )
    out.append("</section>")
    return "\n".join(out)
