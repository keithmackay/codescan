"""Navigation colors summarize only existing section ratings."""

from dataclasses import replace
from html.parser import HTMLParser

from codespyglass.priorities import build_priority_assessments
from codespyglass.renderers.section_navigation import render_report_navigation


class _Links(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links = {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self.links[attrs["href"]] = attrs


def _rated(metric_id, level):
    row = next(row for row in build_priority_assessments() if row.metric_id == metric_id)
    return replace(row, level=level)


def test_unrated_sections_remain_grey_and_keep_offline_destinations():
    html = render_report_navigation([], has_external_tools=True)
    links = _Links(html).links
    assert all("priority-unknown" in row["class"] for row in links.values())
    assert "evidence.html" in links and "#evidence-explorer" not in links
    assert "download" in links["results.json"]
    assert "remediation.html" not in links
    assert "#external-tools" in links
    assert "Grey means not graded" in html


def test_worst_existing_grade_wins_without_converting_descriptive_sections():
    rows = [
        _rated("maintainability.branching", 2),
        _rated("testing.coverage_evidence", 5),
        _rated("dependencies.known_advisories", 1),
    ]
    links = _Links(render_report_navigation(rows, has_action_plan=True)).links
    for href in ("#summary", "#technical-evidence", "remediation.html"):
        assert "priority-1" in links[href]["class"]
        assert "Most urgent rated metric" in links[href]["title"]
    for href in ("#what-it-is", "#developer-activity", "#what-is-missing", "#analyzers"):
        assert "priority-unknown" in links[href]["class"]


def test_action_page_uses_only_its_metrics_and_orange_keeps_grade_two():
    rows = [
        _rated("maintainability.branching", 1),
        _rated("dependencies.known_advisories", 2),
    ]
    html = render_report_navigation(rows, has_action_plan=True)
    links = _Links(html).links
    assert "priority-1" in links["#summary"]["class"]
    assert "priority-2" in links["remediation.html"]["class"]
    assert "Strongly recommend fixing" in links["remediation.html"]["title"]
    assert "nav-grade" in html


def test_ungraded_action_metrics_do_not_inherit_unrelated_good_scores():
    links = _Links(
        render_report_navigation([_rated("testing.coverage_evidence", 5)], has_action_plan=True)
    ).links
    assert "priority-5" in links["#summary"]["class"]
    assert "priority-unknown" in links["remediation.html"]["class"]
