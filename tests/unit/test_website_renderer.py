"""Standalone website evidence keeps source scores, unknowns and safe offline views."""

import copy
import json
from html.parser import HTMLParser

import pytest

from codespyglass.renderers.website import render_website_report


def _payload():
    return {
        "schema_version": "1.0",
        "target": {"url": "https://example.com/landing"},
        "started_at": "2026-12-06T23:59:00Z",
        "finished_at": "2026-12-07T00:01:00Z",
        "device": "mobile",
        "status": "partial",
        "run_contact": {
            "name": "Example Owner",
            "email": "owner+review@example.com",
            "phone": "+1 555 123 4567",
        },
        "runs": [
            {
                "tool_id": "lighthouse",
                "label": "Local Lighthouse",
                "version": "13.7.0",
                "status": "partial",
                "mode": "local_lab",
                "reason": "Some resources were blocked.",
                "scores": {
                    "performance": 52,
                    "accessibility": 88,
                    "best-practices": 100,
                    "seo": None,
                },
                "metrics": {
                    "largest-contentful-paint": {"value": 2431.2, "unit": "ms"},
                    "cumulative-layout-shift": {"value": 0.002, "unit": "unitless"},
                },
                "findings": [
                    {
                        "id": "large-layout-shifts",
                        "title": "Fix layout movement",
                        "description": "Reserve space before images load.",
                        "severity": "moderate",
                        "help_url": "https://developer.chrome.com/docs/lighthouse/performance/cls/",
                        "affected_elements": None,
                        "selectors": [],
                    }
                ],
                "manual_checks": [
                    {
                        "id": "logical-tab-order",
                        "title": "Check focus order",
                        "description": "Use a keyboard.",
                        "severity": "unknown",
                        "selectors": [],
                    }
                ],
                "environment": {
                    "device": "mobile",
                    "browser": {
                        "engine": "Chromium",
                        "version": "159.0.8154.6",
                        "source": "prepared",
                    },
                },
                "coverage": {"public_proxy": {"blocked": 3, "deadline_reached": False}},
                "limitations": ["A blocked page resource can change measurements."],
            },
            {
                "tool_id": "axe",
                "label": "axe-core accessibility",
                "version": "4.14.1",
                "status": "completed",
                "scores": {},
                "metrics": {},
                "findings": [
                    {
                        "id": "button-name",
                        "title": "Name the button",
                        "description": "Controls need accessible names.",
                        "severity": "critical",
                        "help_url": "https://dequeuniversity.com/rules/axe/4.14/button-name",
                        "affected_elements": 2,
                        "selectors": ["main > button:nth-child(2)"],
                    }
                ],
                "manual_checks": [],
                "coverage": {"violation_rules": 1, "incomplete_rules": 0},
                "limitations": [],
            },
            {
                "tool_id": "pagespeed",
                "label": "Google PageSpeed Insights",
                "version": "5",
                "status": "unavailable",
                "mode": "hosted_lab",
                "reason": "The provider quota is unavailable.",
                "scores": {},
                "metrics": {},
                "findings": [],
                "manual_checks": [],
                "coverage": {},
                "limitations": ["Hosted availability can vary."],
                "field_data": {
                    "page": {
                        "status": "unavailable",
                        "scope": "page",
                        "period": "Not supplied",
                        "metrics": {},
                    },
                    "origin": {
                        "status": "unavailable",
                        "scope": "origin",
                        "period": "Not supplied",
                        "metrics": {},
                    },
                },
            },
        ],
        "limitations": ["One public page, one device; no signed-in journeys."],
    }


class Audit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.links = []
        self.script = None
        self.scripts = {}
        self.tags = []
        self.attrs = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        self.tags.append(tag)
        self.attrs.append((tag, values))
        if values.get("id"):
            self.ids.append(values["id"])
        if tag == "a":
            self.links.append(values.get("href"))
        if tag == "script":
            self.script = values.get("id")
            self.scripts[self.script] = ""

    def handle_endtag(self, tag):
        if tag == "script":
            self.script = None

    def handle_data(self, data):
        self.text.append(data)
        if self.script:
            self.scripts[self.script] += data


def _audit(payload=None):
    rendered = render_website_report(payload or _payload())
    audit = Audit()
    audit.feed(rendered)
    return rendered, audit


def test_website_report_is_offline_self_contained_and_uses_only_website_sibling_links():
    rendered, audit = _audit()
    assert set(audit.scripts) == {"codespyglass-website-data"}
    assert all(
        attrs.get("type") == "application/json" and "src" not in attrs
        for tag, attrs in audit.attrs
        if tag == "script"
    )
    assert not [
        attrs
        for tag, attrs in audit.attrs
        if tag in {"img", "iframe", "object"} or tag == "link" and attrs.get("href") != "data:,"
    ]
    assert "results.json" in audit.links
    assert "evidence.html" not in audit.links and "remediation.html" not in audit.links
    assert len(audit.ids) == len(set(audit.ids))
    for href in audit.links:
        if href and href.startswith("#"):
            assert href[1:] in audit.ids
    assert "0–100" in rendered and "repository five-point grades" in rendered


def test_exact_inert_json_and_friendly_coverage_preserve_all_source_fields_without_mutation():
    payload = _payload()
    before = copy.deepcopy(payload)
    rendered, audit = _audit(payload)
    assert json.loads(audit.scripts["codespyglass-website-data"]) == payload
    assert payload == before
    assert "public proxy" in rendered and "blocked" in rendered
    assert (
        "Some resources were blocked." in rendered and "Hosted availability can vary." in rendered
    )
    assert "Inspect all normalized data" in rendered and "Read complete JSON" in rendered
    assert "deadline reached" in rendered


def test_scores_are_separate_source_observations_never_averaged_or_derived_for_axe():
    payload = _payload()
    payload["runs"][2]["scores"] = {"performance": 94, "accessibility": 95}
    rendered, _ = _audit(payload)
    assert "52 / 100" in rendered and "94 / 100" in rendered
    assert "88 / 100" in rendered and "95 / 100" in rendered
    assert "73 / 100" not in rendered  # Mean of local/hosted performance is not calculated.
    assert "Rule findings; no numeric score" in rendered
    assert "never averaged" in rendered
    assert rendered.index("Scores at a glance") < rendered.index("What to review first")


@pytest.mark.parametrize("value", [None, True, "100", -1, 101, 10**400])
def test_invalid_or_absent_scores_do_not_turn_into_a_measured_zero_or_green_pass(value):
    payload = _payload()
    payload["runs"] = [payload["runs"][0]]
    payload["runs"][0]["scores"] = {"performance": value}
    rendered, _ = _audit(payload)
    assert "Not measured" in rendered
    assert ">0 / 100<" not in rendered
    assert ">100 / 100<" not in rendered


def test_real_measured_zero_is_preserved_and_tiny_positive_layout_values_are_not_hidden():
    payload = _payload()
    payload["runs"][0]["scores"] = {"performance": 0}
    payload["runs"][0]["metrics"]["tiny"] = {"value": 0.000001, "unit": "unitless"}
    rendered, _ = _audit(payload)
    assert ">0 / 100<" in rendered
    assert "0.002" in rendered and "1e-06" in rendered


def test_critical_rule_cards_precede_other_findings_and_keep_structural_hints_and_help_links():
    rendered, audit = _audit()
    assert rendered.index("Name the button") < rendered.index("Fix layout movement")
    assert "main &gt; button:nth-child(2)" in rendered
    assert "Affected elements recorded: 2" in rendered
    assert "https://dequeuniversity.com/rules/axe/4.14/button-name" in audit.links
    assert "Tool impact labels are not confirmed business-risk ratings" in rendered
    assert "<h4>Name the button</h4>" not in rendered
    assert "<h3>Name the button</h3>" in rendered


def test_large_finding_sets_keep_every_record_with_more_findings_collapsed():
    payload = _payload()
    payload["runs"] = payload["runs"][:1]
    payload["runs"][0]["findings"] = [
        {
            "id": f"rule-{i}",
            "title": f"Unique finding {i}",
            "description": "Review this.",
            "severity": "moderate",
        }
        for i in range(7)
    ]
    rendered, _ = _audit(payload)
    assert "More reported findings (4)" in rendered
    assert all(f"Unique finding {i}" in rendered for i in range(7))
    # The opening brief repeats finding titles; the collapsed set lives in the full detail.
    detail = rendered[rendered.index('id="full-detail"') :]
    assert (
        detail.index("Unique finding 2")
        < detail.index("More reported findings (4)")
        < detail.index("Unique finding 3")
    )


def test_failed_or_unavailable_empty_checks_remain_explicitly_unassessed():
    payload = _payload()
    payload["runs"] = [payload["runs"][2]]
    rendered, _ = _audit(payload)
    assert "The provider quota is unavailable." in rendered
    assert "No automated finding records are available." in rendered
    assert "not a clean bill of health" in rendered
    assert "Unknown / unavailable" in rendered
    assert "no overall" in rendered.lower()


def test_field_data_scope_availability_and_native_values_are_separate_from_lab():
    payload = _payload()
    payload["runs"][2]["field_data"]["origin"] = {
        "status": "completed",
        "scope": "origin",
        "period": "2026-11-01 to 2026-11-28",
        "metrics": {
            "LARGEST_CONTENTFUL_PAINT_MS": {
                "percentile": 3210,
                "distribution": [{"min": 0, "max": 2500, "proportion": 0.6}],
            }
        },
    }
    rendered, _ = _audit(payload)
    assert "Real-user field data — separate from this lab run" in rendered
    assert "origin" in rendered and "2026-11-01 to 2026-11-28" in rendered
    assert "Missing data is unknown, not a poor score." in rendered
    assert "3210" in rendered and "0.6" in rendered


def test_contact_is_validated_mailto_encoded_and_dates_use_the_source_timestamp():
    rendered, audit = _audit()
    assert "Example Owner" in rendered
    assert "mailto:owner%2Breview@example.com" in audit.links
    assert "+1 555 123 4567" in rendered and "2026-12-07" in rendered
    payload = _payload()
    payload["run_contact"] = {"name": "Partial"}
    rendered, audit = _audit(payload)
    assert not any(link and link.startswith("mailto:") for link in audit.links)
    assert "Run contact" not in rendered.split("<main", 1)[0]


def test_hostile_page_data_cannot_become_markup_scripts_or_dangerous_links():
    payload = _payload()
    hostile = "</script><img src=x onerror=alert(1)><script>alert(2)</script>"
    payload["target"]["url"] = "javascript:alert(1)"
    payload["runs"][0]["label"] = hostile
    payload["runs"][0]["findings"][0].update(
        title=hostile, description=hostile, selectors=[hostile], help_url="javascript:alert(3)"
    )
    payload["runs"][0]["environment"] = {"hostile": hostile}
    rendered, audit = _audit(payload)
    assert "img" not in audit.tags and len(audit.scripts) == 1
    assert "<img" not in rendered and "</script><img" not in rendered
    assert not any(link and link.startswith("javascript:") for link in audit.links)
    assert json.loads(audit.scripts["codespyglass-website-data"]) == payload


@pytest.mark.parametrize(
    "url",
    [
        "https://user:secret@dequeuniversity.com/rules/axe/4.14/name",
        "https://dequeuniversity.com.evil.invalid/rule",
        "https://dequeuniversity.com/rule?secret=token",
        "https://dequeuniversity.com/rule#secret",
        "http://dequeuniversity.com/rule",
    ],
)
def test_untrusted_or_credential_bearing_help_urls_are_never_clickable(url):
    payload = _payload()
    payload["runs"][1]["findings"][0]["help_url"] = url
    _, audit = _audit(payload)
    assert url not in audit.links


def test_unavailable_check_explains_next_step_and_safe_service_diagnostics():
    payload = _payload()
    run = payload["runs"][2]
    run.update(
        error_code="zero_daily_quota",
        next_step="Configure a project key with available PageSpeed quota.",
        help_url="https://developers.google.com/speed/docs/insights/v5/get-started",
        provider_error={"quota_limit": "defaultPerDayPerProject", "quota_limit_value": 0},
    )
    rendered = render_website_report(payload)
    assert "Next step:</strong> Configure a project key" in rendered
    assert "Connection or service details" in rendered
    assert "defaultPerDayPerProject" in rendered
    audit = Audit()
    audit.feed(rendered)
    assert run["help_url"] in audit.links
    run["help_url"] = "https://attacker.invalid/setup"
    run["next_step"] = '<img src=x onerror="bad()">'
    rendered = render_website_report(payload)
    audit = Audit()
    audit.feed(rendered)
    assert run["help_url"] not in audit.links
    assert '<img src=x onerror="bad()">' not in rendered
