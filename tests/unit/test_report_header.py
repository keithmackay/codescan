"""Both offline pages share source identity, contact and safe relative navigation."""

import json
import re
from dataclasses import asdict
from datetime import UTC, datetime, timedelta, timezone
from html import unescape
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

import pytest

from codespyglass.renderers.evidence_explorer import render_evidence_report
from codespyglass.renderers.html import render_html_report
from codespyglass.renderers.report_header import render_report_header, source_scan_date_label
from codespyglass.run_contact import RunContact


def _header(markup):
    return re.search(r"<header\b[^>]*>.*?</header>", markup, flags=re.DOTALL).group(0)


class HeaderAudit(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.links = []
        self.tags = []
        self.ids = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        self.tags.append(tag)
        if tag == "a":
            self.links.append(fields)
        if "id" in fields:
            self.ids.append(fields["id"])


def test_both_headers_share_source_date_project_contact_and_relative_sibling_routes():
    contact = RunContact("Alex & Morgan", "alex+scan@example.test", "+1 (212) 555-0199")
    payload = {
        "schema_version": "1.0",
        "root_label": "Example <project>",
        "finished_at": "2026-12-05T00:15:00+02:00",
        "files": [],
        "findings": [],
        "analyzers": [],
        "run_contact": asdict(contact),
    }
    raw = json.dumps(payload)
    main = render_html_report(
        payload["root_label"], [], results_json=raw, separate_evidence_page=True
    )
    evidence = render_evidence_report(raw)
    headers = [_header(main), _header(evidence)]
    for header, active in zip(headers, ("report.html", "evidence.html"), strict=True):
        audit = HeaderAudit(header)
        assert "<h1>Example &lt;project&gt;</h1>" in header
        assert "2026-12-04" in header
        assert "Alex &amp; Morgan" in header and "+1 (212) 555-0199" in header
        assert len(audit.ids) == len(set(audit.ids))
        assert [link["href"] for link in audit.links if not link["href"].startswith("mailto:")] == [
            "report.html",
            "evidence.html",
        ]
        assert [link["href"] for link in audit.links if link.get("aria-current") == "page"] == [
            active
        ]
        mail = next(link["href"] for link in audit.links if link["href"].startswith("mailto:"))
        assert mail == "mailto:alex%2Bscan@example.test"
        assert unquote(urlsplit(mail).path) == contact.email
        assert not urlsplit(mail).query and not urlsplit(mail).fragment
    normalized = [
        header.replace("CodeSpyglass assessment", "TITLE")
        .replace("Complete evidence</p>", "TITLE</p>")
        .replace(' aria-current="page"', "")
        for header in headers
    ]
    assert normalized[0] == normalized[1]
    assert json.loads(raw) == payload


def test_explicit_contact_is_used_without_inventing_source_date_or_modifying_saved_json():
    raw = json.dumps({"schema_version": "1.0", "files": [], "findings": [], "analyzers": []})
    report = render_html_report(
        "legacy", [], results_json=raw, run_contact=RunContact("Runner", "runner@example.test")
    )
    header = _header(report)
    assert "Runner" in header and "runner@example.test" in header
    assert "Date not recorded" in header
    assert "run_contact" not in json.loads(raw)
    legacy = _header(render_evidence_report(raw))
    assert "report-header-contact" not in legacy
    assert "Date not recorded" in legacy


def test_direct_report_fallback_json_retains_explicit_contact_and_unknown_header_date():
    contact = RunContact("Runner", "runner@example.test")
    report = render_html_report("legacy", [], run_contact=contact)
    embedded = re.search(
        r'<script type="application/json" id="codespyglass-evidence-data">(.*?)</script>',
        report,
        flags=re.DOTALL,
    ).group(1)
    assert json.loads(embedded)["run_contact"] == asdict(contact)
    assert "Date not recorded" in _header(report)


@pytest.mark.parametrize(
    "contact",
    [
        {"name": "Incomplete"},
        {"name": "Bad\r\nname", "email": "valid@example.test"},
        {"name": "Valid name", "email": "valid@example.test?subject=secret"},
        {"name": "Valid name", "email": "valid@example.test#fragment"},
        {"name": "Valid name", "email": "valid@example.test\r\nBcc:secret@example.test"},
        {"name": ["wrong type"], "email": "valid@example.test"},
        "not a contact record",
    ],
)
def test_invalid_legacy_contacts_are_omitted_from_both_headers(contact):
    raw = json.dumps({"schema_version": "1.0", "run_contact": contact})
    for markup in (render_html_report("legacy", [], results_json=raw), render_evidence_report(raw)):
        header = _header(markup)
        assert "report-header-contact" not in header
        assert "mailto:" not in header


def test_header_escapes_every_display_field_and_ignores_unknown_contact_keys():
    hostile = '<img src=x onerror="FAIL()"> & "'
    header = render_report_header(
        hostile,
        hostile,
        hostile,
        {"name": "A & B", "email": "runner@example.test", "unknown": hostile},
    )
    audit = HeaderAudit(header)
    assert "img" not in audit.tags and "script" not in audit.tags
    assert "&lt;img" in header
    assert unescape(header).count(hostile) == 3
    assert "A &amp; B" in header
    assert "unknown" not in header


def test_header_normalizes_unencodable_project_text_and_clips_display_without_data_mutation():
    label = "Project\udcff\x85" + "x" * 2_100
    header = render_report_header(label, "Date not recorded", "CodeSpyglass assessment")
    assert "Project?\ufffd" in header
    assert "truncated; browse full evidence below" in header
    assert "\x85" not in header
    header.encode("utf-8")


@pytest.mark.parametrize(
    "finished,started,expected",
    [
        (None, None, "Date not recorded"),
        ("bad date", "2026-12-04T23:00:00Z", "2026-12-04"),
        ("2026-12-05T00:00:00+02:00", None, "2026-12-04"),
        ("2026-12-04T23:00:00-02:00", None, "2026-12-05"),
        (datetime(2026, 12, 4, 23, tzinfo=UTC), None, "2026-12-04"),
        (datetime(2026, 12, 5, tzinfo=timezone(timedelta(hours=2))), None, "2026-12-04"),
        (datetime(2026, 12, 5), None, "Date not recorded"),
        ("2026-12-05", None, "Date not recorded"),
        ("0001-01-01T00:00:00Z", None, "0001-01-01"),
    ],
)
def test_shared_date_is_utc_source_time_with_honest_legacy_fallback(finished, started, expected):
    assert source_scan_date_label(finished, started) == expected


def test_title_tagline_and_contact_sit_together_at_the_right_end():
    contact = RunContact("Runner", "runner@example.test")
    header = render_report_header("proj", "2026-01-02", "CodeSpyglass assessment", contact=contact)
    heading, side = header.split('<div class="report-header-side">')
    assert "<h1>proj</h1>" in heading and "report-header-date" in heading
    assert "report-header-title" not in heading and "report-header-contact" not in heading
    order = [side.index(m) for m in ("report-header-title", "report-header-tagline", "Run contact")]
    assert order == sorted(order)
