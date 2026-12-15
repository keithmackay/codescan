"""Static, offline HTML presentation for quarterly delivery work mix."""

from __future__ import annotations

import html
import math
from collections.abc import Mapping
from typing import Any

_CATEGORIES = ("Innovation", "KTLO", "Maintenance", "Unknown")
_COLORS = {
    "Innovation": "#2563eb",
    "KTLO": "#d97706",
    "Maintenance": "#15803d",
    "Unknown": "#64748b",
}
_STATUSES = {"completed", "partial", "unavailable"}


class DeliveryReportError(ValueError):
    """Invalid normalized work-mix report data."""


def _text(value: object, *, maximum: int = 200) -> str:
    if not isinstance(value, str) or len(value) > maximum or not value.isprintable():
        raise DeliveryReportError("Delivery report contains invalid text.")
    return html.escape(value, quote=True)


def _count(value: object) -> int:
    if type(value) is not int or not 0 <= value <= 1_000_000_000:
        raise DeliveryReportError("Delivery report counts must be nonnegative integers.")
    return value


def _record(value: object, required: set[str]) -> Mapping[str, Any]:
    if not isinstance(value, Mapping) or not required <= set(value):
        raise DeliveryReportError("Delivery report data is missing required fields.")
    return value


def _quarter(value: object) -> dict[str, Any]:
    record = _record(
        value,
        {"period", "status", "eligible_commits", "counts", "shares"},
    )
    period = _text(record["period"], maximum=32)
    status = record["status"]
    if not isinstance(status, str) or status not in _STATUSES:
        raise DeliveryReportError("Delivery report status is invalid.")
    eligible = _count(record["eligible_commits"])
    raw_counts = _record(record["counts"], set(_CATEGORIES))
    counts = {category: _count(raw_counts[category]) for category in _CATEGORIES}
    if sum(counts.values()) != eligible:
        raise DeliveryReportError("Quarter counts must reconcile to eligible commits.")
    raw_shares = _record(record["shares"], set(_CATEGORIES))
    shares: dict[str, float | None] = {}
    for category in _CATEGORIES:
        share = raw_shares[category]
        expected = counts[category] / eligible if eligible else None
        if share is None:
            if expected is not None:
                raise DeliveryReportError("Quarter shares do not reconcile to counts.")
            shares[category] = None
        elif (
            isinstance(share, bool)
            or not isinstance(share, (int, float))
            or not math.isfinite(share)
            or not 0 <= share <= 1
            or expected is None
            or abs(float(share) - expected) > 0.00001
        ):
            raise DeliveryReportError("Quarter shares do not reconcile to counts.")
        else:
            shares[category] = float(share)
    return {
        "period": period,
        "status": status,
        "eligible_commits": eligible,
        "counts": counts,
        "shares": shares,
    }


def _validated(payload: dict[str, object]) -> dict[str, Any]:
    root = _record(
        payload,
        {
            "schema_version",
            "collected_at",
            "status",
            "coverage",
            "quarters",
            "quarter_to_date",
            "limitations",
        },
    )
    if (
        root["schema_version"] != "1.0"
        or not isinstance(root["status"], str)
        or root["status"] not in _STATUSES
    ):
        raise DeliveryReportError("Delivery report version or status is unsupported.")
    collected = _text(root["collected_at"], maximum=64)
    raw_quarters = root["quarters"]
    if not isinstance(raw_quarters, list) or len(raw_quarters) != 12:
        raise DeliveryReportError("Delivery report must contain twelve quarters.")
    quarters = [_quarter(row) for row in raw_quarters]
    coverage = _record(
        root["coverage"],
        {
            "eligible_commits",
            "classified_commits",
            "classification_share",
            "linked_commits",
            "linkage_coverage",
            "excluded_merge_commits",
            "excluded_empty_or_out_of_scope_commits",
            "omitted_commits",
        },
    )
    clean_coverage: dict[str, Any] = {}
    for key in (
        "eligible_commits",
        "classified_commits",
        "excluded_merge_commits",
        "excluded_empty_or_out_of_scope_commits",
        "omitted_commits",
    ):
        clean_coverage[key] = _count(coverage[key])
    if clean_coverage["classified_commits"] > clean_coverage["eligible_commits"]:
        raise DeliveryReportError("Classified commits cannot exceed eligible commits.")
    if sum(row["eligible_commits"] for row in quarters) != clean_coverage["eligible_commits"]:
        raise DeliveryReportError("Quarterly totals must reconcile to coverage.")
    classified_rows = sum(
        row["counts"][category]
        for row in quarters
        for category in ("Innovation", "KTLO", "Maintenance")
    )
    if classified_rows != clean_coverage["classified_commits"]:
        raise DeliveryReportError("Quarterly classified counts must reconcile to coverage.")
    for key in ("classification_share", "linkage_coverage"):
        item = coverage[key]
        if item is not None and (
            isinstance(item, bool)
            or not isinstance(item, (int, float))
            or not math.isfinite(item)
            or not 0 <= item <= 1
        ):
            raise DeliveryReportError("Delivery report coverage ratio is invalid.")
        clean_coverage[key] = None if item is None else float(item)
    linked = coverage["linked_commits"]
    clean_coverage["linked_commits"] = None if linked is None else _count(linked)
    qtd = _quarter(root["quarter_to_date"])
    raw_limits = root["limitations"]
    if not isinstance(raw_limits, list) or len(raw_limits) > 100:
        raise DeliveryReportError("Delivery report limitations are invalid.")
    limitations = [_text(item, maximum=1000) for item in raw_limits]
    return {
        "status": root["status"],
        "collected_at": collected,
        "coverage": clean_coverage,
        "quarters": quarters,
        "quarter_to_date": qtd,
        "limitations": limitations,
    }


def _number(value: int) -> str:
    return f"{value:,}"


def _percent(value: float | None) -> str:
    return "Not available" if value is None else f"{value * 100:.1f}%"


def _chart(quarters: list[dict[str, Any]]) -> str:
    width, height = 1040, 360
    left, right, top, bottom = 62, 18, 28, 94
    plot_width = width - left - right
    plot_height = height - top - bottom
    max_value = max((row["eligible_commits"] for row in quarters), default=0)
    scale_max = max(max_value, 1)
    slot = plot_width / len(quarters)
    bar_width = min(48, slot * 0.62)
    pieces: list[str] = [
        f'<svg class="mix-chart" role="img" aria-labelledby="mix-svg-title mix-svg-desc" viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg">',
        '<title id="mix-svg-title">Quarterly eligible commits by work category</title>',
        '<desc id="mix-svg-desc">Each stacked bar shows exact relative counts for Innovation, KTLO, Maintenance, and Unknown. Unknown remains in the denominator. Exact counts are listed in the table below.</desc>',
    ]
    for tick in range(5):
        y = top + plot_height * tick / 4
        value = round(scale_max * (4 - tick) / 4)
        pieces.append(
            f'<line class="grid" x1="{left}" y1="{y:.1f}" x2="{width - right}" y2="{y:.1f}"/>'
        )
        pieces.append(
            f'<text class="axis" x="{left - 8}" y="{y + 4:.1f}" text-anchor="end">{_number(value)}</text>'
        )
    for index, row in enumerate(quarters):
        x = left + slot * index + (slot - bar_width) / 2
        cursor = top + plot_height
        summary = ", ".join(
            f"{category} {_number(row['counts'][category])}" for category in _CATEGORIES
        )
        pieces.append(
            f"<g><title>{row['period']}: {_number(row['eligible_commits'])} eligible commits; {summary}. Status: {row['status']}.</title>"
        )
        for category in _CATEGORIES:
            count = row["counts"][category]
            if not count:
                continue
            bar_height = plot_height * count / scale_max
            cursor -= bar_height
            pieces.append(
                f'<rect x="{x:.1f}" y="{cursor:.1f}" width="{bar_width:.1f}" height="{bar_height:.1f}" fill="{_COLORS[category]}"/>'
            )
        label = row["period"].replace("-", " ")
        pieces.append(
            f'<text class="axis quarter-label" x="{x + bar_width / 2:.1f}" y="{top + plot_height + 22:.1f}" text-anchor="middle">{label}</text>'
        )
        pieces.append(
            f'<text class="count-label" x="{x + bar_width / 2:.1f}" y="{top + plot_height + 43:.1f}" text-anchor="middle">{_number(row["eligible_commits"])}</text></g>'
        )
    pieces.append("</svg>")
    return "".join(pieces)


def render_delivery_report(payload: dict[str, object]) -> str:
    """Render a self-contained static report with a stacked quarterly chart."""
    report = _validated(payload)
    coverage = report["coverage"]
    complete = report["status"] == "completed"
    status_class = "status-completed" if complete else "status-incomplete"
    classifications = _percent(coverage["classification_share"])
    linkage = _percent(coverage["linkage_coverage"])
    legend = "".join(
        f'<li><span class="swatch" style="background:{_COLORS[category]}" aria-hidden="true"></span><span>{category}</span></li>'
        for category in _CATEGORIES
    )
    rows = []
    for quarter in report["quarters"]:
        rows.append(
            "<tr>"
            f'<th scope="row">{quarter["period"]}</th>'
            f"<td>{quarter['status']}</td>"
            f"<td>{_number(quarter['eligible_commits'])}</td>"
            + "".join(
                f'<td>{_number(quarter["counts"][category])} <span class="muted">({_percent(quarter["shares"][category])})</span></td>'
                for category in _CATEGORIES
            )
            + "</tr>"
        )
    qtd = report["quarter_to_date"]
    qtd_row = (
        '<tr class="qtd"><th scope="row">'
        + qtd["period"]
        + "</th><td>"
        + qtd["status"]
        + "</td><td>"
        + _number(qtd["eligible_commits"])
        + "</td>"
        + "".join(
            f'<td>{_number(qtd["counts"][category])} <span class="muted">({_percent(qtd["shares"][category])})</span></td>'
            for category in _CATEGORIES
        )
        + "</tr>"
    )
    limitations = "".join(f"<li>{item}</li>" for item in report["limitations"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';">
<title>Delivery work mix</title>
<style>
:root{{color-scheme:light dark;font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:#f8fafc;color:#172033}}
body{{margin:0 auto;padding:1.25rem;max-width:1160px;line-height:1.5}}h1,h2{{line-height:1.2}}h1{{margin-bottom:.25rem}}.subtle,.muted,.help{{color:#536174}}.status{{display:inline-block;border-radius:999px;padding:.2rem .65rem;font-weight:650}}.status-completed{{background:#dcfce7;color:#14532d}}.status-incomplete{{background:#fef3c7;color:#78350f}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:.75rem;margin:1rem 0}}.card{{background:white;border:1px solid #cbd5e1;border-radius:.5rem;padding:.75rem}}.card strong{{display:block;font-size:1.2rem}}.chart-wrap,.table-wrap{{background:white;border:1px solid #cbd5e1;border-radius:.5rem;padding:.75rem;overflow-x:auto}}.mix-chart{{width:100%;min-width:760px;height:auto}}.grid{{stroke:#cbd5e1;stroke-width:1}}.axis{{fill:#334155;font-size:12px}}.count-label{{fill:#334155;font-size:11px;font-weight:600}}.legend{{display:flex;flex-wrap:wrap;gap:.5rem 1.25rem;list-style:none;padding:0}}.legend li{{display:flex;align-items:center;gap:.45rem}}.swatch{{width:1rem;height:1rem;border:1px solid #334155;border-radius:.15rem}}table{{border-collapse:collapse;width:100%;min-width:900px}}caption{{text-align:left;font-weight:650;padding:.5rem}}th,td{{border-bottom:1px solid #cbd5e1;padding:.5rem;text-align:right;white-space:nowrap}}th:first-child,td:first-child{{text-align:left}}thead th{{background:#e2e8f0}}.qtd{{border-top:3px solid #64748b}}.qtd th{{font-weight:700}}.help{{max-width:85ch}}@media(max-width:600px){{body{{padding:.8rem}}h1{{font-size:1.55rem}}.card{{padding:.55rem}}}}
@media(prefers-color-scheme:dark){{:root{{background:#0f172a;color:#e2e8f0}}.card,.chart-wrap,.table-wrap{{background:#172033;border-color:#475569}}.subtle,.muted,.help{{color:#cbd5e1}}.status-completed{{background:#14532d;color:#dcfce7}}.status-incomplete{{background:#78350f;color:#fef3c7}}thead th{{background:#334155}}th,td{{border-color:#475569}}.grid{{stroke:#475569}}.axis,.count-label{{fill:#e2e8f0}}}}
</style></head><body>
<header><h1>Delivery work mix</h1><p class="subtle">Commit counts by purpose · Snapshot {_text(report["collected_at"], maximum=64)}</p><p><span class="status {status_class}">{report["status"].title()} collection</span></p></header>
<main>
<section aria-labelledby="coverage-heading"><h2 id="coverage-heading">Coverage</h2><div class="cards">
<div class="card"><span>Eligible commits</span><strong>{_number(coverage["eligible_commits"])}</strong></div>
<div class="card"><span>Reviewed and classified</span><strong>{_number(coverage["classified_commits"])} · {classifications}</strong></div>
<div class="card"><span>Verified tracker linkage</span><strong>{linkage}</strong><p class="help">Unavailable until tracker links are collected.</p></div>
<div class="card"><span>Merge observations excluded</span><strong>{_number(coverage["excluded_merge_commits"])}</strong></div>
<div class="card"><span>Empty or out-of-scope observations</span><strong>{_number(coverage["excluded_empty_or_out_of_scope_commits"])}</strong></div>
</div><p class="help">Excluded totals count observations across selected repositories, so shared clones can repeat them. Chart commit counts are deduplicated. The chart denominator includes Unknown. A partial collection can undercount activity; zero commits is distinct from incomplete history.</p></section>
<section aria-labelledby="chart-heading"><h2 id="chart-heading">Quarterly work mix</h2><p class="help">Twelve completed UTC calendar quarters. Bars show counts; each exact category count and share appears in the table. Counts are not weighted by lines changed.</p><ul class="legend" aria-label="Work category legend">{legend}</ul><div class="chart-wrap">{_chart(report["quarters"])}</div></section>
<section aria-labelledby="table-heading"><h2 id="table-heading">Exact counts and shares</h2><div class="table-wrap"><table><caption>Eligible unique commits by quarter</caption><thead><tr><th scope="col">Period</th><th scope="col">Coverage</th><th scope="col">Eligible</th>{"".join(f'<th scope="col">{category}</th>' for category in _CATEGORIES)}</tr></thead><tbody>{"".join(rows)}{qtd_row}</tbody></table></div></section>
<section aria-labelledby="limits-heading"><h2 id="limits-heading">What this does and does not measure</h2><p class="help">Classification requires reviewed evidence. Weak hints and conflicting evidence remain Unknown. The reviewer overlay is separate from Git history.</p><ul>{limitations}</ul></section>
</main></body></html>"""
