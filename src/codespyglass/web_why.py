"""'Why this was flagged' data for website findings: numbers and fixed wording only.

The local runner (``data/web_tools/runner.mjs``) builds the same ``measurement`` shape
for local Lighthouse; this module builds it for hosted PageSpeed audits and keeps
page-specific evidence out of results unless finding detail was requested.
"""

from __future__ import annotations

import math
import re
from typing import Any

# Lighthouse 13.7.0 metric scoring control points: a value at or below p10 scores 0.9
# ("good"). Mirrors LIGHTHOUSE_THRESHOLDS in runner.mjs (a test keeps them identical).
LIGHTHOUSE_THRESHOLDS: dict[str, dict[str, Any]] = {
    "first-contentful-paint": {"mobile": 1800, "desktop": 934, "unit": "ms"},
    "largest-contentful-paint": {"mobile": 2500, "desktop": 1200, "unit": "ms"},
    "speed-index": {"mobile": 3387, "desktop": 1311, "unit": "ms"},
    "total-blocking-time": {"mobile": 200, "desktop": 150, "unit": "ms"},
    "cumulative-layout-shift": {"mobile": 0.1, "desktop": 0.1, "unit": "unitless"},
}
THRESHOLD_SOURCE = (
    "Lighthouse 13.7.0 metric scoring: values at or below this point score 0.9 (good)"
)
THRESHOLD_URL = "https://developer.chrome.com/docs/lighthouse/performance/performance-scoring"
_UNITS = {"millisecond": "ms", "unitless": "unitless", "byte": "bytes", "element": "elements"}
_METRIC_SAVINGS = ("FCP", "LCP", "TBT", "CLS", "INP")
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{1,12}(?:\.\d+)?"
_COUNTED = (
    r"cookies?|errors?|failure reasons?|forms? missing annotations|insecure requests?|links?"
    r"|user timings?|warnings?|animated elements?|long tasks?|elements?|layout shifts?"
    r"|requests?|resources?"
)
_DISPLAY = (
    re.compile(rf"(?:{_NUM})(?: (?:ms|s|KiB|MiB|B|%))?"),
    re.compile(
        rf"(?:Est savings of|Total size was|Root document took) (?:{_NUM}) (?:KiB|MiB|ms|s)"
    ),
    re.compile(rf"(?:{_NUM}) (?:{_COUNTED})(?: found)?"),
    re.compile(r"Failed with HTTP status \d{3}"),
)
DISPLAY_VALUE_LIMIT = 80


def _number(value: object) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return value if 0 <= value <= 2**53 - 1 and math.isfinite(value) else None


def _round(value: float, places: int) -> float | int:
    rounded = round(value, places)
    return int(rounded) if float(rounded).is_integer() else rounded


def format_value(value: float | None, unit: str | None) -> str | None:
    """Rebuild a display string from numbers; mirrors formatValue in runner.mjs."""
    if value is None:
        return None
    if unit == "ms":
        return f"{value / 1000:.1f} s" if value >= 1000 else f"{round(value):,} ms"
    if unit == "bytes":
        return f"{round(value / 1024):,} KiB"
    if unit == "unitless":
        return str(_round(value, 3))
    if unit == "elements":
        return f"{round(value):,} elements"
    return None


def safe_display_value(value: object) -> str | None:
    """Accept only Lighthouse's numeric display templates; page text never passes."""
    if not isinstance(value, str) or len(value) > DISPLAY_VALUE_LIMIT:
        return None
    normalized = value.replace("\u00a0", " ").replace("\u202f", " ").strip()
    return normalized if any(p.fullmatch(normalized) for p in _DISPLAY) else None


def lighthouse_measurement(
    audit_id: str, audit: object, device: str = "mobile"
) -> dict[str, Any] | None:
    """Measured value, fixed threshold and reported savings for one Lighthouse audit."""
    if not isinstance(audit, dict):
        return None
    raw_unit = audit.get("numericUnit")
    unit = _UNITS.get(raw_unit) if isinstance(raw_unit, str) else None
    value = _number(audit.get("numericValue")) if unit else None
    display = safe_display_value(audit.get("displayValue")) or format_value(value, unit)
    known = LIGHTHOUSE_THRESHOLDS.get(audit_id)
    profile = "desktop" if device == "desktop" else "mobile"
    threshold = (
        {
            "good_at_most": known[profile],
            "unit": known["unit"],
            "display": format_value(known[profile], known["unit"]),
            "device": profile,
            "source": THRESHOLD_SOURCE,
            "source_url": THRESHOLD_URL,
        }
        if known and value is not None and known["unit"] == unit
        else None
    )
    raw_details = audit.get("details")
    details: dict[str, Any] = raw_details if isinstance(raw_details, dict) else {}
    savings_ms = _number(details.get("overallSavingsMs"))
    savings_bytes = _number(details.get("overallSavingsBytes"))
    metric_savings: dict[str, float | int] = {}
    raw_savings = audit.get("metricSavings")
    if isinstance(raw_savings, dict):
        for key in _METRIC_SAVINGS:
            saved = _number(raw_savings.get(key))
            if saved:
                metric_savings[key] = _round(saved, 3)
    result: dict[str, Any] = {
        "value": None if value is None else _round(value, 3),
        "unit": None if value is None else unit,
        "display_value": display,
        "threshold": threshold,
        "savings_ms": None if savings_ms is None else _round(savings_ms, 1),
        "savings_bytes": None if savings_bytes is None else round(savings_bytes),
    }
    if metric_savings:
        result["metric_savings"] = metric_savings
    if (
        result["value"] is None
        and not display
        and not savings_ms
        and not savings_bytes
        and not metric_savings
    ):
        return None
    return result


def strip_evidence(row: dict[str, Any]) -> None:
    """Remove opt-in evidence from one tool run (defence in depth when detail is off)."""
    for key in ("findings", "manual_checks"):
        rows = row.get(key)
        if not isinstance(rows, list):
            continue
        for finding in rows:
            if not isinstance(finding, dict):
                continue
            finding.pop("evidence", None)
            elements = finding.get("elements")
            if isinstance(elements, list):
                for element in elements:
                    if isinstance(element, dict):
                        element.pop("evidence", None)


def finding_detail_statement(included: bool) -> dict[str, Any]:
    """Recorded in results.json so an absent detail is not read as 'nothing found'."""
    return {
        "included": included,
        "statement": (
            "Page-specific finding evidence was included at the operator's request: element "
            "selectors, short HTML excerpts, resource URLs without query strings, axe failure "
            "summaries and Lighthouse detail items. Review before sharing."
            if included
            else "Page-specific finding evidence (element HTML, full selectors, resource URLs) "
            "was not collected. Measured values, thresholds and failing check names are "
            "included; rerun with --finding-detail to add page evidence."
        ),
        "scope": "Local Lighthouse and axe-core only; hosted PageSpeed rows keep measurements "
        "without page evidence.",
    }
