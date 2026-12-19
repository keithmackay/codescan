"""Opening summary for the website assessment: scores, then what to fix first."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from html import escape
from typing import Any

from codespyglass.renderers.website_why import detail_included, detail_statement, why_html

SEVERITY_ORDER = ("critical", "serious", "moderate", "minor", "unknown")
_SEVERITY_WORDS = {
    "critical": "Must fix",
    "serious": "Strongly recommended",
    "moderate": "Fix when nearby",
    "minor": "Minor",
    "unknown": "Review",
}
_SCORE_TITLES = {
    "performance": "Performance",
    "accessibility": "Accessibility",
    "best-practices": "Best practices",
    "seo": "Search visibility",
}
VISIBLE_FIXES = 5

WEBSITE_BRIEF_STYLE = """
.wb{margin:0 0 1.5rem}.wb h2{margin-top:0}.wb-scores{display:grid;grid-template-columns:repeat(auto-fit,minmax(9.5rem,1fr));gap:.6rem;margin:.8rem 0;padding:0;list-style:none}
.wb-scores li{padding:.7rem .8rem;border:1px solid #d7e0e8;border-radius:10px;background:#fff;border-top:5px solid #6b7785}
.wb-scores li.s-good{border-top-color:#176b52}.wb-scores li.s-mid{border-top-color:#c79a12}.wb-scores li.s-low{border-top-color:#8e2b24}
.wb-scores strong{display:block;font-size:1.9rem;line-height:1.1}.wb-scores span{display:block;font-size:.85rem}.wb-scores small{display:block;color:#536477;font-size:.75rem}
.wb-cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(17rem,1fr));gap:.8rem}
.wb-panel{padding:.7rem 1rem;border:1px solid #d7e0e8;border-radius:10px;background:#fff;border-top:4px solid #176b52}.wb-panel.risk{border-top-color:#8e2b24}
.wb-panel h3{margin:.1rem 0 .4rem}.wb-panel ul{margin:0;padding-left:1.1rem}
.wb-fixes{list-style:none;margin:.5rem 0;padding:0}.wb-fixes>li{margin:.4rem 0;border:1px solid #d7e0e8;border-left:6px solid #6b7785;border-radius:10px;background:#fff}
.wb-fixes>li.v-critical{border-left-color:#8e2b24}.wb-fixes>li.v-serious{border-left-color:#b9601a}.wb-fixes>li.v-moderate{border-left-color:#c79a12}
.wb-fixes details{border:0;padding:0;margin:0;background:none;box-shadow:none}
.wb-fixes summary{display:flex;gap:.7rem;align-items:center;padding:.6rem .8rem;cursor:pointer;list-style:none}.wb-fixes summary::-webkit-details-marker{display:none}
.wb-rank{flex:0 0 auto;width:1.8rem;height:1.8rem;border-radius:50%;background:#182536;color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:.85rem}
.wb-title{flex:1 1 auto;font-weight:650}.wb-tag{padding:.08rem .45rem;border-radius:999px;border:1px solid #d7e0e8;background:#f3f6f8;color:#536477;font-size:.72rem;font-weight:600;white-space:nowrap}
.wb-body{padding:0 .8rem .7rem 3.3rem;font-size:.92rem}.wb-body p{margin:.3rem 0}.wb-note{color:#536477;font-size:.84rem}
.wb-full{margin-top:1.6rem;border-top:3px solid #182536}.wb-full>summary{cursor:pointer;font-size:1.1rem;font-weight:700;padding:.7rem 0}
"""


def _e(value: object) -> str:
    return escape("" if value is None else str(value), quote=True)


def _measured(score: object) -> bool:
    """Only finite 0-100 numbers count; anything else stays unmeasured, never green."""
    return (
        isinstance(score, int | float)
        and not isinstance(score, bool)
        and 0 <= score <= 100  # range first: huge ints overflow isfinite
        and math.isfinite(score)
    )


def _score_class(score: Any) -> str:
    if not _measured(score):
        return ""
    return "s-good" if score >= 90 else "s-mid" if score >= 50 else "s-low"


def build_website_brief(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Order upstream findings by severity; no combined score is invented."""
    runs = [run for run in payload.get("runs") or [] if isinstance(run, Mapping)]
    scores = []
    fixes = []
    for run in runs:
        label = str(run.get("label") or run.get("tool_id") or "Tool")
        for key, value in (run.get("scores") or {}).items():
            scores.append(
                {"id": key, "title": _SCORE_TITLES.get(key, key), "score": value, "source": label}
            )
        for finding in run.get("findings") or []:
            if not isinstance(finding, Mapping):
                continue
            severity = str(finding.get("severity") or "unknown")
            fixes.append(
                {
                    "title": finding.get("title") or finding.get("id"),
                    "description": finding.get("description"),
                    "severity": severity if severity in SEVERITY_ORDER else "unknown",
                    "affected_elements": finding.get("affected_elements"),
                    "help_url": finding.get("help_url"),
                    "source": label,
                    "finding": finding,
                }
            )
    fixes.sort(
        key=lambda fix: (
            SEVERITY_ORDER.index(fix["severity"]),
            -(fix["affected_elements"] if isinstance(fix["affected_elements"], int) else 0),
            str(fix["title"]),
        )
    )
    measured = [s for s in scores if _measured(s["score"])]
    return {
        "scores": scores,
        "strengths": [
            f"{s['title']} scores {s['score']:.0f}" for s in measured if s["score"] >= 90
        ],
        "risks": [f"{s['title']} scores {s['score']:.0f}" for s in measured if s["score"] < 50],
        "severity_counts": dict(Counter(fix["severity"] for fix in fixes)),
        "fixes": [{**fix, "rank": rank} for rank, fix in enumerate(fixes, 1)],
        "incomplete": [
            f"{run.get('label') or run.get('tool_id')}: {run.get('reason') or run.get('status')}"
            for run in runs
            if run.get("status") != "completed"
        ],
    }


def _fix(fix: Mapping[str, Any], safe_url: Any) -> str:
    link = safe_url(fix.get("help_url"), help_link=True)
    affected = fix.get("affected_elements")
    return (
        f'<li class="v-{_e(fix["severity"])}"><details><summary>'
        f'<span class="wb-rank">{_e(fix["rank"])}</span>'
        f'<span class="wb-title">{_e(fix["title"])}</span>'
        f'<span class="wb-tag">{_e(_SEVERITY_WORDS[str(fix["severity"])])}</span>'
        f'<span class="wb-tag">{_e(fix["source"])}</span></summary>'
        f'<div class="wb-body"><p>{_e(fix.get("description"))}</p>'
        + (f"<p>{_e(affected)} affected element(s).</p>" if isinstance(affected, int) else "")
        + why_html(fix.get("finding") or {})
        + (
            f'<p><a href="{_e(link)}" target="_blank" rel="noopener noreferrer">How to fix this</a></p>'
            if link
            else ""
        )
        + "</div></details></li>"
    )


def render_website_brief(payload: Mapping[str, Any], safe_url: Any) -> str:
    brief = build_website_brief(payload)
    fixes: Sequence[Mapping[str, Any]] = brief["fixes"]
    scores = "".join(
        f'<li class="{_score_class(s["score"])}"><strong>'
        f"{_e(format(s['score'], '.0f') if _measured(s['score']) else '–')}</strong>"
        f"<span>{_e(s['title'])}</span><small>{_e(s['source'])} · 0–100</small></li>"
        for s in brief["scores"]
    )
    counts = brief["severity_counts"]
    count_text = ", ".join(
        f"{counts[level]} {level}" for level in SEVERITY_ORDER if counts.get(level)
    )
    good = "".join(f"<li>{_e(item)}</li>" for item in brief["strengths"])
    risk = "".join(
        f"<li>{_e(item)}</li>"
        for item in [
            *brief["risks"],
            *(
                f"{fix['title']} ({fix['severity']})"
                for fix in fixes
                if fix["severity"] in {"critical", "serious"}
            ),
        ][:5]
    )
    first = "".join(_fix(fix, safe_url) for fix in fixes[:VISIBLE_FIXES])
    rest = fixes[VISIBLE_FIXES:]
    more = (
        f"<details><summary>Show {len(rest)} more</summary>"
        f'<ol class="wb-fixes">{"".join(_fix(fix, safe_url) for fix in rest)}</ol></details>'
        if rest
        else ""
    )
    incomplete = "".join(f"<li>{_e(item)}</li>" for item in brief["incomplete"])
    statement = detail_statement(detail_included(payload))
    return (
        '<section class="wb" id="brief" aria-labelledby="wb-heading">'
        '<h2 id="wb-heading">At a glance</h2>'
        + (
            f'<ul class="wb-scores" aria-label="Upstream lab scores">{scores}</ul>'
            if scores
            else ""
        )
        + '<p class="wb-note">Separate upstream lab scores for one public page; there is no '
        "combined score, and an accessibility score does not establish conformance.</p>"
        '<div class="wb-cols">'
        f'<div class="wb-panel"><h3>What is good</h3><ul>{good or "<li>No score reached 90.</li>"}</ul></div>'
        f'<div class="wb-panel risk"><h3>Biggest risks</h3><ul>{risk or "<li>No low score or serious finding was reported.</li>"}</ul></div>'
        "</div>"
        '<h3 id="wb-fix-heading">Fix in this order</h3>'
        + (
            f'<p class="wb-note">{len(fixes)} automated finding(s): {_e(count_text)}. Ordered by '
            "severity, then by number of affected elements. Open a fix to see why it was "
            "flagged for this site.</p>"
            f'<ol class="wb-fixes">{first}</ol>{more}'
            if fixes
            else '<p class="wb-note">No automated finding was reported.</p>'
        )
        + (f'<p class="wb-note">{_e(statement)}</p>' if statement else "")
        + (
            f"<details><summary>Checks that did not complete ({len(brief['incomplete'])})</summary>"
            f"<ul>{incomplete}</ul></details>"
            if incomplete
            else ""
        )
        + "</section>"
    )
