"""Offline, plain-language priority overview and native metric drilldowns."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Callable, Sequence

from codespyglass.advisories import advisory_url
from codespyglass.priorities import PRIORITY_LABELS, PriorityAssessment
from codespyglass.renderers.line_units import format_line_prose

PRIORITY_STYLE = """
header{padding:.5rem max(1rem,calc((100vw - 1280px)/2))}
header h1{font-size:1.5rem}header p{margin:.2rem 0;font-size:.9rem}
main{max-width:1280px;padding-top:.25rem}.toolbar{margin:.65rem 0;gap:.4rem}
.toolbar a{padding:.25rem .65rem;font-size:.85rem}
.priorities{margin:.9rem 0 1.2rem}.priorities h2{margin:.4rem 0;font-size:1.6rem}
.priority-intro{margin:.35rem 0 .6rem;color:var(--muted);max-width:100ch}
.priority-legend{display:flex;flex-wrap:wrap;gap:.4rem;margin:.7rem 0}
.priority-badge{display:inline-block;border-radius:5px;padding:.25rem .5rem;font-size:.78rem;font-weight:750;line-height:1.3}
.priority-1{background:#b91c1c;color:#fff}.priority-2{background:#fb923c;color:#431407}
.priority-3{background:#facc15;color:#422006}.priority-4{background:#bbf7d0;color:#14532d}
.priority-5{background:#15803d;color:#fff}.priority-unknown{background:#e9edf1;color:#34485b}
.priority-count{font-size:.9rem;font-weight:750;padding-right:.25rem}
.priority-columns,.priority-summary{display:grid;grid-template-columns:minmax(150px,1.05fr) minmax(130px,.8fr) minmax(190px,1.5fr) minmax(190px,1.6fr);gap:.85rem;align-items:start}
.priority-columns{font-size:.75rem;color:var(--muted);padding:.3rem .75rem;text-transform:uppercase;letter-spacing:.04em}
details.priority-metric{background:#fff;border:1px solid var(--line);border-radius:8px;margin:.3rem 0;padding:0;overflow-wrap:anywhere}
.priority-summary{padding:.45rem .75rem;font-size:.86rem;font-weight:400;list-style:none}
.priority-summary::-webkit-details-marker{display:none}
.priority-title{font-size:.95rem;font-weight:750;line-height:1.3}.priority-title::before{content:"＋ ";font-weight:500;color:#075985}
details[open]>.priority-summary .priority-title::before{content:"− "}
.priority-action{color:#253f53}.priority-summary:hover{background:#f3f7fa;border-radius:8px}
.priority-detail{border-top:1px solid var(--line);padding:.75rem 1rem;font-size:.95rem}
.priority-detail p{margin:.4rem 0 .75rem}.priority-detail h4{margin:.7rem 0 .3rem}
.priority-detail .next-target{background:#eff6ff;border-left:3px solid #075985;padding:.6rem .8rem}
.priority-rubric{min-width:0;font-size:.9rem}.priority-rubric th:first-child{width:210px}
.priority-rubric .current-level{background:#eef5fa;font-weight:650}
.priority-secondary{margin:.7rem 0!important;padding:.65rem .75rem!important;border:1px solid var(--line);border-radius:8px;background:#fff}
.priority-secondary>summary{font-size:.95rem}.priority-empty{padding:.75rem;background:#fff;border:1px solid var(--line);border-radius:8px}
.priority-footnote{font-size:.8rem;color:var(--muted);margin:.5rem 0}
details.technical-evidence{padding:1rem;background:#fff;border:1px solid var(--line);border-radius:10px}
.evidence-shortcuts{display:flex;flex-wrap:wrap;gap:.6rem;margin:.7rem 0}
.evidence-shortcuts a{display:inline-block;padding:.4rem .7rem;border:1px solid #8bb0c8;border-radius:6px;background:#f0f7fc;font-weight:650;font-size:.9rem}
@media(max-width:800px){.priority-columns{display:none}.priority-summary{grid-template-columns:1fr 1fr;gap:.5rem}.priority-observation,.priority-action{grid-column:1/-1}.priority-observation::before{content:"What we found: ";font-weight:700}.priority-action::before{content:"Next: ";font-weight:700}.priority-level{text-align:right}}
@media(max-width:420px){.priority-summary{grid-template-columns:1fr}.priority-level{text-align:left}.priority-detail{padding:.65rem}.priority-rubric th:first-child{width:115px}.priority-rubric th,.priority-rubric td{padding:.4rem}}
@media print{header{background:#fff;color:#10283f}header p{color:#34485b}.toolbar{display:none}.priority-badge{print-color-adjust:exact;-webkit-print-color-adjust:exact}.priorities{break-after:page}.priority-summary{break-inside:avoid}}
"""


NO_SCORE_NOTE = "They are action priorities, with no combined overall score."
ROLL_UP_NOTE = (
    "They are action priorities, not blended into a score; the area grades and overall grade in "
    '<a href="#brief">the opening brief</a> are a separate heuristic roll-up of them.'
)


def priority_anchor(metric_id: str) -> str:
    slug = re.sub(r"[^a-z0-9_-]", "-", metric_id.lower())[:70]
    digest = hashlib.sha256(metric_id.encode("utf-8", errors="replace")).hexdigest()[:10]
    return f"priority-{slug}-{digest}"


def priority_legend() -> str:
    return (
        '<div class="priority-legend" role="group" aria-label="Five-point priority scale">'
        + "".join(
            f'<span class="priority-badge priority-{level}">{level} · {label}</span>'
            for level, label in PRIORITY_LABELS.items()
        )
        + "</div>"
    )


def _brief(text: str, limit: int = 150) -> str:
    """Keep the overview compact; the complete statement is in the disclosure."""
    first = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text, maxsplit=1)[0]
    if len(first) <= limit:
        return first
    clipped = first[:limit].rsplit(" ", 1)[0]
    return clipped.rstrip(" ,;:") + "…"


def _linked_cves(text: str, escape: Callable[[object], str]) -> str:
    parts = []
    position = 0
    for match in re.finditer(r"\bCVE-[0-9]{4}-[0-9]{4,}\b", text, flags=re.IGNORECASE):
        parts.append(escape(text[position : match.start()]))
        identifier = match.group().upper()
        url = advisory_url(identifier)
        parts.append(
            f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(identifier)}</a>'
        )
        position = match.end()
    parts.append(escape(text[position:]))
    return "".join(parts)


def _evidence_shortcuts(item: PriorityAssessment) -> str:
    attributes = ""
    if item.metric_id in {
        "maintainability.branching",
        "maintainability.function_length",
        "maintainability.nesting",
    }:
        section, label = "functions", "Browse all functions exceeding this review limit"
        attributes = f' data-explorer-metric="{item.metric_id}"'
    elif item.metric_id == "dependencies.known_advisories":
        section, label = "vulnerabilities", "Browse all advisory matches"
    elif item.metric_id == "dependencies.license_visibility":
        section, label = "licenses", "Review unidentified package licenses"
        attributes = ' data-explorer-license="unknown"'
    elif item.metric_id in {"security.source_patterns", "infrastructure.configuration"}:
        section, label = "security", "Review every selected source-pattern candidate"
        attributes = (
            ' data-explorer-infrastructure="'
            + ("true" if item.metric_id == "infrastructure.configuration" else "false")
            + '"'
        )
    elif item.metric_id == "analysis.source_coverage":
        section, label = "source", "Browse source checks and incomplete results"
    elif item.metric_id == "context.activity":
        section, label = "analyzers", "Review repository-history availability"
        attributes = ' data-explorer-search="git_history"'
    elif item.kind == "context":
        section, label = "inventory", "Browse the complete file inventory"
    else:
        section, label = "findings", "Browse the supporting findings"
        searches = {
            "security.secret_files": "REPO-SECRETFILE-001",
            "security.exposed_secrets": "SECRET-",
            "security.cryptography": "CRYPTO-",
            "testing.coverage_evidence": "testing",
            "documentation.entry_points": "DOCS-DISCOVERED-001",
            "delivery.ci_evidence": "PROCESS-ARTIFACTS-001",
            "data.type_review": "DATA-TYPE-REVIEW-001",
            "frontend.accessibility": "FRONTEND-ACCESSIBILITY",
        }
        if query := searches.get(item.metric_id):
            attributes = f' data-explorer-search="{query}"'
    extra = (
        '<a href="#evidence-explorer" data-explorer-section="vulnerabilities" data-explorer-severity="critical">View critical advisory matches and CVEs</a>'
        if item.metric_id == "dependencies.known_advisories" and item.level == 1
        else ""
    )
    return (
        '<div class="evidence-shortcuts">'
        + extra
        + f'<a href="#evidence-explorer" data-explorer-section="{section}"{attributes}>{label}</a></div>'
    )


def render_priority_dashboard(
    assessments: Sequence[PriorityAssessment],
    *,
    escape: Callable[[object], str],
    resolve_ref: Callable[[str], str | None],
    include_ungraded: bool = True,
    has_brief: bool = False,
) -> str:
    """Render the same versioned assessments used by JSON and Markdown."""
    e = escape
    ordered = sorted(assessments, key=lambda item: (item.level or 6, item.metric_id))
    attention = [item for item in ordered if item.level in (1, 2, 3)]
    positive = [item for item in ordered if item.level in (4, 5)]
    ungraded = [item for item in ordered if item.level is None]
    counts = Counter(item.level for item in ordered if item.level is not None)
    out = [
        '<section class="priorities" id="summary" aria-labelledby="priority-heading">',
        '<h2 id="priority-heading">2. Analysis</h2>',
        '<p class="priority-intro">Start at the top. Open any metric for the evidence, what to fix, and the next improvement target.</p>',
        '<div class="priority-legend" role="group" aria-label="Metric counts by priority">',
    ]
    for level, label in PRIORITY_LABELS.items():
        out.append(
            f'<span><span class="priority-count">{counts[level]} {"metric" if counts[level] == 1 else "metrics"}:</span> '
            f'<span class="priority-badge priority-{level}">{level} · {label}</span></span>'
        )
    out.extend(
        [
            "</div>",
            '<div class="priority-columns" aria-hidden="true"><span>Metric · open for details</span><span>Priority</span><span>What we found</span><span>What to do next</span></div>',
        ]
    )

    def metric(item: PriorityAssessment) -> str:
        level = item.level
        label = (
            PRIORITY_LABELS.get(level, "Needs evidence")
            if level
            else ("Context" if item.kind == "context" else item.label)
        )
        grade = str(level) if level else "unknown"
        badge = f"{level} · {label}" if level else label
        parts = [
            f'<details class="priority-metric" id="{priority_anchor(item.metric_id)}">',
            '<summary class="priority-summary">',
            f'<span class="priority-title">{e(item.title)}</span>',
            f'<span class="priority-level"><span class="priority-badge priority-{grade}">{e(badge)}</span></span>',
            f'<span class="priority-observation">{e(_brief(format_line_prose(item.summary)))}</span>',
            f'<span class="priority-action">{e(_brief(item.action))}</span>',
            "</summary>",
            '<div class="priority-detail">',
            f"<h3>{e(item.title)}</h3>",
            f"<p><strong>Why this priority:</strong> {e(format_line_prose(item.summary))}</p>",
            f"<p><strong>Recommended action:</strong> {e(item.action)}</p>",
            _evidence_shortcuts(item),
            '<div class="next-target">',
            f"<strong>{'Next target: level ' + str(item.target_level) if item.target_level else 'Next target'}</strong>",
            f"<p>{e(item.next_target)}</p></div>",
        ]
        if item.examples:
            parts.append('<h4>Where to start</h4><ul class="evidence-list">')
            for example in item.examples[:10]:
                location = e(example.path) if example.path else ""
                if example.line is not None:
                    location += f":{e(example.line)}"
                parts.append(
                    f"<li>{'<span class=path>' + location + '</span> — ' if location else ''}"
                    f"{_linked_cves(format_line_prose(example.detail), e)}</li>"
                )
            parts.append(
                '</ul><p class="muted">Up to 10 starting points are shown here. Use the links above to browse the full evidence in this report.</p>'
            )
        parts.append(
            f"<p><strong>Coverage:</strong> {e(format_line_prose(item.coverage))}<br><strong>Confidence:</strong> {e(item.confidence)}</p>"
        )
        if item.criteria:
            parts.extend(
                [
                    "<details><summary>How all five levels are decided</summary>",
                    '<div class="table-wrap" role="group" aria-label="Five-level criteria" tabindex="0"><table class="priority-rubric"><thead><tr><th scope="col">Level</th><th scope="col">Criterion for this metric</th></tr></thead><tbody>',
                ]
            )
            for criterion in item.criteria:
                current = criterion.level == level
                parts.append(
                    f'<tr{" class=current-level" if current else ""}><th scope="row">'
                    f"{criterion.level} · {e(PRIORITY_LABELS.get(criterion.level, 'Unknown'))}"
                    f"{' (current)' if current else ''}</th><td>{e(criterion.criterion)}</td></tr>"
                )
            parts.append("</tbody></table></div></details>")
        if item.evidence_refs:
            parts.append("<details><summary>Source records and method</summary><ul>")
            for ref in item.evidence_refs[:30]:
                target = resolve_ref(ref)
                parts.append(
                    f'<li><a href="{e(target)}">{e(ref)}</a></li>'
                    if target
                    else f"<li>{e(ref)}</li>"
                )
            parts.append(
                f'</ul><p>Metric <code>{e(item.metric_id)}</code> · rubric {e(item.rubric_version)}. <a href="#evidence-explorer" data-explorer-section="priorities" data-explorer-search="{e(item.metric_id)}">Browse this complete assessment</a>.</p></details>'
            )
        parts.append("</div></details>")
        return "".join(parts)

    out.extend(metric(item) for item in attention)
    if not attention:
        out.append(
            '<p class="priority-empty">No measured metric is rated 1–3. Check the information gaps below before drawing conclusions.</p>'
        )
    if positive:
        out.append(
            f'<details class="priority-secondary"><summary>Good practices and smaller improvements ({len(positive)})</summary>'
        )
        out.extend(metric(item) for item in positive)
        out.append("</details>")
    if ungraded and include_ungraded:
        out.append(
            f'<details class="priority-secondary"><summary>Checks needing more information and context ({len(ungraded)})</summary>'
        )
        out.extend(metric(item) for item in ungraded)
        out.append("</details>")
    out.append(
        f'<p class="priority-footnote">Ratings apply to the named check and measured evidence. {ROLL_UP_NOTE if has_brief else NO_SCORE_NOTE} Code-quality priorities exclude recognized generated/vendor files; raw inventory retains them.</p></section>'
    )
    return "\n".join(out)
