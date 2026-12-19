"""report.md for a website assessment: the fix order with why each fix was flagged."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from codespyglass.renderers.markdown_text import escape_markdown, inline_code
from codespyglass.renderers.website import _CATEGORIES, _LABELS, _STATUS_LABELS, _safe_url, _score
from codespyglass.renderers.website_brief import _SEVERITY_WORDS, build_website_brief
from codespyglass.renderers.website_why import detail_included, detail_statement, why_markdown

_MAX_MANUAL = 50


def _md(value: object) -> str:
    return escape_markdown("" if value is None else str(value))


def _rows(value: object) -> list[Mapping[str, Any]]:
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def render_website_markdown(payload: Mapping[str, Any]) -> str:
    """Readable text companion to report.html; results.json keeps the full data."""
    target = payload.get("target")
    url = target.get("url") if isinstance(target, Mapping) else None
    status = payload.get("status")
    status_label = (
        _STATUS_LABELS.get(status, "Status unknown")
        if isinstance(status, str)
        else "Status unknown"
    )
    lines = [
        "# CodeSpyglass website assessment",
        "",
        f"- Page: {inline_code(str(url)) if isinstance(url, str) else 'Not recorded'}",
        f"- Device: {_md(payload.get('device', 'Not recorded'))}",
        f"- Status: {_md(status_label)}",
        f"- Finished: {_md(payload.get('finished_at', 'Not recorded'))}",
    ]
    statement = detail_statement(detail_included(payload))
    if statement:
        lines.append(f"- Finding detail: {_md(statement)}")
    lines += [
        "",
        (
            "One public page without a signed-in session. Automated checks find review "
            "candidates; they do not establish accessibility conformance. report.html and "
            "results.json hold the complete data."
        ),
        "",
        "## Scores",
        "",
        "Separate upstream lab scores on a 0-100 scale; there is no combined score.",
        "",
        "| Check | Status | " + " | ".join(_CATEGORIES.values()) + " |",
        "|---|---|" + "---|" * len(_CATEGORIES),
    ]
    runs = _rows(payload.get("runs"))
    for run in runs:
        label = run.get("label", _LABELS.get(str(run.get("tool_id")), "Tool"))
        state = run.get("status")
        state_label = (
            _STATUS_LABELS.get(state, "Status unknown")
            if isinstance(state, str)
            else "Status unknown"
        )
        raw_scores = run.get("scores")
        scores: Mapping[str, Any] = raw_scores if isinstance(raw_scores, Mapping) else {}
        cells = (
            ["Rule findings; no numeric score"] + [""] * (len(_CATEGORIES) - 1)
            if run.get("tool_id") == "axe" and not scores
            else [_score(scores.get(category)) for category in _CATEGORIES]
        )
        lines.append("| " + " | ".join(_md(cell) for cell in [label, state_label, *cells]) + " |")
    if not runs:
        lines.append("| No tool runs were supplied. |" + " |" * (len(_CATEGORIES) + 1))
    brief = build_website_brief(payload)
    lines += ["", "## Fix in this order", ""]
    if not brief["fixes"]:
        lines.append(
            "No automated finding was reported. Check each tool's status; this is not a clean "
            "bill of health."
        )
    for fix in brief["fixes"]:
        severity = str(fix["severity"])
        head = (
            f"{fix['rank']}. **{_md(fix['title'])}** "
            f"({_md(_SEVERITY_WORDS.get(severity, 'Review'))} · {_md(fix['source'])})"
        )
        if fix.get("description"):
            head += f" — {_md(fix['description'])}"
        affected = fix.get("affected_elements")
        if type(affected) is int and affected >= 0:
            head += f" {affected} affected element(s)."
        link = _safe_url(fix.get("help_url"), help_link=True)
        if link:
            head += f" [How to fix this](<{link}>)"
        lines.append(head)
        finding = fix.get("finding")
        lines += why_markdown(finding if isinstance(finding, Mapping) else {})
    manual = [(run, row) for run in runs for row in _rows(run.get("manual_checks"))][:_MAX_MANUAL]
    if manual:
        lines += ["", "## Tool checks that need human review", ""]
        for run, row in manual:
            lines.append(
                f"- {_md(row.get('title') or row.get('id'))} "
                f"({_md(run.get('label', _LABELS.get(str(run.get('tool_id')), 'Tool')))})"
            )
    incomplete = brief["incomplete"]
    if incomplete:
        lines += ["", "## Checks that did not complete", ""]
        lines += [f"- {_md(item)}" for item in incomplete]
    limitations = payload.get("limitations")
    if isinstance(limitations, list) and limitations:
        lines += ["", "## Limits", ""]
        lines += [f"- {_md(item)}" for item in limitations[:50]]
    return "\n".join(lines) + "\n"
