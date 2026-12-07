"""Hosted response fixtures keep keys/private details out and unknowns honest."""

import copy
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from codescan import web_pagespeed as psi
from codescan.web_targets import PublicResponse, PublicURLRejected

TOKEN = "AIza" + "A" * 35


def _payload():
    return {
        "lighthouseResult": {
            "lighthouseVersion": "13.7.0",
            "categories": {
                name: {"score": value}
                for name, value in zip(psi._CATEGORIES, [0.945, 0, 0.99, 1], strict=True)
            },
            "audits": {
                "largest-contentful-paint": {
                    "title": "Largest paint",
                    "score": 0.7,
                    "numericValue": 2500,
                    "numericUnit": "millisecond",
                },
                "cumulative-layout-shift": {
                    "title": "Layout shift",
                    "score": 1,
                    "numericValue": 0.05,
                    "numericUnit": "unitless",
                },
                "label": {
                    "title": "Elements need labels",
                    "description": "Human review",
                    "score": 0,
                },
                "manual-check": {
                    "title": "Review keyboard flow",
                    "score": None,
                    "scoreDisplayMode": "manual",
                },
            },
        },
        "loadingExperience": {
            "id": "https://example.com/?token=" + TOKEN,
            "overall_category": "AVERAGE",
            "metrics": {
                "LARGEST_CONTENTFUL_PAINT_MS": {
                    "percentile": 2600,
                    "category": "AVERAGE",
                    "distributions": [
                        {"min": 0, "max": 2500, "proportion": 0.7},
                        {"min": 2500, "max": 4000, "proportion": 0.2},
                        {"min": 4000, "proportion": 0.1},
                    ],
                }
            },
        },
    }


def test_lab_scores_and_real_zero_are_separate_from_field_percentiles():
    data = _payload()
    before = copy.deepcopy(data)
    row = psi.normalize_pagespeed(data, device="desktop")
    assert row["status"] == "completed"
    assert row["scores"] == {
        "performance": 95,
        "accessibility": 0,
        "best-practices": 99,
        "seo": 100,
    }
    assert row["mode"] == "hosted_lab" and row["environment"] == {
        "device": "desktop",
        "lighthouse_version": "13.7.0",
    }
    assert row["metrics"]["largest-contentful-paint"] == {"value": 2500, "unit": "ms"}
    field = row["field_data"]["page"]
    assert field["scope"] == "page" and field["status"] == "available"
    assert field["metrics"]["LARGEST_CONTENTFUL_PAINT_MS"]["percentile"] == 2600
    assert len(field["metrics"]["LARGEST_CONTENTFUL_PAINT_MS"]["distributions"]) == 3
    assert row["field_data"]["origin"]["status"] == "unavailable"
    assert len(row["findings"]) == 2 and len(row["manual_checks"]) == 1
    assert data == before
    assert TOKEN not in json.dumps(row)


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        {},
        {"error": {"message": TOKEN}},
        {"lighthouseResult": {}},
        {"lighthouseResult": {"categories": None, "audits": None}},
    ],
)
def test_missing_or_error_payloads_never_create_zero_scores(data):
    row = psi.normalize_pagespeed(data)
    assert row["status"] == "unavailable" and row["scores"] == {}
    assert row["field_data"]["page"]["status"] == "unavailable"
    assert TOKEN not in json.dumps(row)


def test_unknown_malformed_measurements_and_partial_categories_stay_explicit():
    data = _payload()
    data["lighthouseResult"]["categories"] = {
        "performance": {"score": True},
        "seo": {"score": 0.8},
        "accessibility": {"score": float("nan")},
    }
    data["lighthouseResult"]["audits"]["cumulative-layout-shift"]["numericValue"] = None
    data["loadingExperience"]["overall_category"] = []
    metric = data["loadingExperience"]["metrics"]["LARGEST_CONTENTFUL_PAINT_MS"]
    metric.update(percentile=None, category=[], distributions=[{"min": -1, "proportion": 2}])
    row = psi.normalize_pagespeed(data)
    assert row["status"] == "partial" and row["scores"] == {"seo": 80}
    assert "cumulative-layout-shift" not in row["metrics"]
    assert row["field_data"]["page"]["status"] == "unavailable"


def test_bounded_rules_and_whitelist_omit_source_selectors_urls_and_api_key():
    data = _payload()
    data["lighthouseResult"]["audits"] = {
        f"rule-{i}": {
            "title": "<img src=x> " + TOKEN,
            "description": "https://example.com/?key=" + TOKEN + " owner@example.test",
            "score": 0,
            "details": {
                "items": [{"node": {"snippet": "SOURCE_SENTINEL", "selector": "#private"}}]
            },
        }
        for i in range(205)
    }
    data["lighthouseResult"]["environment"] = {"apiKey": TOKEN}
    data["privateUnknown"] = TOKEN
    row = psi.normalize_pagespeed(data, api_key=TOKEN)
    serialized = json.dumps(row)
    assert row["status"] == "partial" and len(row["findings"]) == 200
    assert row["coverage"]["findings_omitted"] == 5
    for secret in (TOKEN, "SOURCE_SENTINEL", "#private", "owner@example.test", "<img", "?key="):
        assert secret not in serialized


def _mock_gateway(monkeypatch, status=200, payload=None):
    calls = []
    monkeypatch.setattr(psi, "resolve_public_target", lambda url: calls.append(("target", url)))

    def fetch(url, **kwargs):
        calls.append((url, kwargs))
        return PublicResponse(
            url, status, {}, json.dumps(payload if payload is not None else _payload()).encode()
        )

    monkeypatch.setattr(psi, "fetch_public_url", fetch)
    return calls


def test_run_uses_fixed_verified_endpoint_no_redirects_and_private_key_not_in_output(monkeypatch):
    calls = _mock_gateway(monkeypatch)
    row = psi.run_pagespeed("https://example.com/#section", device="mobile", api_key=TOKEN)
    target = urlsplit(calls[1][0])
    query = parse_qs(target.query)
    assert target.scheme == "https" and target.hostname == "www.googleapis.com"
    assert query["url"] == ["https://example.com/"]
    assert query["key"] == [TOKEN] and query["category"] == list(psi._CATEGORIES)
    assert calls[1][1]["max_redirects"] == 0
    assert row["status"] == "completed" and row["target_url"] == "https://example.com/"
    assert TOKEN not in json.dumps(row)


@pytest.mark.parametrize("status", [400, 401, 403, 429, 500, 503])
def test_quota_auth_and_service_errors_are_unavailable_and_redacted(monkeypatch, status):
    _mock_gateway(
        monkeypatch,
        status,
        {"error": {"message": TOKEN, "url": "https://example.com/?key=" + TOKEN}},
    )
    row = psi.run_pagespeed("https://example.com/", api_key=TOKEN)
    assert row["status"] == "unavailable" and row["scores"] == {}
    assert TOKEN not in json.dumps(row)


@pytest.mark.parametrize(
    "error", [OSError(TOKEN), PublicURLRejected(TOKEN), ValueError(TOKEN), RecursionError(TOKEN)]
)
def test_expected_network_and_parse_failures_never_escape_to_cli(monkeypatch, error):
    _mock_gateway(monkeypatch)

    def failed(*a, **kw):
        raise error

    monkeypatch.setattr(psi, "fetch_public_url", failed)
    row = psi.run_pagespeed("https://example.com/", api_key=TOKEN)
    assert row["status"] == "unavailable" and row["scores"] == {}
    assert TOKEN not in json.dumps(row)


def test_target_policy_blocks_before_api_and_environment_key_is_not_serialized(monkeypatch):
    monkeypatch.setattr(
        psi,
        "fetch_public_url",
        lambda *a, **kw: pytest.fail("Unsafe targets must never reach Google"),
    )
    assert psi.run_pagespeed("http://127.0.0.1/", api_key=TOKEN)["status"] == "unavailable"
    calls = _mock_gateway(monkeypatch)
    monkeypatch.setenv("PAGESPEED_API_KEY", TOKEN)
    result = psi.run_pagespeed("https://example.com/")
    assert parse_qs(urlsplit(calls[1][0]).query)["key"] == [TOKEN]
    assert TOKEN not in json.dumps(result)


@pytest.mark.parametrize("body", [b"{", b'{"score":NaN}', b"\xff"])
def test_invalid_json_constants_encoding_and_incomplete_json_remain_unavailable(monkeypatch, body):
    monkeypatch.setattr(psi, "resolve_public_target", lambda *a, **kw: None)
    monkeypatch.setattr(psi, "fetch_public_url", lambda *a, **kw: PublicResponse("", 200, {}, body))
    result = psi.run_pagespeed("https://example.com/", api_key=TOKEN)
    assert result["status"] == "unavailable" and result["scores"] == {}
    assert TOKEN not in json.dumps(result)
