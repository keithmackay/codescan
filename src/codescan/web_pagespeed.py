"""Optional hosted PageSpeed v5 cross-check, separate from local Lighthouse.

Google controls the hosted page fetch and field-data availability. CodeScan pins
the Google API connection, not Google's independent browser/redirect traffic.
No raw API body, API key, HTML or source snippet is included in normalized data.
"""

from __future__ import annotations

import json
import math
import os
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

from codescan.web_targets import (
    PublicURLRejected,
    fetch_public_url,
    normalize_public_url,
    resolve_public_target,
    safe_url_label,
)

_ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
_CATEGORIES = ("performance", "accessibility", "best-practices", "seo")
_METRICS = (
    "first-contentful-paint",
    "largest-contentful-paint",
    "speed-index",
    "total-blocking-time",
    "cumulative-layout-shift",
)
_RULE = re.compile(r"[a-z0-9][a-z0-9-]{0,100}\Z")
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){1,3}(?:[-+a-zA-Z0-9.]+)?\Z")
_LIMITATIONS = [
    "Google PageSpeed Insights is an optional hosted service with quotas/terms; it is not a free/open-source local execution service.",
    "PageSpeed runs hosted Lighthouse. Keep this lab result separate from local Lighthouse; do not average or double-count their scores.",
    "Google fetches the public target independently. CodeScan cannot pin or inspect Google's page redirects and subresources.",
    "Automated accessibility scores do not establish WCAG conformance or successful user tasks; human review remains necessary.",
    "Any supplied CrUX field observations are separate real-user evidence. Missing field data is unavailable, not zero or a poor score; direct CrUX/History retrieval remains a separate feature.",
]


def _number(value: object) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return value if 0 <= value <= 2**53 - 1 and math.isfinite(value) else None


def _text(value: object, api_key: str | None = None) -> str:
    if not isinstance(value, str):
        return ""
    if api_key:
        value = value.replace(api_key, "[redacted]")
    value = re.sub(r"<[^>]*>", "", value)
    value = re.sub(r"https?://[^\s)\]]+", "[link]", value, flags=re.IGNORECASE)
    value = re.sub(
        r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+\.[a-z]{2,}", "[email]", value, flags=re.IGNORECASE
    )
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", value)[:600]


def _empty(device: str, reason: str | None = None) -> dict[str, Any]:
    return {
        "id": "pagespeed",
        "status": "unavailable",
        "reason": reason,
        "version": "v5",
        "mode": "hosted_lab",
        "scores": {},
        "metrics": {},
        "findings": [],
        "manual_checks": [],
        "coverage": {},
        "environment": {"device": device, "lighthouse_version": None},
        "field_data": {
            "page": {"status": "unavailable", "scope": "page"},
            "origin": {"status": "unavailable", "scope": "origin"},
        },
        "limitations": list(_LIMITATIONS),
    }


def _field_data(value: object, scope: str) -> dict[str, Any]:
    result: dict[str, Any] = {
        "status": "unavailable",
        "scope": scope,
        "source": "Google PageSpeed v5 / CrUX",
        "device_segment": "Not supplied by this response",
        "period": "Not supplied by this response",
        "metrics": {},
    }
    if not isinstance(value, dict) or not isinstance(value.get("metrics"), dict):
        return result
    metrics: dict[str, Any] = {}
    # Preserve PageSpeed's native percentiles/distribution boundaries: in
    # particular do not guess a CLS scale from undocumented payload values.
    allowed = {
        "LARGEST_CONTENTFUL_PAINT_MS",
        "INTERACTION_TO_NEXT_PAINT",
        "INTERACTION_TO_NEXT_PAINT_MS",
        "CUMULATIVE_LAYOUT_SHIFT_SCORE",
        "FIRST_CONTENTFUL_PAINT_MS",
        "EXPERIMENTAL_TIME_TO_FIRST_BYTE",
        "TIME_TO_FIRST_BYTE_MS",
    }
    for key, raw in value["metrics"].items():
        if key not in allowed or not isinstance(raw, dict):
            continue
        percentile = _number(raw.get("percentile"))
        distributions = []
        for bucket in (
            raw.get("distributions", []) if isinstance(raw.get("distributions"), list) else []
        ):
            if not isinstance(bucket, dict):
                continue
            minimum, maximum, fraction = (
                _number(bucket.get(name)) for name in ("min", "max", "proportion")
            )
            if (
                minimum is None
                or fraction is None
                or fraction > 1
                or maximum is not None
                and maximum < minimum
            ):
                continue
            distributions.append({"min": minimum, "max": maximum, "proportion": fraction})
            if len(distributions) >= 10:
                break
        category = raw.get("category")
        if not isinstance(category, str) or category not in {"FAST", "AVERAGE", "SLOW", "NONE"}:
            category = None
        if percentile is not None or distributions:
            metrics[key] = {
                "percentile": percentile,
                "distributions": distributions,
                "category": category,
                "unit": "PageSpeed API native units",
            }
    if metrics:
        result.update(
            status="available",
            metrics=metrics,
            overall_category=value.get("overall_category")
            if isinstance(value.get("overall_category"), str)
            and value.get("overall_category") in {"FAST", "AVERAGE", "SLOW", "NONE"}
            else None,
        )
    return result


def normalize_pagespeed(
    payload: object, *, device: str = "mobile", api_key: str | None = None
) -> dict[str, Any]:
    """Whitelist bounded normalized evidence; never retain provider error bodies."""
    row = _empty(device, "PageSpeed did not return usable lab measurements.")
    if not isinstance(payload, dict):
        return row
    row["field_data"] = {
        "page": _field_data(payload.get("loadingExperience"), "page"),
        "origin": _field_data(payload.get("originLoadingExperience"), "origin"),
    }
    lab = payload.get("lighthouseResult")
    if not isinstance(lab, dict):
        return row
    version = lab.get("lighthouseVersion")
    if isinstance(version, str) and _VERSION.fullmatch(version):
        row["environment"]["lighthouse_version"] = version
    categories = lab.get("categories")
    if not isinstance(categories, dict):
        categories = {}
    for name in _CATEGORIES:
        category = categories.get(name)
        score = _number(category.get("score")) if isinstance(category, dict) else None
        if score is not None and score <= 1:
            row["scores"][name] = math.floor(score * 100 + 0.5)
    audits = lab.get("audits")
    if not isinstance(audits, dict):
        audits = {}
    failed, manual, errors = [], [], 0
    for key, audit in audits.items():
        if (
            not isinstance(key, str)
            or not _RULE.fullmatch(key)
            or not isinstance(audit, dict)
            or api_key
            and api_key in key
        ):
            continue
        if key in _METRICS:
            value = _number(audit.get("numericValue"))
            if value is not None:
                row["metrics"][key] = {
                    "value": value,
                    "unit": "ms"
                    if audit.get("numericUnit") == "millisecond"
                    else "unitless"
                    if audit.get("numericUnit") == "unitless"
                    else "tool-defined",
                }
        finding: dict[str, Any] = {
            "id": key,
            "title": _text(audit.get("title"), api_key),
            "description": _text(audit.get("description"), api_key),
            "severity": "unknown",
            "help_url": None,
            "affected_elements": None,
            "selectors": [],
        }
        score = _number(audit.get("score"))
        if audit.get("scoreDisplayMode") == "manual":
            manual.append(finding)
        elif audit.get("scoreDisplayMode") == "error":
            errors += 1
        elif score is not None and score < 0.9:
            failed.append(finding)
    row["findings"], row["manual_checks"] = failed[:200], manual[:200]
    row["coverage"] = {
        "failed_audits": len(failed),
        "manual_audits": len(manual),
        "error_audits": errors,
        "findings_omitted": max(0, len(failed) - 200),
        "manual_checks_omitted": max(0, len(manual) - 200),
        "categories_measured": len(row["scores"]),
        "categories_requested": len(_CATEGORIES),
    }
    if row["scores"]:
        row["status"] = (
            "partial"
            if lab.get("runtimeError")
            or errors
            or len(failed) > 200
            or len(manual) > 200
            or len(row["scores"]) != len(_CATEGORIES)
            else "completed"
        )
        row["reason"] = (
            None
            if row["status"] == "completed"
            else "Some requested PageSpeed measurements were unavailable or truncated."
        )
    return row


def run_pagespeed(
    url: str, *, device: str = "mobile", api_key: str | None = None
) -> dict[str, Any]:
    """Query the fixed HTTPS endpoint; API keys and error messages never escape."""
    if device not in {"mobile", "desktop"}:
        return _empty("unknown", "Choose mobile or desktop for PageSpeed.")
    key = api_key if api_key is not None else os.environ.get("PAGESPEED_API_KEY")
    if key is not None and (
        not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", key)
    ):
        return _empty(device, "The PageSpeed API key is invalid; configure a valid key privately.")
    try:
        target = normalize_public_url(url)
        resolve_public_target(target)
        query = [("url", target), ("strategy", device)] + [
            ("category", category) for category in _CATEGORIES
        ]
        if key:
            query.append(("key", key))
        # A key is sent only to this fixed Google endpoint. Never follow a
        # redirect that might carry a key to a different host or URL.
        response = fetch_public_url(
            _ENDPOINT + "?" + urlencode(query),
            allow_query=True,
            timeout=60,
            max_bytes=4 * 1024 * 1024,
            max_redirects=0,
        )
        if response.status != 200:
            reason = (
                "PageSpeed quota or rate limit prevented measurement."
                if response.status == 429
                else "PageSpeed authorization or service availability prevented measurement."
            )
            return _empty(device, reason)
        payload = json.loads(
            response.body,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid JSON constant")),
        )
        row = normalize_pagespeed(payload, device=device, api_key=key)
        row["queried_at"] = datetime.now(UTC).isoformat()
        row["target_url"] = safe_url_label(target)
        return row
    except (PublicURLRejected, OSError, ValueError, RecursionError, TypeError):
        return _empty(
            device,
            "PageSpeed network access or response parsing was unavailable; no score was invented.",
        )
