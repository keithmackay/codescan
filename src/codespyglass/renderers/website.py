"""Standalone, offline public-website results with attributed tool evidence."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from html import escape
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from codespyglass.renderers.report_header import (
    REPORT_HEADER_STYLE,
    TAGLINE_MARKUP,
    source_scan_date_label,
)
from codespyglass.renderers.website_brief import WEBSITE_BRIEF_STYLE, render_website_brief
from codespyglass.renderers.website_why import (
    WHY_STYLE,
    detail_included,
    detail_statement,
    why_html,
)
from codespyglass.report_links import SiblingReportLink, render_sibling_links
from codespyglass.run_contact import RunContactError, mailto_href, parse_run_contact

_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f3f6f8;color:#173047;font:16px/1.55 system-ui,sans-serif}main{max-width:1160px;margin:auto;padding:1rem}h2{margin:.6rem 0;font-size:1.45rem}h3{margin:.3rem 0;font-size:1.12rem}h4{margin:.25rem 0}a{color:#075985;text-underline-offset:.16em}a:focus-visible,summary:focus-visible,[tabindex]:focus-visible{outline:3px solid #b76b00;outline-offset:3px}section{margin:1rem 0}p{margin:.45rem 0}.lead,.note{padding:.8rem 1rem;border-left:4px solid #64748b;background:#eaf0f5}.note{font-size:.88rem}.cards{display:flex;flex-wrap:wrap;gap:.65rem}.card,.run,.finding{border:1px solid #bfccd6;border-radius:7px;background:white;padding:.85rem;min-width:0}.card{flex:1 1 170px}.card strong{display:block;font-size:1.45rem}.run{margin:.9rem 0}.run-meta{font-size:.87rem;color:#40586b}.status,.severity{display:inline-block;padding:.15rem .45rem;border:1px solid #64748b;border-radius:4px;font-size:.8rem;font-weight:700;margin:.15rem .4rem .15rem 0}.status-incomplete{color:#78350f;background:#fff3d2;border-color:#b45309}.severity-urgent{color:#7f1d1d;background:#fee2e2;border-color:#b91c1c}.severity-review{color:#7c2d12;background:#ffedd5;border-color:#c2410c}.finding{margin:.65rem 0}.finding p,.finding li{font-size:.9rem}code{font-size:.85em;overflow-wrap:anywhere}details{padding:.6rem .75rem;border:1px solid #c7d2db;border-radius:6px;margin:.65rem 0;background:#fff}summary{cursor:pointer;font-weight:650;min-height:24px}.table-wrap{max-width:100%;overflow:auto}table{border-collapse:collapse;width:100%;font-size:.87rem}caption{text-align:left;font-weight:700;padding:.4rem 0}th,td{border:1px solid #c7d2db;padding:.45rem;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:#edf2f6}dl{display:grid;grid-template-columns:minmax(120px,.45fr) minmax(0,1fr);gap:.3rem .7rem}dt{font-weight:650}dd{margin:0}li{margin:.25rem 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.8rem}footer{font-size:.82rem;color:#40586b;margin-top:1.2rem}main :is(p,li,dd,h2,h3,h4){overflow-wrap:anywhere}.skip{position:absolute;left:-9999px}.skip:focus{left:1rem;top:1rem;z-index:10;background:#fff;padding:.5rem}.empty{color:#40586b}@media(max-width:600px){main{padding:.7rem}.run{padding:.65rem}dl{grid-template-columns:1fr}dd{margin-bottom:.3rem}.card{flex-basis:130px}.table-wrap table{min-width:380px}}@media print{body{background:#fff}.run,.finding{break-inside:avoid}.table-wrap{overflow:visible}.report-header{background:#fff!important;color:#173047!important}.report-header :is(h1,p,span,a,address){color:#173047!important}details{break-inside:avoid}}
"""
_STATUS_LABELS = {
    "completed": "Completed",
    "partial": "Partial — check the limits",
    "failed": "Could not complete",
    "unavailable": "Unavailable",
    "skipped": "Not run",
}
_LABELS = {
    "lighthouse": "Local Lighthouse",
    "axe": "axe-core accessibility",
    "pagespeed": "Google PageSpeed Insights",
}
_CATEGORIES = {
    "performance": "Performance",
    "accessibility": "Accessibility",
    "best-practices": "Best practices",
    "seo": "Search visibility (SEO)",
}
_METRIC_LABELS = {
    "first-contentful-paint": "First visible content",
    "largest-contentful-paint": "Largest visible content",
    "speed-index": "Visual loading speed",
    "total-blocking-time": "Time the page was blocked",
    "cumulative-layout-shift": "Unexpected layout movement",
}


def _e(value: object) -> str:
    text = (
        str(value if value is not None else "Not recorded")
        .encode("utf-8", errors="replace")
        .decode("utf-8")
    )
    return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "\ufffd", text), quote=True)


def _object(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _rows(value: object) -> list[Mapping[str, Any]]:
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def _number(value: object) -> str:
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or abs(value) > 2**53 - 1
        or not math.isfinite(value)
    ):
        return "Not measured"
    if isinstance(value, int):
        return f"{value:,}"
    if value and abs(value) < 0.001:
        return f"{value:.3g}"
    return f"{value:,.3f}".rstrip("0").rstrip(".")


def _safe_url(value: object, *, help_link: bool = False) -> str | None:
    if (
        not isinstance(value, str)
        or len(value) > 2048
        or any(ord(c) < 33 or ord(c) > 126 for c in value)
        or "\\" in value
    ):
        return None
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or parsed.port not in {None, 80, 443}
        ):
            return None
        if help_link and (
            parsed.scheme != "https"
            or parsed.hostname
            not in {
                "dequeuniversity.com",
                "developer.chrome.com",
                "web.dev",
                "developers.google.com",
                "www.w3.org",
                "w3c.github.io",
            }
        ):
            return None
    except ValueError:
        return None
    return urlunsplit(parsed)


def _list(value: object) -> str:
    if not isinstance(value, list) or not value:
        return '<p class="empty">None supplied.</p>'
    return "<ul>" + "".join("<li>" + _e(item) + "</li>" for item in value) + "</ul>"


def _score(value: object) -> str:
    return (
        _number(value) + " / 100"
        if not isinstance(value, bool)
        and isinstance(value, int | float)
        and 0 <= value <= 100
        and math.isfinite(value)
        else "Not measured"
    )


def _structured(value: object, depth: int = 0) -> str:
    """Friendly normalized metadata; full JSON remains separately available."""
    if depth > 6:
        return '<p class="empty">Additional nested data is in the complete JSON below.</p>'
    if isinstance(value, Mapping):
        if not value:
            return '<p class="empty">No measurements supplied.</p>'
        return (
            "<dl>"
            + "".join(
                "<dt>"
                + _e(str(key).replace("_", " "))
                + "</dt><dd>"
                + _structured(item, depth + 1)
                + "</dd>"
                for key, item in value.items()
            )
            + "</dl>"
        )
    if isinstance(value, list):
        return (
            "<ul>"
            + "".join("<li>" + _structured(item, depth + 1) + "</li>" for item in value[:200])
            + "</ul>"
            + ("<p>More records are in the complete JSON below.</p>" if len(value) > 200 else "")
        )
    return _e("Unknown / unavailable" if value is None else value)


def _finding(row: Mapping[str, Any], tool: str, *, manual: bool = False) -> str:
    severity = row.get("severity", row.get("impact", "unknown"))
    severity = severity if isinstance(severity, str) else "unknown"
    style = (
        "urgent"
        if severity in {"critical"}
        else "review"
        if severity in {"serious", "high"}
        else ""
    )
    identity = row.get("id", row.get("rule_id", "Not recorded"))
    heading = row.get("title", row.get("description", "Review this finding"))
    out = [
        '<article class="finding">',
        "<h3>" + _e(heading) + "</h3>",
        '<p><span class="severity severity-'
        + style
        + '">'
        + _e(
            "Human review needed"
            if manual
            else "Review needed"
            if severity == "unknown"
            else severity
        )
        + "</span><strong>"
        + _e(tool)
        + "</strong> · Rule <code>"
        + _e(identity)
        + "</code></p>",
    ]
    if row.get("description"):
        out.append("<p>" + _e(row["description"]) + "</p>")
    affected = row.get("affected_elements")
    if type(affected) is int and affected >= 0:
        out.append("<p>Affected elements recorded: " + _number(affected) + ".</p>")
    selectors = row.get("selectors")
    if isinstance(selectors, list) and selectors:
        out.append(
            "<details><summary>Where to investigate on the page</summary><p>Structural selector hints may match more than one element. IDs, class names and attribute values are omitted from these hints.</p><ul>"
            + "".join("<li><code>" + _e(selector) + "</code></li>" for selector in selectors)
            + "</ul></details>"
        )
    out.append(why_html(row))
    url = _safe_url(row.get("help_url"), help_link=True)
    if url:
        out.append(
            '<p><a href="'
            + _e(url)
            + '" target="_blank" rel="noopener noreferrer">Rule explanation and repair guidance</a></p>'
        )
    out.append("</article>")
    return "".join(out)


def _detail_note(payload: Mapping[str, Any]) -> str:
    statement = detail_statement(detail_included(payload))
    return (
        '<p class="note" id="finding-detail-note"><strong>Finding detail:</strong> '
        + _e(statement)
        + "</p>"
        if statement
        else ""
    )


def _header(
    payload: Mapping[str, Any], target: str, sibling_links: Sequence[SiblingReportLink] = ()
) -> str:
    try:
        contact = parse_run_contact(payload.get("run_contact"))
    except (RunContactError, TypeError):
        contact = None
    address = ""
    if contact:
        address = (
            '<address class="report-header-contact"><span class="report-header-contact-label">Run contact</span><span>'
            + _e(contact.name)
            + '</span><a href="'
            + _e(mailto_href(contact.email))
            + '">'
            + _e(contact.email)
            + "</a>"
            + ("<span>" + _e(contact.phone) + "</span>" if contact.phone else "")
            + "</address>"
        )
    return (
        '<header class="report-header"><div class="report-header-inner"><div><h1>'
        + _e(target)
        + '</h1><p class="report-header-date">'
        + _e(source_scan_date_label(payload.get("finished_at"), payload.get("started_at")))
        + '</p></div><div class="report-header-side"><p class="report-header-title">CodeSpyglass website assessment</p>'
        + TAGLINE_MARKUP
        + address
        + "</div>"
        + '<nav class="report-header-pages" aria-label="Website report"><a href="#main">Assessment</a><a href="#complete-data">Inspect complete data</a><a href="results.json" download>Download JSON</a>'
        + render_sibling_links(sibling_links)
        + "</nav></div></header>"
    )


def render_website_report(
    payload: dict[str, Any], sibling_links: Sequence[SiblingReportLink] = ()
) -> str:
    """Render normalized website evidence without assigning repository grades."""
    runs = _rows(payload.get("runs"))
    target = _object(payload.get("target")).get("url", "Target not recorded")
    target_text = str(target)
    findings = [(run, finding) for run in runs for finding in _rows(run.get("findings"))]
    manual = [(run, finding) for run in runs for finding in _rows(run.get("manual_checks"))]
    completed = sum(run.get("status") == "completed" for run in runs)
    status = payload.get("status")
    label = (
        _STATUS_LABELS.get(status, "Status unknown")
        if isinstance(status, str)
        else "Status unknown"
    )
    out = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,"><title>CodeSpyglass website assessment</title><style>'
        + REPORT_HEADER_STYLE
        + _STYLE
        + WEBSITE_BRIEF_STYLE
        + WHY_STYLE
        + '</style></head><body><a class="skip" href="#main">Skip to assessment</a>',
        _header(payload, target_text, sibling_links),
        '<main id="main">'
        + render_website_brief(payload, _safe_url)
        + '<details class="wb-full" id="full-detail"><summary>Show the full assessment</summary>'
        "<h2>What was tested</h2>",
        '<p class="lead">One public page, without a signed-in session. Automated checks find review candidates; they do not establish accessibility conformance, production reliability or whether people can complete their tasks.</p>',
        "<p><strong>"
        + _e(label)
        + "</strong> · Device: "
        + _e(payload.get("device", "Not recorded"))
        + "</p>",
        _detail_note(payload),
        '<div class="cards"><div class="card"><strong>'
        + str(completed)
        + " / "
        + str(len(runs))
        + '</strong>selected checks completed</div><div class="card"><strong>'
        + str(len(findings))
        + '</strong>reported automated findings</div><div class="card"><strong>'
        + str(len(manual))
        + "</strong>tool checks needing human review</div></div>",
    ]
    safe_target = _safe_url(target)
    if safe_target:
        out.append(
            '<p><a href="'
            + _e(safe_target)
            + '" target="_blank" rel="noopener noreferrer">Open the assessed public page</a></p>'
        )
    out.append(
        '<h2>Scores at a glance</h2><p>Separate upstream lab scores, on a 0–100 scale. There is no combined score; accessibility scores do not establish conformance. axe-core reports rule findings rather than a numeric grade.</p><div class="table-wrap" tabindex="0" role="group" aria-label="Separate upstream category scores"><table><caption>Each row is a separate measurement</caption><thead><tr><th scope="col">Check</th><th scope="col">Status</th><th scope="col">Performance</th><th scope="col">Accessibility</th><th scope="col">Best practices</th><th scope="col">SEO</th></tr></thead><tbody>'
    )
    for run in runs:
        state = run.get("status")
        state_label = (
            _STATUS_LABELS.get(state, "Status unknown")
            if isinstance(state, str)
            else "Status unknown"
        )
        out.append(
            '<tr><th scope="row">'
            + _e(run.get("label", _LABELS.get(str(run.get("tool_id")), "Tool")))
            + "</th><td>"
            + _e(state_label)
            + "</td>"
        )
        if run.get("tool_id") == "axe" and not run.get("scores"):
            out.append('<td colspan="4">Rule findings; no numeric score</td>')
        else:
            scores = _object(run.get("scores"))
            out.extend(
                "<td>" + _e(_score(scores.get(category))) + "</td>" for category in _CATEGORIES
            )
        out.append("</tr>")
    if not runs:
        out.append('<tr><td colspan="6">No tool runs were supplied.</td></tr>')
    out.append("</tbody></table></div>")
    out += [
        "<h2>What to review first</h2>",
        "<p>Start with higher-impact findings, confirm them on the page, then repair and retest the affected task. Tool impact labels are not confirmed business-risk ratings. The same underlying issue can appear in more than one tool; counts are not deduplicated.</p>",
    ]
    rank = {
        "critical": 0,
        "serious": 1,
        "high": 1,
        "moderate": 2,
        "medium": 2,
        "minor": 3,
        "low": 3,
    }
    ordered = sorted(
        findings, key=lambda item: rank.get(str(item[1].get("severity", "unknown")), 4)
    )
    for index, (run, finding) in enumerate(ordered):
        if index == 3:
            out.append(
                "<details><summary>More reported findings (" + str(len(ordered) - 3) + ")</summary>"
            )
        out.append(
            _finding(finding, str(run.get("label", _LABELS.get(str(run.get("tool_id")), "Tool"))))
        )
    if len(ordered) > 3:
        out.append("</details>")
    if not findings:
        out.append(
            '<p class="note">No automated finding records are available. Check each tool\'s completion and coverage below; this is not a clean bill of health.</p>'
        )
    out += [
        "<h2>Results by tool</h2>",
        "<p>Category scores retain the upstream <strong>0–100</strong> scale. They are not CodeSpyglass repository five-point grades. No overall website score is calculated, and local Lighthouse and hosted PageSpeed results are never averaged.</p>",
    ]
    for run in runs:
        tool = str(run.get("tool_id", "unknown"))
        tool_label = str(run.get("label", _LABELS.get(tool, "Tool")))
        state = run.get("status")
        state_label = (
            _STATUS_LABELS.get(state, "Status unknown")
            if isinstance(state, str)
            else "Status unknown"
        )
        out.append(
            '<section class="run"><h3>'
            + _e(tool_label)
            + '</h3><p><span class="status'
            + ("" if state == "completed" else " status-incomplete")
            + '">'
            + _e(state_label)
            + '</span> <span class="run-meta">'
            + _e("Hosted Google lab" if tool == "pagespeed" else "Local browser check")
            + " · Version "
            + _e(run.get("version", "Not recorded"))
            + "</span></p>"
        )
        if run.get("reason"):
            out.append('<p class="note">' + _e(run["reason"]) + "</p>")
        if run.get("next_step"):
            out.append("<p><strong>Next step:</strong> " + _e(run["next_step"]) + "</p>")
        setup_help = _safe_url(run.get("help_url"), help_link=True)
        if setup_help:
            out.append(
                '<p><a href="' + _e(setup_help) + '">Setup and troubleshooting guidance</a></p>'
            )
        if run.get("failure_reason_code") or run.get("error_code") or run.get("provider_error"):
            out.append(
                "<details><summary>Connection or service details</summary>"
                + _structured(
                    {
                        "reason_code": run.get("failure_reason_code", run.get("error_code")),
                        "lighthouse_runtime_error_code": run.get("lighthouse_runtime_error_code"),
                        "lighthouse_page_load_error_code": run.get(
                            "lighthouse_page_load_error_code"
                        ),
                        "service_response": run.get("provider_error"),
                        "transport_error": run.get("transport_error"),
                    }
                )
                + "</details>"
            )
        scores = _object(run.get("scores"))
        score_cards = []
        for category, category_label in _CATEGORIES.items():
            value = scores.get(category)
            shown = _score(value)
            score_cards.append(
                '<div class="card"><strong>'
                + _e(shown)
                + "</strong>"
                + _e(category_label)
                + "</div>"
            )
        if scores or tool in {"lighthouse", "pagespeed"}:
            out.append('<div class="cards">' + "".join(score_cards) + "</div>")
        else:
            out.append(
                "<p>No numeric score is supplied by this tool; findings and incomplete checks are reported directly.</p>"
            )
        metrics = _object(run.get("metrics"))
        if metrics:
            out.append(
                '<div class="table-wrap" tabindex="0" role="group" aria-label="Tool measurements"><table><caption>Measured page behavior</caption><thead><tr><th scope="col">Measurement</th><th scope="col">Value</th><th scope="col">Unit</th></tr></thead><tbody>'
            )
            for key, raw in metrics.items():
                metric = _object(raw)
                value = metric.get("value") if metric else raw
                out.append(
                    '<tr><th scope="row">'
                    + _e(_METRIC_LABELS.get(str(key), str(key)))
                    + "</th><td>"
                    + _e(_number(value))
                    + "</td><td>"
                    + _e(metric.get("unit", "Tool-defined"))
                    + "</td></tr>"
                )
            out.append("</tbody></table></div>")
        out.append(
            "<details><summary>Environment and coverage, including blocked requests</summary>"
            + _structured(
                {
                    "mode": run.get("mode"),
                    "environment": run.get("environment"),
                    "coverage": run.get("coverage"),
                }
            )
            + "</details>"
        )
        if "field_data" in run:
            out.append(
                "<h4>Real-user field data — separate from this lab run</h4><p>Page and origin records have different scope. Missing data is unknown, not a poor score. Source periods and native percentile units are retained below; no lab/field score is blended.</p>"
                + _structured(run["field_data"])
            )
        if run.get("limitations"):
            out.append(
                "<details open><summary>Limits of this check</summary>"
                + _list(run["limitations"])
                + "</details>"
            )
        out.append("</section>")
    out.append(
        "<h2>What still needs human review</h2><p>Automated results cover only the captured page and state. Test representative users and important journeys, including states this run did not open.</p>"
    )
    out.append(
        _list(
            [
                "Complete key tasks with a keyboard, including visible focus, dialogs and error recovery.",
                "Check screen-reader names, reading order, form instructions and changing content.",
                "Check zoom/reflow, text readability and meaningful image/media alternatives.",
                "Observe representative users completing the most important tasks on mobile and desktop.",
                "Review sign-in, payment, consent and other pages or states outside this unauthenticated snapshot.",
            ]
        )
    )
    for run, finding in manual:
        out.append(_finding(finding, str(run.get("label", "Tool")), manual=True))
    out.append("<h2>What is missing or limited</h2>" + _list(payload.get("limitations")))
    serialized = json.dumps(payload, ensure_ascii=True, indent=2, allow_nan=False)
    inert = serialized.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    out.append(
        '<section id="complete-data"><h2>Complete scan data</h2><p>The normalized JSON is included in this report. <a href="results.json" download>Download the sibling JSON file</a>; keep it with this HTML when sharing.</p><details><summary>Inspect all normalized data</summary>'
        + _structured(payload)
        + "</details><details><summary>Read complete JSON</summary><pre>"
        + escape(serialized)
        + '</pre></details><script id="codespyglass-website-data" type="application/json">'
        + inert
        + "</script></section>"
    )
    out.append(
        "</details><footer>Source tools retain their own versions, rules and licenses. Lighthouse/Playwright: Apache-2.0; axe-core: MPL-2.0; browser and dependency notices also apply. Google PageSpeed is a hosted service. No report assets are loaded from external servers.</footer></main></body></html>"
    )
    return "".join(out)
