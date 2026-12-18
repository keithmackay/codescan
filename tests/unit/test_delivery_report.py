from __future__ import annotations

from copy import deepcopy

import pytest

from codespyglass.delivery_report import DeliveryReportError, render_delivery_report


def _report() -> dict[str, object]:
    categories = ("Innovation", "KTLO", "Maintenance", "Unknown")
    quarters = []
    for index in range(12):
        counts = {category: 0 for category in categories}
        counts["Unknown"] = 2
        quarters.append(
            {
                "period": f"2024-Q{index % 4 + 1}",
                "status": "completed",
                "eligible_commits": 2,
                "counts": counts,
                "shares": {category: counts[category] / 2 for category in categories},
            }
        )
    qtd_counts = {category: 0 for category in categories}
    qtd_counts["Innovation"] = 1
    return {
        "schema_version": "1.0",
        "collected_at": "2026-12-14T12:00:00Z",
        "status": "completed",
        "coverage": {
            "eligible_commits": 24,
            "classified_commits": 0,
            "classification_share": 0.0,
            "linked_commits": None,
            "linkage_coverage": None,
            "excluded_merge_commits": 3,
            "excluded_empty_or_out_of_scope_commits": 2,
            "omitted_commits": 0,
        },
        "quarters": quarters,
        "quarter_to_date": {
            "period": "2026-Q4 to date",
            "status": "completed",
            "eligible_commits": 1,
            "counts": qtd_counts,
            "shares": {category: qtd_counts[category] for category in categories},
        },
        "limitations": ["The mix describes commit counts, not effort."],
    }


def test_static_report_shows_coverage_unknown_and_all_quarter_counts():
    html = render_delivery_report(_report())

    assert "Quarterly work mix" in html
    assert 'role="img"' in html
    assert 'aria-label="Work category legend"' in html
    assert "Unknown" in html
    assert "24" in html
    assert "2026-Q4 to date" in html
    assert "Verified tracker linkage" in html
    assert "Not available" in html
    assert "<script" not in html
    assert "https://" not in html


def test_renderer_escapes_untrusted_period_and_limitation_text():
    data = _report()
    data["quarters"] = deepcopy(data["quarters"])
    data["quarters"][0]["period"] = "<img src=x onerror=alert(1)>"
    data["limitations"] = ["<script>alert('x')</script>"]

    html = render_delivery_report(data)

    assert "&lt;img src=x onerror=alert(1)&gt;" in html
    assert "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;" in html
    assert "<img src=x" not in html
    assert "<script>" not in html


@pytest.mark.parametrize(
    "mutate",
    [
        lambda report: report["quarters"][0]["counts"].__setitem__("KTLO", 1),
        lambda report: report["quarters"][0].__setitem__("status", []),
        lambda report: report["coverage"].__setitem__("classified_commits", 1),
        lambda report: report["quarters"].pop(),
        lambda report: report["coverage"].__setitem__("eligible_commits", True),
    ],
)
def test_renderer_rejects_invalid_or_inconsistent_data(mutate):
    data = _report()
    mutate(data)

    with pytest.raises(DeliveryReportError):
        render_delivery_report(data)
