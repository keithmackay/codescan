"""Optional hosted PageSpeed v5 cross-check, separate from local Lighthouse.

Google controls the hosted page fetch and field-data availability. CodeSpyglass pins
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

from codespyglass.web_targets import (
    PublicURLRejected,
    fetch_public_url,
    normalize_public_url,
    resolve_public_target,
    safe_url_label,
)
from codespyglass.web_why import lighthouse_measurement

# Current service endpoint: https://developers.google.com/speed/docs/insights/rest
_ENDPOINT = "https://pagespeedonline.googleapis.com/pagespeedonline/v5/runPagespeed"
_SETUP_HELP = "https://developers.google.com/speed/docs/insights/v5/get-started"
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
    "Google fetches the public target independently. CodeSpyglass cannot pin or inspect Google's page redirects and subresources.",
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
            # Numbers and fixed templates only; hosted detail items are never kept.
            "measurement": lighthouse_measurement(key, audit, device),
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


def _provider_failure(
    status: int, payload: object, *, device: str, api_key: str | None
) -> dict[str, Any]:
    """Expose actionable classifications without copying provider error text.

    Google consumer/project identifiers, free-form messages, links and arbitrary
    metadata are intentionally omitted, including in malformed/hostile bodies.
    """
    error = payload.get("error") if isinstance(payload, dict) else None
    error = error if isinstance(error, dict) else {}
    provider_status = error.get("status")
    if not isinstance(provider_status, str) or provider_status not in {
        "RESOURCE_EXHAUSTED",
        "PERMISSION_DENIED",
        "INVALID_ARGUMENT",
        "UNAUTHENTICATED",
        "UNAVAILABLE",
        "INTERNAL",
        "DEADLINE_EXCEEDED",
    }:
        provider_status = None
    known_reasons = {
        "RATE_LIMIT_EXCEEDED",
        "QUOTA_EXCEEDED",
        "SERVICE_DISABLED",
        "API_KEY_INVALID",
        "API_KEY_EXPIRED",
        "API_KEY_SERVICE_BLOCKED",
        "API_KEY_HTTP_REFERRER_BLOCKED",
        "API_KEY_IP_ADDRESS_BLOCKED",
    }
    reasons: list[str] = []
    metadata: dict[str, Any] = {}
    details = error.get("details")
    for detail in details[:20] if isinstance(details, list) else []:
        if not isinstance(detail, dict):
            continue
        reason = detail.get("reason")
        if isinstance(reason, str) and reason in known_reasons and reason not in reasons:
            reasons.append(reason)
        raw = detail.get("metadata")
        if not isinstance(raw, dict):
            continue
        if raw.get("service") == "pagespeedonline.googleapis.com":
            metadata["service"] = "pagespeedonline.googleapis.com"
        if raw.get("quota_metric") == "pagespeedonline.googleapis.com/default":
            metadata["quota_metric"] = "pagespeedonline.googleapis.com/default"
        limit = raw.get("quota_limit")
        if isinstance(limit, str) and limit in {
            "defaultPerDayPerProject",
            "defaultPerMinutePerProject",
            "defaultPerMinutePerUser",
            "defaultPerDayPerUser",
        }:
            metadata["quota_limit"] = limit
        amount = raw.get("quota_limit_value")
        if isinstance(amount, str) and re.fullmatch(r"[0-9]{1,12}", amount) and amount != api_key:
            metadata["quota_limit_value"] = int(amount)
        if raw.get("quota_location") == "global":
            metadata["quota_location"] = "global"
    code = "request_rejected"
    reason_text = "Google PageSpeed rejected the request; no hosted measurement was returned."
    action = "Review the PageSpeed API setup and service response category, then retry after correcting the cause."
    if status == 429:
        code = "rate_limited"
        reason_text = "Google PageSpeed quota or rate limit prevented measurement."
        action = "Check the Google Cloud project's PageSpeed quota and wait for the applicable limit to reset before retrying."
        if metadata.get("quota_limit") in {"defaultPerDayPerProject", "defaultPerDayPerUser"}:
            code = "daily_quota_exhausted"
            reason_text = (
                "Google PageSpeed rejected the request because its daily quota was exhausted."
            )
            if metadata.get("quota_limit_value") == 0:
                code = "zero_daily_quota"
                reason_text = "Google PageSpeed reports a daily request quota of zero; this is not a temporary per-minute rate limit."
                action = "Use a PageSpeed API key for a Google Cloud project with the API enabled and an available nonzero daily quota. Repeating the unchanged request cannot provide a measurement."
    elif "SERVICE_DISABLED" in reasons:
        code = "api_not_enabled"
        reason_text = "The PageSpeed API is not enabled for the request's Google Cloud project."
        action = (
            "Have the project owner enable the PageSpeed API for the existing project, then retry."
        )
    elif any(item in reasons for item in ("API_KEY_INVALID", "API_KEY_EXPIRED")):
        code = "api_key_invalid"
        reason_text = "Google rejected the PageSpeed API key as invalid or expired."
        action = "Configure a valid existing PageSpeed API key privately through PAGESPEED_API_KEY."
    elif any(item.startswith("API_KEY_") for item in reasons):
        code = "api_key_restricted"
        reason_text = (
            "The PageSpeed API key's service, origin or address restrictions rejected this request."
        )
        action = "Have the project owner review the existing key's PageSpeed restrictions for this authorized caller."
    elif status in {401, 403}:
        code = "authorization_unavailable"
        reason_text = "Google PageSpeed authorization or service access prevented measurement."
        action = "Review the existing project's API enablement, key validity and permitted caller restrictions."
    elif status >= 500:
        code = "service_unavailable"
        reason_text = "Google PageSpeed service availability prevented measurement."
        action = "Retry later; local Lighthouse and axe results remain separate usable checks."
    if not api_key:
        action += " No PageSpeed API key was configured for this request."
    row = _empty(device, reason_text)
    row["error_code"] = code
    row["provider_error"] = {
        "http_status": status,
        "status": provider_status,
        "reasons": reasons,
        "api_key_configured": bool(api_key),
        **metadata,
    }
    row["next_step"] = action
    row["help_url"] = _SETUP_HELP
    row["queried_at"] = datetime.now(UTC).isoformat()
    return row


def _transport_failure(code: str, *, device: str, stage: str) -> dict[str, Any]:
    messages = {
        "tls_certificate_verification_failed": (
            "CodeSpyglass could not verify the PageSpeed API's HTTPS certificate.",
            "Check the operating system's certificate trust and any enterprise HTTPS inspection. Keep certificate and hostname verification enabled.",
        ),
        "tls_handshake_failed": (
            "The HTTPS handshake with the PageSpeed API did not complete.",
            "Check the network's supported TLS configuration and any enterprise HTTPS inspection, then retry after the connection is repaired.",
        ),
        "dns_timeout": (
            "The required public DNS lookup timed out.",
            "Check public DNS availability, then retry within the bounded request limits.",
        ),
        "dns_unavailable": (
            "The required public DNS lookup was unavailable.",
            "Check public DNS records and resolver availability; a hosted measurement was not returned.",
        ),
        "dns_capacity": (
            "The bounded DNS resolver was at capacity.",
            "Allow outstanding lookups to finish before retrying.",
        ),
        "deadline_reached": (
            "The public request exceeded its time limit.",
            "Retry after checking the site's DNS/network responsiveness; request limits remain enforced.",
        ),
        "stream_timeout": (
            "The public response stopped within the allowed network timeout.",
            "Check the connection and service responsiveness before retrying.",
        ),
        "non_public_address": (
            "Public-target controls rejected a non-public DNS address.",
            "Use a globally routable public target and investigate mixed public/private DNS answers; private-target access remains blocked.",
        ),
        "invalid_address": (
            "Public-target controls could not validate a resolved address.",
            "Check the public DNS records; malformed or scoped addresses are not accepted.",
        ),
        "peer_address_mismatch": (
            "The opened connection did not match its validated public address.",
            "Investigate DNS/network redirection before retrying; the mismatched connection was rejected.",
        ),
        "connection_unavailable": (
            "The public HTTPS connection was unavailable.",
            "Check network reachability to Google PageSpeed and retry after the connection is restored.",
        ),
        "header_limit": (
            "The response exceeded the allowed header size.",
            "Review the service/network response; the bounded response was not accepted.",
        ),
        "response_limit": (
            "The response exceeded the allowed data size.",
            "Review the service response size; the bounded response was not accepted.",
        ),
        "redirect_limit": (
            "The PageSpeed API redirected instead of returning the expected response.",
            "Check the API endpoint or network redirect. API-key-bearing requests are never forwarded to another endpoint.",
        ),
        "incomplete_response": (
            "The PageSpeed API response was incomplete.",
            "Retry after checking the network or service response; truncated data was not treated as a measurement.",
        ),
        "response_unavailable": (
            "The PageSpeed API response could not be read.",
            "Check service/network availability and retry; no score was inferred.",
        ),
        "response_parse_unavailable": (
            "The PageSpeed API did not return a readable supported JSON response.",
            "Check the service response and network inspection settings before retrying.",
        ),
    }
    url_codes = {
        "invalid_url",
        "unsupported_scheme",
        "credentials_not_supported",
        "invalid_host",
        "query_not_supported",
        "unsupported_port",
        "ambiguous_address",
    }
    if code in url_codes:
        reason = "The URL does not meet the public website request policy."
        action = "Use a public HTTP(S) URL without credentials, a query or a nonstandard port."
    elif code in messages:
        reason, action = messages[code]
    else:
        code = "network_unavailable"
        reason = (
            "PageSpeed network access or response parsing was unavailable; no score was invented."
        )
        action = "Check public DNS, verified HTTPS connectivity and service availability before retrying."
    row = _empty(device, reason)
    row.update(error_code=code, transport_error={"code": code, "stage": stage}, next_step=action)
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
    stage = "target_validation"
    try:
        target = normalize_public_url(url)
        resolve_public_target(target)
        query = [("url", target), ("strategy", device)] + [
            ("category", category) for category in _CATEGORIES
        ]
        if key:
            query.append(("key", key))
        stage = "pagespeed_api_request"
        # A key is sent only to this fixed Google endpoint. Never follow a
        # redirect that might carry a key to a different host or URL.
        response = fetch_public_url(
            _ENDPOINT + "?" + urlencode(query),
            allow_query=True,
            timeout=60,
            max_bytes=4 * 1024 * 1024,
            max_redirects=0,
        )
        if response.status == 200:
            stage = "response_parse"
        try:
            payload = json.loads(
                response.body,
                parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid JSON constant")),
            )
        except (ValueError, RecursionError):
            if response.status == 200:
                raise
            payload = None
        if response.status != 200:
            return _provider_failure(response.status, payload, device=device, api_key=key)
        row = normalize_pagespeed(payload, device=device, api_key=key)
        row["queried_at"] = datetime.now(UTC).isoformat()
        row["target_url"] = safe_url_label(target)
        return row
    except PublicURLRejected as error:
        return _transport_failure(error.code, device=device, stage=stage)
    except (OSError, ValueError, RecursionError, TypeError):
        return _transport_failure(
            "response_parse_unavailable" if stage == "response_parse" else "network_unavailable",
            device=device,
            stage=stage,
        )
