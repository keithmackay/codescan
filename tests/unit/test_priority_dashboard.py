import re
from dataclasses import replace
from html.parser import HTMLParser

from codespyglass.priorities import PriorityAssessment, PriorityCriterion, PriorityExample
from codespyglass.renderers.html import render_html_report
from codespyglass.renderers.priority_dashboard import priority_anchor


def _assessment(metric_id: str, level: int | None) -> PriorityAssessment:
    return PriorityAssessment(
        metric_id=metric_id,
        title=f"Metric {metric_id}",
        level=level,
        summary="Three measured examples need review.",
        action="Review the affected code and add regression checks.",
        next_target="Reach the next level when fewer than two examples remain.",
        target_level=level + 1 if level and level < 5 else None,
        evidence_refs=["untrusted:<script>"],
        coverage="9 of 10 project files measured; one unreadable.",
        confidence="medium",
        criteria=[PriorityCriterion(i, f"Criterion {i}") for i in range(1, 6)],
        examples=[PriorityExample("src/<script>.py", 7, "12 branches; threshold 10")],
    )


class _DashboardAudit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.metric_ids = []
        self.open_metrics = []
        self.fragments = []
        self.ids = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids.append(attrs["id"])
        if tag == "details" and attrs.get("class") == "priority-metric":
            self.metric_ids.append(attrs["id"])
            if "open" in attrs:
                self.open_metrics.append(attrs["id"])
        if tag == "a" and attrs.get("href", "").startswith("#"):
            self.fragments.append(attrs["href"][1:])


def test_dashboard_prioritizes_problems_and_keeps_unknowns_separate():
    assessments = [_assessment(f"metric-{i}", i) for i in (5, 3, 1, 4, 2)]
    assessments.append(_assessment("unknown", None))
    report = render_html_report("project", [], priority_assessments=assessments)
    audit = _DashboardAudit()
    audit.feed(report)

    assert audit.metric_ids == [priority_anchor(f"metric-{i}") for i in range(1, 6)]
    assert not audit.open_metrics
    assert len(audit.ids) == len(set(audit.ids))
    assert set(audit.fragments) <= set(audit.ids)
    assert "Good practices and smaller improvements (2)" in report
    assert "3. What is missing" in report
    assert "Metric unknown" in report.split('id="what-is-missing"', 1)[1]
    assert "Needs evidence" in report
    assert "Next target: level 2" in report
    assert "Why this priority" in report
    assert "Recommended action" in report
    assert "Criterion 5" in report
    assert "9 of 10 project files" in report
    assert "src/&lt;script&gt;.py:7" in report
    assert "12 branches; threshold 10" in report
    assert "untrusted:&lt;script&gt;" in report
    assert "<script" not in re.sub(r"<script\b[^>]*>.*?</script>", "", report, flags=re.DOTALL)
    assert "0–4" not in report
    assert "No numeric grade is assigned" not in report


def test_dashboard_empty_evidence_does_not_claim_best_practice():
    report = render_html_report("project", [], priority_assessments=[])
    assert "No measured metric is rated 1–3" in report
    assert 'class="priority-metric"' not in report
    assert "0 metrics:</span>" in report
    assert "Good practices and smaller improvements" not in report


def test_dashboard_caps_example_and_reference_collections():
    assessment = _assessment("bounded", 2)
    assessment = replace(
        assessment,
        examples=[PriorityExample(f"example-{i}.py", i, "measurement") for i in range(10)],
        evidence_refs=[f"source:{i}" for i in range(40)],
    )
    report = render_html_report("project", [], priority_assessments=[assessment])
    assert "example-9.py" in report
    assert "example-10.py" not in report
    assert "source:29" in report
    assert "source:30" not in re.sub(r"<script\b[^>]*>.*?</script>", "", report, flags=re.DOTALL)
    assert "source:30" in report  # Retained in the complete embedded evidence.
    assert "full evidence" in report
