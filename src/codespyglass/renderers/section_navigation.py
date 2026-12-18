"""A conservative color summary of existing ratings, never a blended score."""

from __future__ import annotations

from collections.abc import Sequence
from html import escape

from codespyglass.priorities import PRIORITY_LABELS, PriorityAssessment

NAVIGATION_STYLE = """
.toolbar a.section-link{display:inline-flex;align-items:center;gap:.4rem;min-height:32px;box-sizing:border-box;border:1px solid transparent;font-weight:650;text-decoration:none}
.toolbar a.section-link.priority-1{background:#b91c1c;color:#fff;border-color:#991b1b}
.toolbar a.section-link.priority-2{background:#fb923c;color:#431407;border-color:#c2410c}
.toolbar a.section-link.priority-3{background:#facc15;color:#422006;border-color:#a16207}
.toolbar a.section-link.priority-4{background:#bbf7d0;color:#14532d;border-color:#15803d}
.toolbar a.section-link.priority-5{background:#15803d;color:#fff;border-color:#166534}
.toolbar a.section-link.priority-unknown{background:#e9edf1;color:#34485b;border-color:#a8b1bd}
.toolbar a.section-link:hover{text-decoration:underline}.toolbar a.section-link:focus-visible{outline:3px solid #075985;outline-offset:3px}
.nav-grade{border:1px solid currentColor;border-radius:50%;min-width:1.3em;line-height:1.3;text-align:center;font-size:.8em}
.nav-rating-help{font-size:.78rem;color:#526579;margin:.1rem 0 .65rem}.nav-sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}
"""


def _highest_priority(
    priorities: Sequence[PriorityAssessment], metric_ids: frozenset[str] | None = None
) -> int | None:
    levels = [
        row.level
        for row in priorities
        if row.kind != "context"
        and row.level is not None
        and (metric_ids is None or row.metric_id in metric_ids)
    ]
    return min(levels) if levels else None


def render_report_navigation(
    priorities: Sequence[PriorityAssessment],
    *,
    has_action_plan: bool = False,
    has_external_tools: bool = False,
) -> str:
    """Color only sections that contain existing, explicitly rated metrics.

    Composition and contribution histories are descriptive. Extra native tools
    retain upstream severities and cannot silently become CodeSpyglass grades.
    """
    all_grade = _highest_priority(priorities)
    action_grade = _highest_priority(
        priorities,
        frozenset({"dependencies.known_advisories", "security.secret_files"}),
    )
    links: list[tuple[str, str, int | None, bool]] = [
        ("#what-it-is", "Composition", None, False),
        ("#developer-activity", "Developers", None, False),
        ("#summary", "Analysis", all_grade, False),
    ]
    if has_action_plan:
        links.append(("remediation.html", "Action plan", action_grade, False))
    if has_external_tools:
        links.append(("#external-tools", "Extra checks", None, False))
    links.extend(
        [
            ("#what-is-missing", "What is missing", None, False),
            ("evidence.html", "Complete evidence", None, False),
            ("#technical-evidence", "Technical evidence", all_grade, False),
            ("#analyzers", "Check status", None, False),
            ("#scope", "Scan scope", None, False),
            ("#scoring", "Rating guide", None, False),
            ("files.csv", "File inventory", None, False),
            ("results.json", "Download JSON", None, True),
        ]
    )
    out = ['<nav class="toolbar" aria-label="Report navigation">']
    for href, label, level, download in links:
        grade_class = str(level) if level is not None else "unknown"
        title = (
            f"{level} — {PRIORITY_LABELS[level]}. Most urgent rated metric in this section; "
            "unrated evidence is not treated as a good result."
            if level is not None
            else "Not graded. This section is descriptive or has no applicable section rating."
        )
        badge = (
            f'<span class="nav-grade">{level}<span class="nav-sr-only"> — '
            f"{escape(PRIORITY_LABELS[level])}</span></span>"
            if level is not None
            else '<span class="nav-sr-only"> — Not graded</span>'
        )
        out.append(
            f'<a class="section-link priority-{grade_class}" href="{href}" '
            f'title="{escape(title, quote=True)}"'
            + (" download" if download else "")
            + f">{label}{badge}</a>"
        )
    out.extend(
        [
            "</nav>",
            (
                '<p class="nav-rating-help">Section colors show the most urgent rated metric. '
                "Grey means not graded.</p>"
            ),
        ]
    )
    return "".join(out)
