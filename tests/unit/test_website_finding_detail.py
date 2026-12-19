"""'Why this was flagged' website evidence: default numbers/vocabulary, opt-in page detail (#69)."""

from __future__ import annotations

import copy
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Self

import pytest

from codespyglass import web_assessment as web
from codespyglass import web_cli, web_runtime, web_why
from codespyglass.renderers.website import render_website_report
from codespyglass.renderers.website_brief import render_website_brief
from codespyglass.renderers.website_markdown import render_website_markdown
from codespyglass.renderers.website_why import why_html, why_markdown
from codespyglass.web_pagespeed import normalize_pagespeed

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "schemas" / "website-results-v1.schema.json"
RUNNER = ROOT / "src" / "codespyglass" / "data" / "web_tools" / "runner.mjs"
HOSTILE = '<script>alert("x")</script><img src=x onerror=alert(1)>'


def _lighthouse_finding(**extra: Any) -> dict[str, Any]:
    return {
        "id": "largest-contentful-paint",
        "title": "Largest contentful paint",
        "description": "Render the main content sooner.",
        "severity": "unknown",
        "audit_score": 0.3,
        "help_url": None,
        "affected_elements": None,
        "selectors": [],
        "measurement": {
            "value": 4812.5,
            "unit": "ms",
            "display_value": "4.8 s",
            "threshold": {
                "good_at_most": 2500,
                "unit": "ms",
                "display": "2.5 s",
                "device": "mobile",
                "source": web_why.THRESHOLD_SOURCE,
                "source_url": web_why.THRESHOLD_URL,
            },
            "savings_ms": 1230,
            "savings_bytes": 123904,
            "metric_savings": {"LCP": 900},
        },
        **extra,
    }


def _axe_finding(**extra: Any) -> dict[str, Any]:
    return {
        "id": "button-name",
        "title": "Buttons must have discernible text",
        "description": "Name the button.",
        "severity": "critical",
        "help_url": "https://dequeuniversity.com/rules/axe/4.14/button-name",
        "affected_elements": 9,
        "selectors": ["html > body > button[id]"],
        "elements": [
            {
                "selector": "html > body > button[id]",
                "fix_any": ["button-has-visible-text", "aria-label", "future-check"],
                "fix_all": ["focusable-no-name"],
            }
        ],
        "check_explanations": {
            "aria-label": "aria-label attribute does not exist or is empty.",
            "button-has-visible-text": "Element does not have inner text that is visible to screen readers.",
            "focusable-no-name": "Element is in tab order and does not have accessible text.",
            "future-check": None,
        },
        **extra,
    }


def _payload(*, included: bool | None = False, detail: bool = False) -> dict[str, Any]:
    lighthouse = _lighthouse_finding()
    axe = _axe_finding()
    if detail:
        lighthouse["evidence"] = {
            "items": [
                {
                    "url": "https://cdn.example.com/app.css",
                    "selector": "div#hero > img",
                    "html": '<img src="https://img.example.com/a.png" alt="">',
                    "layout_shift_score": 0.21,
                    "wasted_ms": 600,
                    "total_bytes": 12345,
                }
            ],
            "items_total": 7,
        }
        axe["elements"][0]["evidence"] = {
            "selector": "html > body > button#buy",
            "html": '<button id="buy" data-token="[redacted]"></button>',
            "failure_summary": "Fix any of the following: Element does not have inner text",
        }
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "target": {"url": "https://example.com/"},
        "started_at": "2026-12-19T10:00:00+00:00",
        "finished_at": "2026-12-19T10:01:00+00:00",
        "run_contact": None,
        "status": "completed",
        "device": "mobile",
        "runs": [
            {
                "tool_id": "lighthouse",
                "label": "Local Lighthouse",
                "status": "completed",
                "scores": {"performance": 41},
                "findings": [lighthouse],
                "manual_checks": [],
                "limitations": [],
            },
            {
                "tool_id": "axe",
                "label": "axe-core accessibility",
                "status": "completed",
                "scores": {},
                "findings": [axe],
                "manual_checks": [],
                "limitations": [],
            },
        ],
        "limitations": ["One page."],
    }
    if included is not None:
        payload["finding_detail"] = web_why.finding_detail_statement(included)
    return payload


class _Strict(HTMLParser):
    """Collects tags so tests can prove hostile strings never became markup."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)


def _tags(markup: str) -> list[str]:
    parser = _Strict()
    parser.feed(markup)
    return parser.tags


# --- measurement and thresholds -------------------------------------------------------


def test_thresholds_match_the_runner_table() -> None:
    source = RUNNER.read_text(encoding="utf-8")
    for audit, row in web_why.LIGHTHOUSE_THRESHOLDS.items():
        expected = (
            f"'{audit}': Object.freeze({{mobile:{row['mobile']},desktop:{row['desktop']},"
            f"unit:'{row['unit']}'}})"
        )
        assert expected in source, audit
    assert web_why.THRESHOLD_SOURCE in source and web_why.THRESHOLD_URL in source


@pytest.mark.parametrize(
    "value",
    ["1.2\u00a0s", "120 ms", "0.031", "Est savings of 1,234\u00a0KiB", "3 elements found"],
)
def test_display_values_accept_lighthouse_numeric_templates(value: str) -> None:
    assert web_why.safe_display_value(value) == value.replace("\u00a0", " ")


@pytest.mark.parametrize(
    "value", [HOSTILE, "Hello 12 ms", "12 ms\nPRIVATE", "1" * 200, None, 12, "1 secret found"]
)
def test_display_values_reject_page_text(value: object) -> None:
    assert web_why.safe_display_value(value) is None


def test_measurement_rebuilds_rejected_display_values_from_numbers() -> None:
    audit = {
        "numericValue": 4812.5,
        "numericUnit": "millisecond",
        "displayValue": HOSTILE,
        "details": {"overallSavingsMs": 300, "overallSavingsBytes": float("nan")},
        "metricSavings": {"LCP": 300, "PRIVATE": 5, "TBT": -1},
    }
    result = web_why.lighthouse_measurement("largest-contentful-paint", audit, "desktop")
    assert result is not None
    assert result["display_value"] == "4.8 s"
    assert result["threshold"]["good_at_most"] == 1200
    assert result["threshold"]["device"] == "desktop"
    assert result["savings_ms"] == 300 and result["savings_bytes"] is None
    assert result["metric_savings"] == {"LCP": 300}
    assert "script" not in json.dumps(result)
    assert web_why.lighthouse_measurement("x", {"title": "no numbers"}) is None
    assert web_why.lighthouse_measurement("x", "not a dict") is None
    unitless = web_why.lighthouse_measurement(
        "cumulative-layout-shift", {"numericValue": 0.5, "numericUnit": "millisecond"}
    )
    assert unitless is not None and unitless["threshold"] is None


def test_pagespeed_findings_carry_measurements_without_page_text() -> None:
    payload = {
        "lighthouseResult": {
            "categories": {name: {"score": 0.5} for name in ("performance", "accessibility")},
            "audits": {
                "cumulative-layout-shift": {
                    "score": 0.1,
                    "numericValue": 0.42,
                    "numericUnit": "unitless",
                    "displayValue": "0.42",
                    "details": {"items": [{"node": {"snippet": "PRIVATE_HTML"}}]},
                },
                "render-blocking-resources": {
                    "score": 0.5,
                    "displayValue": "PRIVATE " + HOSTILE,
                    "details": {"overallSavingsMs": 450, "items": [{"url": "https://p/x"}]},
                },
            },
        }
    }
    row = normalize_pagespeed(payload, device="mobile")
    findings = {finding["id"]: finding for finding in row["findings"]}
    shift = findings["cumulative-layout-shift"]["measurement"]
    assert shift["display_value"] == "0.42" and shift["threshold"]["good_at_most"] == 0.1
    blocking = findings["render-blocking-resources"]["measurement"]
    assert blocking["display_value"] is None and blocking["savings_ms"] == 450
    assert "PRIVATE" not in json.dumps(row) and '"evidence"' not in json.dumps(row)


# --- orchestration and CLI ------------------------------------------------------------


@pytest.fixture
def runner(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    class Proxy:
        url = "http://127.0.0.1:54321"

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def stats(self) -> dict[str, Any]:
            return {"blocked": 0, "deadline_reached": False}

    def run(url: str, tools: list[str], device: str, proxy: str, **kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        detail = _payload(detail=True)
        return {
            "finding_detail": kwargs.get("finding_detail"),
            "tools": [
                {
                    "id": tool,
                    "status": "completed",
                    "finding_detail": kwargs.get("finding_detail"),
                    "scores": {},
                    "findings": copy.deepcopy(
                        detail["runs"][0 if tool == "lighthouse" else 1]["findings"]
                    ),
                    "manual_checks": [],
                }
                for tool in tools
            ],
        }

    monkeypatch.setattr(web, "resolve_public_target", lambda _: None)
    monkeypatch.setattr(web, "PublicWebProxy", Proxy)
    monkeypatch.setattr(web, "run_browser_tools", run)
    return calls


def test_default_assessment_strips_any_evidence_and_says_so(runner: list[dict[str, Any]]) -> None:
    result = web.assess_website("https://example.com", ["lighthouse", "axe"])
    assert runner[-1]["finding_detail"] is False
    assert result["finding_detail"]["included"] is False
    assert "not collected" in result["finding_detail"]["statement"]
    encoded = json.dumps(result)
    assert '"evidence"' not in encoded and "cdn.example.com" not in encoded
    assert all("finding_detail" not in run for run in result["runs"])
    assert (
        result["runs"][1]["findings"][0]["elements"][0]["fix_any"][0] == "button-has-visible-text"
    )


def test_opt_in_assessment_keeps_evidence_and_says_so(runner: list[dict[str, Any]]) -> None:
    result = web.assess_website("https://example.com", ["lighthouse", "axe"], finding_detail=True)
    assert runner[-1]["finding_detail"] is True
    assert result["finding_detail"]["included"] is True
    assert "Review before sharing" in result["finding_detail"]["statement"]
    assert result["runs"][0]["findings"][0]["evidence"]["items"][0]["url"].startswith("https://")


@pytest.mark.parametrize("value", ["yes", 1, None])
def test_assessment_rejects_non_boolean_detail(value: object) -> None:
    with pytest.raises(ValueError, match="finding_detail"):
        web.assess_website("https://example.com", ["axe"], finding_detail=value)  # type: ignore[arg-type]


def test_runtime_config_carries_boolean_detail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[dict[str, Any]] = []

    def execute(arguments: list[str], directory: Path, **kwargs: Any) -> tuple[int, str]:
        seen.append(json.loads(Path(arguments[-1]).read_text(encoding="utf-8")))
        return 0, json.dumps({"schema_version": "1.0", "tools": []})

    monkeypatch.setattr(web_runtime, "runtime_status", lambda: {"prepared": True})
    monkeypatch.setattr(web_runtime, "runtime_directory", lambda: tmp_path)
    monkeypatch.setattr(web_runtime, "_node", lambda: Path("/node"))
    monkeypatch.setattr(web_runtime, "_execute", execute)
    web_runtime.run_browser_tools("https://example.com/", ["axe"], "mobile", "http://127.0.0.1:1")
    web_runtime.run_browser_tools(
        "https://example.com/", ["axe"], "mobile", "http://127.0.0.1:1", finding_detail=True
    )
    assert [config["finding_detail"] for config in seen] == [False, True]


@pytest.fixture
def cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def assess(url: str, tools: list[str], **kwargs: Any) -> dict[str, Any]:
        calls.append({"tools": tools, **kwargs})
        return {"status": "completed"}

    monkeypatch.setattr(web_cli, "assess_website", assess)
    monkeypatch.setattr(web_cli, "write_website_report", lambda *a: tmp_path / "report.html")
    return calls


def test_cli_flag_is_off_by_default_and_opt_in(cli: list[dict[str, Any]]) -> None:
    assert web_cli.main(["https://example.com"]) == 0
    assert cli[-1]["finding_detail"] is False
    assert web_cli.main(["https://example.com", "--finding-detail", "--axe"]) == 0
    assert cli[-1]["finding_detail"] is True and cli[-1]["tools"] == ["axe"]


@pytest.mark.parametrize(("answer", "expected"), [("", False), ("n", False), ("y", True)])
def test_interactive_detail_prompt_defaults_to_no(
    cli: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch, answer: str, expected: bool
) -> None:
    prompts: list[str] = []

    def ask(prompt: str) -> str:
        prompts.append(prompt)
        if "Public website URL" in prompt:
            return "https://example.com"
        if "page-specific evidence" in prompt:
            return answer
        return "n" if "PageSpeed" in prompt else "q"

    monkeypatch.setattr("builtins.input", ask)
    monkeypatch.setattr(web_cli, "collect_run_contact", lambda *a, **k: None)
    assert web_cli.main(["--interactive"]) == 0
    assert cli[-1]["finding_detail"] is expected
    assert any("Review it before sharing" in prompt for prompt in prompts)


# --- rendering ------------------------------------------------------------------------


def test_default_report_explains_each_fix_in_brief_and_full_detail() -> None:
    payload = _payload()
    html = render_website_report(payload)
    brief = render_website_brief(payload, lambda value, **_: value)
    for markup in (html, brief):
        assert "Why this was flagged for this site" in markup
        assert "Measured on this page: <strong>4.8 s</strong>" in markup
        assert "Good is at or below 2.5 s on mobile" in markup
        assert "Above the good point." in markup
        assert "1.2 s; 121 KiB; LCP 900 ms" in markup
        assert "<code>button-has-visible-text</code> — Element does not have inner text" in markup
        assert "<code>future-check</code></li>" in markup
        assert "Fix all of:" in markup
    # The brief fix list and the full finding list each render the block.
    assert html.count('<div class="why">') == 4
    assert "was not collected for this report" in html
    assert "Page evidence" not in html


def test_opt_in_report_shows_escaped_evidence_and_says_it_was_included() -> None:
    payload = _payload(included=True, detail=True)
    html = render_website_report(payload)
    assert "Page-specific evidence was included" in html
    assert "Page evidence (1 of 7 items)" in html
    assert "<code>https://cdn.example.com/app.css</code>" in html
    assert "&lt;img src=&quot;https://img.example.com/a.png&quot; alt=&quot;&quot;&gt;" in html
    assert "Layout shift score: <code>0.21</code>" in html
    assert "Page evidence for this element" in html
    assert "axe failure summary" in html
    assert 'href="https://cdn.example.com' not in html


def test_hostile_values_are_escaped_and_bounded() -> None:
    payload = _payload(included=True, detail=True)
    axe = payload["runs"][1]["findings"][0]
    axe["elements"][0]["selector"] = HOSTILE
    axe["elements"][0]["fix_any"] = ["<b>bad</b>", "aria-label", 7, None]
    axe["check_explanations"]["aria-label"] = HOSTILE + "\x00\u2028" + "x" * 5000
    axe["elements"][0]["evidence"] = {"html": HOSTILE * 50, "failure_summary": HOSTILE}
    lighthouse = payload["runs"][0]["findings"][0]
    lighthouse["measurement"]["display_value"] = HOSTILE
    lighthouse["measurement"]["threshold"]["source_url"] = "javascript:alert(1)"
    lighthouse["evidence"]["items"] = [
        {"url": "javascript:alert(1)", "html": HOSTILE},
        {"url": "https://user:pw@example.com/x?token=PRIVATE#frag"},
        {"url": "https://example.com/ok?token=PRIVATE"},
    ] * 10
    report = render_website_report(payload)
    assert "<script>" not in report and "<img src=x" not in report and "<b>bad" not in report
    markup = why_html(axe) + why_html(lighthouse)
    assert "<script" not in markup and "<img" not in markup and "<b>" not in markup
    assert "javascript:" not in markup and "user:pw" not in markup and "PRIVATE" not in markup
    assert chr(0) not in markup and chr(0x2028) not in markup
    assert "<code>aria-label</code>" in markup and "bad" not in markup
    block = why_html(lighthouse)
    assert "Measured on this page: <strong>4.8 s</strong>" in block
    assert 'href="' not in block
    assert 0 < block.count('<li><ul class="why-evidence">') <= 10
    assert "<code>https://example.com/ok</code>" in block
    assert set(_tags(why_html(axe))) <= {
        "div",
        "h4",
        "p",
        "ul",
        "li",
        "code",
        "details",
        "summary",
        "pre",
    }


def test_legacy_payload_without_new_fields_renders_without_blocks_or_statement() -> None:
    payload = _payload(included=None)
    for run in payload["runs"]:
        for finding in run["findings"]:
            for key in ("measurement", "elements", "check_explanations", "evidence"):
                finding.pop(key, None)
    html = render_website_report(payload)
    markdown = render_website_markdown(payload)
    assert '<div class="why">' not in html and "Finding detail:" not in html
    assert "Why this was flagged" not in markdown and "Finding detail" not in markdown
    assert "Buttons must have discernible text" in markdown
    malformed = _payload()
    malformed["finding_detail"] = "yes"
    malformed["runs"][0]["findings"][0]["measurement"] = ["not", "a", "mapping"]
    malformed["runs"][1]["findings"][0]["elements"] = "nope"
    assert '<div class="why">' not in render_website_report(malformed)


def test_markdown_report_lists_why_and_escapes() -> None:
    payload = _payload(included=True, detail=True)
    payload["runs"][1]["findings"][0]["elements"][0]["evidence"]["html"] = "<b>`x`</b>|*"
    markdown = render_website_markdown(payload)
    assert markdown.startswith("# CodeSpyglass website assessment\n")
    assert "- Finding detail: Page-specific evidence was included" in markdown
    assert "## Fix in this order" in markdown
    assert "Measured on this page: **4.8 s**. Good is at or below 2.5 s on mobile" in markdown
    assert "`button-has-visible-text` — Element does not have inner text" in markdown
    assert "Page evidence: Resource: `https://cdn.example.com/app.css`" in markdown
    assert "``<b>`x`</b>|*``" in markdown
    assert "[How to fix this](<https://dequeuniversity.com/rules/axe/4.14/button-name>)" in markdown
    default = render_website_markdown(_payload())
    assert "was not collected for this report" in default and "Page evidence" not in default
    lines = why_markdown({"measurement": {"value": 1, "unit": "ms", "threshold": None}})
    assert lines[-1].endswith("**1 ms**.")


def test_write_report_adds_markdown_next_to_html_and_json(
    runner: list[dict[str, Any]], tmp_path: Path
) -> None:
    result = web.assess_website("https://example.com", ["axe"])
    report = web.write_website_report(result, tmp_path / "out")
    markdown = report.with_name("report.md").read_text(encoding="utf-8")
    assert "Why this was flagged for this site" in markdown
    assert json.loads(report.with_name("results.json").read_text(encoding="utf-8")) == result


# --- schema contract ------------------------------------------------------------------


def _resolve(schema: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in node:
        node = schema["$defs"][node["$ref"].rsplit("/", 1)[1]]
    return node


def _type_ok(value: object, expected: str) -> bool:
    return {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "boolean": isinstance(value, bool),
        "null": value is None,
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, int | float) and not isinstance(value, bool),
    }[expected]


def _validate(schema: dict[str, Any], node: dict[str, Any], value: object, path: str) -> None:
    """Small 2020-12 subset validator (stdlib only) for the keywords this schema uses."""
    node = _resolve(schema, node)
    if "anyOf" in node:
        errors = []
        for option in node["anyOf"]:
            try:
                _validate(schema, option, value, path)
                return
            except AssertionError as error:
                errors.append(str(error))
        raise AssertionError(f"{path}: no anyOf branch matched: {errors}")
    if "const" in node:
        assert value == node["const"], path
    if "enum" in node:
        assert value in node["enum"], f"{path}: {value!r}"
    if "type" in node:
        types = node["type"] if isinstance(node["type"], list) else [node["type"]]
        assert any(_type_ok(value, kind) for kind in types), f"{path}: {value!r} not {types}"
    if isinstance(value, str):
        assert len(value) <= node.get("maxLength", len(value)), path
        if "pattern" in node:
            assert re.search(node["pattern"], value), f"{path}: {value!r}"
    if isinstance(value, int | float) and not isinstance(value, bool):
        assert value >= node.get("minimum", value) and value <= node.get("maximum", value), path
    if isinstance(value, list):
        assert len(value) <= node.get("maxItems", len(value)), path
        for index, item in enumerate(value):
            if "items" in node:
                _validate(schema, node["items"], item, f"{path}[{index}]")
    if isinstance(value, dict):
        for key in node.get("required", []):
            assert key in value, f"{path}: missing {key}"
        properties = node.get("properties", {})
        extra = node.get("additionalProperties", True)
        for key, item in value.items():
            if key in properties:
                _validate(schema, properties[key], item, f"{path}.{key}")
            elif extra is False:
                raise AssertionError(f"{path}: unexpected {key}")
            elif isinstance(extra, dict):
                _validate(schema, extra, item, f"{path}.{key}")


@pytest.mark.parametrize(
    "payload",
    [_payload(), _payload(included=True, detail=True), _payload(included=None)],
    ids=["default", "opt-in", "legacy"],
)
def test_results_match_the_published_schema(payload: dict[str, Any]) -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert schema["$schema"].endswith("2020-12/schema")
    _validate(schema, schema, payload, "$")


def test_schema_rejects_unknown_finding_fields_and_page_text_in_default_shapes() -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    payload = _payload()
    payload["runs"][1]["findings"][0]["elements"][0]["html"] = "<b>page</b>"
    with pytest.raises(AssertionError, match="unexpected html"):
        _validate(schema, schema, payload, "$")
    payload = _payload(included=True, detail=True)
    payload["runs"][0]["findings"][0]["evidence"]["items"][0]["url"] = "https://x/?q=1"
    with pytest.raises(AssertionError):
        _validate(schema, schema, payload, "$")


def test_pagespeed_and_assessment_output_match_the_schema(runner: list[dict[str, Any]]) -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    result = web.assess_website("https://example.com", ["lighthouse", "axe"], finding_detail=True)
    _validate(schema, schema, result, "$")
    row = normalize_pagespeed(
        {
            "lighthouseResult": {
                "categories": {"performance": {"score": 0.4}},
                "audits": {
                    "speed-index": {
                        "score": 0.2,
                        "title": "Speed Index",
                        "numericValue": 5000,
                        "numericUnit": "millisecond",
                    }
                },
            }
        }
    )
    row.pop("id")
    row.update(tool_id="pagespeed", label="Google PageSpeed Insights")
    _validate(schema, schema["$defs"]["Run"], row, "$.pagespeed")
