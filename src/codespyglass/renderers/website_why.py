"""'Why this was flagged for this site' blocks for website findings (HTML and Markdown).

Inputs come from results.json, which may be old (no such fields) or edited, so every
value is re-validated, bounded and escaped here; nothing is trusted because the runner
produced it.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from html import escape
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from codespyglass.renderers.markdown_text import escape_markdown, inline_code
from codespyglass.web_why import THRESHOLD_URL, format_value, safe_display_value

WHY_HEADING = "Why this was flagged for this site"
WHY_STYLE = """
.why{margin:.55rem 0;padding:.5rem .75rem;border-left:4px solid #475569;background:#f4f7fa;border-radius:0 6px 6px 0;font-size:.9rem}
.why h4{margin:.1rem 0 .3rem;font-size:.95rem}.why p{margin:.25rem 0}.why ul{margin:.2rem 0;padding-left:1.15rem}
.why li{margin:.15rem 0}.why code{overflow-wrap:anywhere;word-break:break-word}.why details{margin:.35rem 0;padding:.35rem .5rem}
.why-verdict{font-weight:650}.why-evidence pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:.2rem 0;font-size:.8rem}
"""

_CHECK_ID = re.compile(r"[a-z0-9-]{1,80}\Z")
_UNITS = {"ms", "unitless", "bytes", "elements"}
_METRIC_SAVINGS = ("FCP", "LCP", "TBT", "CLS", "INP")
_ITEM_NUMBERS = (
    ("layout_shift_score", "layout shift score", "unitless"),
    ("wasted_ms", "potential saving", "ms"),
    ("wasted_bytes", "potential saving", "bytes"),
    ("transfer_size", "transfer size", "bytes"),
    ("total_bytes", "size", "bytes"),
    ("resource_size", "resource size", "bytes"),
    ("duration_ms", "duration", "ms"),
    ("start_time_ms", "started at", "ms"),
)
_MAX_ELEMENTS = 10
_MAX_CHECKS = 10
_MAX_ITEMS = 10


def _number(value: object) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return value if 0 <= value <= 2**53 - 1 and math.isfinite(value) else None


def _clean(value: object, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", " ", value[: limit * 4]).strip()
    if not text:
        return None
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _url(value: object) -> str | None:
    """Plain-text evidence URL: http(s), no credentials, query or fragment."""
    text = _clean(value, 300)
    if text is None or " " in text or "\\" in text:
        return None
    try:
        parsed = urlsplit(text)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
    except ValueError:
        return None
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))


def _check_ids(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    ids = [item for item in value[:50] if isinstance(item, str) and _CHECK_ID.fullmatch(item)]
    return list(dict.fromkeys(ids))[:_MAX_CHECKS]


def detail_included(payload: Mapping[str, Any]) -> bool | None:
    """True/False from results.json; None when the payload predates finding detail."""
    value = payload.get("finding_detail")
    if isinstance(value, Mapping) and isinstance(value.get("included"), bool):
        return bool(value["included"])
    return None


def detail_statement(state: bool | None) -> str | None:
    if state is True:
        return (
            "Page-specific evidence was included at the operator's request (element "
            "selectors, short HTML excerpts, resource URLs without query strings). Review "
            "it before sharing this report."
        )
    if state is False:
        return (
            "Page-specific evidence (element HTML, full selectors, resource URLs) was not "
            "collected for this report, so its absence does not mean nothing was found. "
            "Measured values, thresholds and failing check names are shown. Rerun with "
            "--finding-detail to include page evidence."
        )
    return None


def _measurement(finding: Mapping[str, Any]) -> dict[str, Any] | None:
    raw = finding.get("measurement")
    if not isinstance(raw, Mapping):
        return None
    unit = raw.get("unit") if raw.get("unit") in _UNITS else None
    value = _number(raw.get("value")) if unit else None
    shown = safe_display_value(raw.get("display_value")) or format_value(value, unit)
    threshold = None
    limit = raw.get("threshold")
    if isinstance(limit, Mapping) and value is not None:
        good = _number(limit.get("good_at_most"))
        if good is not None and limit.get("unit") == unit:
            device = limit.get("device") if limit.get("device") in {"mobile", "desktop"} else None
            threshold = {
                "good": good,
                "text": format_value(good, unit),
                "device": device,
                "linked": limit.get("source_url") == THRESHOLD_URL,
                "above": value > good,
            }
    savings = []
    saved_ms = _number(raw.get("savings_ms"))
    if saved_ms:
        savings.append(format_value(saved_ms, "ms"))
    saved_bytes = _number(raw.get("savings_bytes"))
    if saved_bytes:
        savings.append(format_value(saved_bytes, "bytes"))
    metric = []
    metric_raw = raw.get("metric_savings")
    if isinstance(metric_raw, Mapping):
        for key in _METRIC_SAVINGS:
            number = _number(metric_raw.get(key))
            if number:
                metric.append(f"{key} {format_value(number, 'unitless' if key == 'CLS' else 'ms')}")
    if not shown and not savings and not metric:
        return None
    return {"shown": shown, "threshold": threshold, "savings": savings, "metric": metric}


def _explanations(finding: Mapping[str, Any]) -> dict[str, str]:
    raw = finding.get("check_explanations")
    if not isinstance(raw, Mapping):
        return {}
    result = {}
    for key, text in list(raw.items())[:200]:
        cleaned = _clean(text, 300)
        if isinstance(key, str) and _CHECK_ID.fullmatch(key) and cleaned:
            result[key] = cleaned
    return result


def _evidence_rows(value: object) -> list[tuple[str, str]]:
    """(label, text) pairs for one evidence mapping, in a fixed order."""
    if not isinstance(value, Mapping):
        return []
    rows: list[tuple[str, str]] = []
    url = _url(value.get("url"))
    if url:
        rows.append(("Resource", url))
    selector = _clean(value.get("selector"), 300)
    if selector:
        rows.append(("Selector", selector))
    html = _clean(value.get("html"), 300)
    if html:
        rows.append(("HTML excerpt", html))
    summary = _clean(value.get("failure_summary"), 500)
    if summary:
        rows.append(("axe failure summary", summary))
    for key, label, unit in _ITEM_NUMBERS:
        number = _number(value.get(key))
        if number is not None:
            rows.append((label.capitalize(), format_value(number, unit) or str(number)))
    return rows


def _why_data(finding: Mapping[str, Any]) -> dict[str, Any] | None:
    measurement = _measurement(finding)
    explanations = _explanations(finding)
    elements = []
    raw_elements = finding.get("elements")
    for raw in raw_elements[:_MAX_ELEMENTS] if isinstance(raw_elements, list) else []:
        if not isinstance(raw, Mapping):
            continue
        element = {
            "selector": _clean(raw.get("selector"), 200),
            "any": _check_ids(raw.get("fix_any")),
            "all": _check_ids(raw.get("fix_all")),
            "evidence": _evidence_rows(raw.get("evidence")),
        }
        if element["selector"] or element["any"] or element["all"] or element["evidence"]:
            elements.append(element)
    items = []
    evidence = finding.get("evidence")
    raw_items = evidence.get("items") if isinstance(evidence, Mapping) else None
    for raw in raw_items[:_MAX_ITEMS] if isinstance(raw_items, list) else []:
        rows = _evidence_rows(raw)
        if rows:
            items.append(rows)
    total = _number(evidence.get("items_total")) if isinstance(evidence, Mapping) else None
    if not measurement and not elements and not items:
        return None
    return {
        "measurement": measurement,
        "elements": elements,
        "explanations": explanations,
        "items": items,
        "items_total": int(total) if total is not None else len(items),
    }


def _e(value: object) -> str:
    return escape(str(value), quote=True)


def _check_html(check: str, explanations: Mapping[str, str]) -> str:
    text = explanations.get(check)
    return "<li><code>" + _e(check) + "</code>" + (" — " + _e(text) if text else "") + "</li>"


def _evidence_html(rows: list[tuple[str, str]]) -> str:
    return (
        '<ul class="why-evidence">'
        + "".join(
            "<li>"
            + _e(label)
            + ": "
            + (
                "<pre>" + _e(text) + "</pre>"
                if label in {"HTML excerpt", "axe failure summary"}
                else "<code>" + _e(text) + "</code>"
            )
            + "</li>"
            for label, text in rows
        )
        + "</ul>"
    )


def why_html(finding: Mapping[str, Any]) -> str:
    """Compact, escaped block; empty for legacy findings without the new fields."""
    data = _why_data(finding)
    if data is None:
        return ""
    out = ['<div class="why"><h4>' + _e(WHY_HEADING) + "</h4>"]
    measurement = data["measurement"]
    if measurement:
        parts = []
        if measurement["shown"]:
            parts.append(
                "Measured on this page: <strong>" + _e(measurement["shown"]) + "</strong>."
            )
        threshold = measurement["threshold"]
        if threshold:
            source = (
                '<a href="'
                + _e(THRESHOLD_URL)
                + '" target="_blank" rel="noopener noreferrer">Lighthouse scoring</a>'
                if threshold["linked"]
                else "Lighthouse scoring"
            )
            parts.append(
                "Good is at or below "
                + _e(threshold["text"])
                + (" on " + _e(threshold["device"]) if threshold["device"] else "")
                + " ("
                + source
                + '). <span class="why-verdict">'
                + ("Above the good point." if threshold["above"] else "Within the good point.")
                + "</span>"
            )
        out.append("<p>" + " ".join(parts) + "</p>" if parts else "")
        if measurement["savings"] or measurement["metric"]:
            out.append(
                "<p>Potential savings reported by the tool: "
                + _e("; ".join([*measurement["savings"], *measurement["metric"]]))
                + ".</p>"
            )
    if data["elements"]:
        out.append("<p>Failing checks for each affected element (first elements only):</p><ul>")
        for element in data["elements"]:
            out.append(
                "<li>"
                + (
                    "<code>" + _e(element["selector"]) + "</code>"
                    if element["selector"]
                    else "Element (no structural hint)"
                )
            )
            if element["any"]:
                out.append(
                    "<p>Fix at least one of:</p><ul>"
                    + "".join(_check_html(c, data["explanations"]) for c in element["any"])
                    + "</ul>"
                )
            if element["all"]:
                out.append(
                    "<p>Fix all of:</p><ul>"
                    + "".join(_check_html(c, data["explanations"]) for c in element["all"])
                    + "</ul>"
                )
            if element["evidence"]:
                out.append(
                    "<details><summary>Page evidence for this element</summary>"
                    + _evidence_html(element["evidence"])
                    + "</details>"
                )
            out.append("</li>")
        out.append("</ul>")
    if data["items"]:
        out.append(
            "<details><summary>Page evidence ("
            + _e(len(data["items"]))
            + " of "
            + _e(max(data["items_total"], len(data["items"])))
            + " items)</summary><ol>"
            + "".join("<li>" + _evidence_html(rows) + "</li>" for rows in data["items"])
            + "</ol></details>"
        )
    out.append("</div>")
    return "".join(out)


def _md_check(check: str, explanations: Mapping[str, str]) -> str:
    text = explanations.get(check)
    return inline_code(check) + (" — " + escape_markdown(text) if text else "")


def _md_evidence(rows: list[tuple[str, str]]) -> str:
    return "; ".join(escape_markdown(label) + ": " + inline_code(text) for label, text in rows)


def why_markdown(finding: Mapping[str, Any], indent: str = "   ") -> list[str]:
    """Markdown lines (already indented under a list item); empty for legacy findings."""
    data = _why_data(finding)
    if data is None:
        return []
    lines = [f"{indent}*{WHY_HEADING}:*"]
    measurement = data["measurement"]
    if measurement:
        if measurement["shown"]:
            line = f"{indent}- Measured on this page: **{escape_markdown(measurement['shown'])}**."
            threshold = measurement["threshold"]
            if threshold:
                line += (
                    f" Good is at or below {escape_markdown(threshold['text'] or '')}"
                    + (f" on {threshold['device']}" if threshold["device"] else "")
                    + " (Lighthouse scoring). "
                    + ("Above the good point." if threshold["above"] else "Within the good point.")
                )
            lines.append(line)
        if measurement["savings"] or measurement["metric"]:
            lines.append(
                f"{indent}- Potential savings reported by the tool: "
                + escape_markdown("; ".join([*measurement["savings"], *measurement["metric"]]))
                + "."
            )
    for element in data["elements"]:
        label = inline_code(element["selector"]) if element["selector"] else "Element"
        parts = []
        if element["any"]:
            parts.append(
                "fix at least one of "
                + ", ".join(_md_check(c, data["explanations"]) for c in element["any"])
            )
        if element["all"]:
            parts.append(
                "fix all of "
                + ", ".join(_md_check(c, data["explanations"]) for c in element["all"])
            )
        lines.append(f"{indent}- {label}: " + ("; ".join(parts) or "no failing check recorded"))
        if element["evidence"]:
            lines.append(f"{indent}  - Page evidence: {_md_evidence(element['evidence'])}")
    for rows in data["items"]:
        lines.append(f"{indent}- Page evidence: {_md_evidence(rows)}")
    return lines
