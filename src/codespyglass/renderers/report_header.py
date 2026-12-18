"""Shared assessment/evidence identity, source date, contact and sibling routes."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from html import escape
from typing import Any, Literal

from codespyglass import TAGLINE
from codespyglass.report_links import SiblingReportLink, render_sibling_links
from codespyglass.run_contact import RunContact, RunContactError, mailto_href, parse_run_contact

REPORT_HEADER_STYLE = """
.report-header{margin:0;padding:1.4rem max(1rem,calc((100vw - 1160px)/2));background:#10283f;color:#fff;overflow-wrap:anywhere}
.report-header-inner{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,auto);gap:.8rem 2rem;align-items:start}
.report-header .report-header-side{min-width:0;max-width:34rem;text-align:right}
.report-header .report-header-title{margin:0 0 .3rem;color:#afc9d7;text-transform:uppercase;letter-spacing:.1em;font-size:.78rem;font-weight:700}
.report-header h1{margin:.15rem 0;font-size:clamp(1.8rem,4vw,3rem);line-height:1.15;color:#fff}
.report-header .report-header-date{margin:.35rem 0 0;color:#dce8f0;font-size:.95rem}
.report-header .report-header-tagline{margin:.2rem 0 0;color:#afc9d7;font-size:.8rem;font-style:italic}
.report-header .report-header-contact{margin:.9rem 0 0;padding:.2rem 0;max-width:34rem;min-width:0;color:#dce8f0;font-size:.9rem;line-height:1.55;font-style:normal}
.report-header-contact>*{display:block}.report-header-contact .report-header-contact-label{font-size:.75rem;font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:#afc9d7}
.report-header-contact a{display:inline-flex;justify-content:flex-end;align-items:center;min-height:32px;max-width:100%}
.report-header a{color:#e0f2fe;text-underline-offset:.18em}.report-header a:hover{text-decoration-thickness:2px}.report-header a:focus-visible{outline:3px solid #facc15;outline-offset:4px;border-radius:3px}
.report-header .report-header-pages{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:.5rem 1.2rem;margin:.25rem 0 0;font-size:.9rem;min-width:0}
.report-header-pages a{display:inline-flex;align-items:center;min-height:32px;padding:.2rem 0}.report-header-pages a[aria-current="page"]{font-weight:750;text-decoration-thickness:2px}
@media(max-width:600px){.report-header{padding:1.1rem 1rem}.report-header-inner{grid-template-columns:minmax(0,1fr);gap:.7rem}.report-header .report-header-side{max-width:none;text-align:left}.report-header .report-header-contact{max-width:none}.report-header-contact a{justify-content:flex-start}}
"""


TAGLINE_MARKUP = '<p class="report-header-tagline">' + escape(TAGLINE) + "</p>"


def source_scan_date_label(finished_at: object = None, started_at: object = None) -> str:
    """Use an aware source timestamp, never the date a report was re-rendered."""
    for value in (finished_at, started_at):
        stamp = value
        if isinstance(stamp, str):
            try:
                stamp = datetime.fromisoformat(stamp)
            except ValueError:
                continue
        if isinstance(stamp, datetime) and stamp.tzinfo is not None:
            try:
                if stamp.utcoffset() is None:
                    continue
                return stamp.astimezone(UTC).date().isoformat()
            except (OverflowError, ValueError):
                continue
    return "Date not recorded"


def _display_text(value: str) -> str:
    """Keep arbitrary saved project/title strings safe to encode and display."""
    normalized = value.encode("utf-8", errors="replace").decode("utf-8")
    normalized = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "\ufffd", normalized)
    if len(normalized) > 2_000:
        normalized = normalized[:2_000] + " … [truncated; browse full evidence below]"
    return escape(normalized)


def render_report_header(
    root_label: str,
    date_label: str,
    title: str,
    contact: Mapping[str, Any] | RunContact | None = None,
    active_page: Literal["report", "evidence"] = "report",
    sibling_links: Sequence[SiblingReportLink] = (),
) -> str:
    """Render validated contact metadata; omit malformed legacy contact records."""
    try:
        validated = contact if isinstance(contact, RunContact) else parse_run_contact(contact)
    except (RunContactError, TypeError):
        validated = None
    contact_markup = ""
    if validated is not None:
        contact_markup = (
            '<address class="report-header-contact" aria-label="Run contact">'
            '<span class="report-header-contact-label">Run contact</span>'
            "<span>" + escape(validated.name) + "</span>"
            '<a href="'
            + escape(mailto_href(validated.email), quote=True)
            + '">'
            + escape(validated.email)
            + "</a>"
            + ("<span>" + escape(validated.phone) + "</span>" if validated.phone else "")
            + "</address>"
        )
    links = "".join(
        '<a href="'
        + filename
        + '"'
        + (' aria-current="page"' if page == active_page else "")
        + ">"
        + label
        + "</a>"
        for page, filename, label in (
            ("report", "report.html", "Assessment"),
            ("evidence", "evidence.html", "Complete evidence"),
        )
    )
    return (
        '<header id="top" class="report-header"><div class="report-header-inner">'
        '<div class="report-header-heading"><h1>' + _display_text(root_label) + "</h1>"
        '<p class="report-header-date">' + _display_text(date_label) + "</p></div>"
        '<div class="report-header-side"><p class="report-header-title">'
        + _display_text(title)
        + "</p>"
        + TAGLINE_MARKUP
        + contact_markup
        + "</div>"
        + '<nav class="report-header-pages" aria-label="Report pages">'
        + links
        + render_sibling_links(sibling_links)
        + "</nav>"
        "</div></header>"
    )
