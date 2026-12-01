"""Public contributor evidence, exact filtered counts and standalone rendering."""

import json
import shutil
import subprocess
from html import escape
from html.parser import HTMLParser

import pytest

from codescan.renderers.developer_activity import (
    _AGGREGATION,
    _CONTROLLER,
    DEVELOPER_STYLE,
    render_developer_activity,
)

NODE = shutil.which("node")


def sample():
    return {
        "version": "1.0",
        "status": "completed",
        "since": "2024-01-01",
        "until": "2024-03-31",
        "first_commit_at": "2024-01-10T00:00:00Z",
        "last_commit_at": "2024-03-10T00:00:00Z",
        "time_basis": "UTC committer timestamp; attributed to commit author",
        "totals": {"commits": 10, "file_change_entries": 18, "additions": 90, "deletions": 20},
        "developers": [
            {
                "id": "dev01",
                "label": "dev 01",
                "commits": 7,
                "repository_count": 2,
                "file_change_entries": 12,
                "additions": 60,
                "deletions": 10,
                "first_commit_at": "2024-01-10T00:00:00Z",
                "last_commit_at": "2024-03-10T00:00:00Z",
            },
            {
                "id": "dev02",
                "label": "dev 02",
                "commits": 3,
                "repository_count": 2,
                "file_change_entries": 6,
                "additions": 30,
                "deletions": 10,
            },
        ],
        "repositories": [
            {
                "path": "api",
                "name": "API",
                "status": "completed",
                "commits": 4,
                "shallow": False,
                "commit_limit_reached": False,
                "reason": None,
            },
            {
                "path": "web",
                "name": "Web",
                "status": "completed",
                "commits": 6,
                "shallow": False,
                "commit_limit_reached": False,
                "reason": None,
            },
        ],
        "timeline": [
            {"repository": "api", "developer_id": "dev01", "month": "2024-01", "commits": 2},
            {"repository": "api", "developer_id": "dev01", "month": "2024-03", "commits": 1},
            {"repository": "api", "developer_id": "dev02", "month": "2024-01", "commits": 1},
            {"repository": "web", "developer_id": "dev01", "month": "2024-02", "commits": 4},
            {"repository": "web", "developer_id": "dev02", "month": "2024-02", "commits": 2},
        ],
        "repository_developers": [
            {
                "repository": "api",
                "developer_id": "dev01",
                "commits": 3,
                "file_change_entries": 5,
                "additions": 30,
                "deletions": 5,
            },
            {
                "repository": "api",
                "developer_id": "dev02",
                "commits": 1,
                "file_change_entries": 3,
                "additions": 10,
                "deletions": 5,
            },
            {
                "repository": "web",
                "developer_id": "dev01",
                "commits": 4,
                "file_change_entries": 7,
                "additions": 30,
                "deletions": 5,
            },
            {
                "repository": "web",
                "developer_id": "dev02",
                "commits": 2,
                "file_change_entries": 3,
                "additions": 20,
                "deletions": 5,
            },
        ],
        "areas": [
            {
                "repository": "api",
                "developer_id": "dev01",
                "area": "services",
                "commits": 3,
                "file_change_entries": 5,
                "additions": 30,
                "deletions": 5,
            },
            {
                "repository": "web",
                "developer_id": "dev01",
                "area": "components",
                "commits": 4,
                "file_change_entries": 7,
                "additions": 30,
                "deletions": 5,
            },
            {
                "repository": "api",
                "developer_id": "dev02",
                "area": "tests",
                "commits": 1,
                "file_change_entries": 3,
                "additions": 10,
                "deletions": 5,
            },
        ],
        "limitations": ["Collected history only; shared history is not globally deduplicated."],
    }


def render(report):
    return render_developer_activity(report, escape=lambda value: escape(str(value), quote=True))


class Audit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.tags = []
        self.scripts = []
        self.current = None
        self.inputs = []
        self.labels = []
        self.external = []
        self.pre_text = []
        self.in_pre = False
        self.tbody_rows = 0

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        self.tags.append(tag)
        if attrs.get("id"):
            self.ids.append(attrs["id"])
        if tag == "script":
            self.current = {"id": attrs.get("id"), "text": ""}
            self.scripts.append(self.current)
        if attrs.get("src"):
            self.external.append(attrs["src"])
        if tag == "select":
            self.inputs.append(attrs.get("id"))
        if tag == "label":
            self.labels.append(attrs.get("for"))
        if tag == "pre":
            self.in_pre = True
        if tag == "tr":
            self.tbody_rows += 1

    def handle_endtag(self, tag):
        if tag == "script":
            self.current = None
        if tag == "pre":
            self.in_pre = False

    def handle_data(self, data):
        if self.current is not None:
            self.current["text"] += data
        if self.in_pre:
            self.pre_text.append(data)


def view(report, product="", selected=None, mode="aggregate"):
    if not NODE:
        pytest.skip("Node.js unavailable")
    code = (
        _AGGREGATION
        + "\nconst fs=require('fs'),input=JSON.parse(fs.readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(buildDeveloperActivityView(input.report,input.product,input.selected,input.mode)));"
    )
    completed = subprocess.run(
        [NODE, "-e", code],
        input=json.dumps(
            {"report": report, "product": product, "selected": selected, "mode": mode}
        ),
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    return json.loads(completed.stdout)


def test_public_report_is_losslessly_embedded_and_hostile_fields_stay_inert():
    report = sample()
    hostile = "</script><img src=x onerror=alert(1)>\u2028&"
    report["developers"][0]["label"] = hostile
    report["areas"][0]["area"] = hostile
    report["limitations"].append(hostile)
    output = render(report)
    audit = Audit()
    audit.feed(output)
    assert "img" not in audit.tags
    assert len(audit.ids) == len(set(audit.ids))
    assert set(audit.inputs) <= set(audit.labels)
    assert not audit.external
    assert len(audit.scripts) == 2
    payload = next(
        item["text"] for item in audit.scripts if item["id"] == "codescan-developer-data"
    )
    assert json.loads(payload) == report
    assert "<" not in payload and "&" not in payload
    assert "innerHTML" not in _CONTROLLER and "eval(" not in _CONTROLLER


def test_complete_native_roster_activity_and_areas_remain_readable_without_javascript():
    output = render(sample())
    assert "Contributor roster" in output
    assert "Complete monthly commit records" in output
    assert "Complete repository / contributor records" in output
    assert "Complete changed-area records" in output
    assert "services" in output and "components" in output
    assert "dev 01" in output and "dev 02" in output
    assert "UTC committer timestamp; attributed to commit author" in output
    assert "separate private CSV" in output
    assert "download=" not in output
    assert "not working hours, productivity, expertise" in output
    assert "<noscript>" in output


def test_large_native_dataset_has_bounded_preview_and_complete_compact_text():
    report = sample()
    report["areas"] = [
        {
            "repository": "api",
            "developer_id": "dev01",
            "area": f"area-{index:04}",
            "commits": 1,
            "file_change_entries": 1,
            "additions": 1,
            "deletions": 0,
            "binary_file_entries": 0,
        }
        for index in range(1002)
    ]
    output = render(report)
    audit = Audit()
    audit.feed(output)
    assert "Preview: 1,000 of 1,002 rows" in output
    assert "Read all 1,002 rows as a compact text table" in output
    assert "area-1001" in "".join(audit.pre_text)
    assert audit.tbody_rows < 1100


def test_missing_unmeasured_and_empty_activity_are_distinct():
    assert "was not collected" in render(None)
    assert "<script" not in render(None)
    report = sample()
    report["status"] = "skipped"
    report["totals"]["commits"] = None
    assert "Not measured" in render(report)
    report = {
        "version": "1.0",
        "status": "completed",
        "totals": {"commits": 0},
        "developers": [],
        "repositories": [{"path": "empty", "status": "completed", "commits": 0}],
        "timeline": [],
        "repository_developers": [],
        "areas": [],
    }
    result = view(report)
    assert result["totals"]["commits"] == 0
    assert result["monthly"] == []
    assert result["repositories"][0]["total"] == 0


def test_filters_sum_products_and_contributors_and_fill_month_gaps():
    all_products = view(sample(), mode="developer")
    assert all_products["totals"]["commits"] == 10
    assert [item["total"] for item in all_products["monthly"]] == [3, 6, 1]
    assert sum(item["total"] for item in all_products["repositories"]) == 10
    api = view(sample(), product="api", selected=["dev01"], mode="developer")
    assert api["totals"]["commits"] == 3
    assert [item["month"] for item in api["monthly"]] == ["2024-01", "2024-02", "2024-03"]
    assert [item["total"] for item in api["monthly"]] == [2, 0, 1]
    assert {item["repository"] for item in api["areas"]} == {"api"}
    for item in api["monthly"]:
        assert sum(segment["commits"] for segment in item["segments"]) == item["total"]


def test_labels_and_colors_do_not_renumber_after_selection_or_product_filter():
    all_rows = view(sample(), mode="developer")
    only_second = view(sample(), product="api", selected=["dev02"], mode="developer")
    before = next(series for series in all_rows["series"] if series["id"] == "dev02")
    assert only_second["series"][0] == before
    assert only_second["series"][0]["label"] == "dev 02"
    assert [item["total"] for item in only_second["monthly"]] == [1, 0, 0]


def test_chart_top_contributors_plus_other_preserve_every_selected_commit():
    report = sample()
    report["developers"] = [
        {"id": f"dev{index:02}", "label": f"dev {index:02}"} for index in range(1, 11)
    ]
    report["repositories"] = [{"path": "api", "status": "completed", "commits": 55}]
    report["repository_developers"] = [
        {"repository": "api", "developer_id": developer["id"], "commits": index}
        for index, developer in enumerate(report["developers"], 1)
    ]
    report["timeline"] = [
        dict(record, month="2024-01") for record in report["repository_developers"]
    ]
    report["areas"] = []
    result = view(report, mode="developer")
    assert result["topContributors"] == 8 and result["otherContributors"] == 2
    assert len(result["series"]) == 9
    other = next(
        segment for segment in result["monthly"][0]["segments"] if segment["id"] == "activity-other"
    )
    assert other["commits"] == 3
    assert sum(segment["commits"] for segment in result["monthly"][0]["segments"]) == 55
    assert sum(segment["commits"] for segment in result["repositoryBars"][0]["segments"]) == 55


def test_repository_chart_other_retains_full_repository_totals_and_records():
    report = sample()
    report["repositories"] = [
        {"path": f"repo-{index:02}", "status": "completed", "commits": 1} for index in range(26)
    ]
    report["repository_developers"] = [
        {"repository": repository["path"], "developer_id": "dev01", "commits": 1}
        for repository in report["repositories"]
    ]
    report["timeline"] = []
    report["areas"] = []
    result = view(report, selected=["dev01"], mode="developer")
    assert len(result["repositories"]) == 26
    assert len(result["repositoryBars"]) == 24
    assert sum(item["total"] for item in result["repositoryBars"]) == 26
    assert result["repositoryBars"][-1]["total"] == 3


def test_zero_selection_unavailable_repositories_and_partial_metadata_do_not_invent_activity():
    report = sample()
    report["repositories"].append({"path": "unavailable", "status": "failed", "commits": None})
    empty = view(report, selected=[])
    assert empty["totals"]["commits"] == 0
    assert all(item["total"] == 0 for item in empty["monthly"])
    unavailable = next(
        item for item in empty["repositories"] if item["repository"] == "unavailable"
    )
    assert unavailable["total"] is None
    report["totals"]["commits"] = None
    assert view(report)["totals"]["commits"] is None


def test_areas_rank_file_touches_and_preserve_original_labels_without_expertise_claims():
    report = sample()
    report["areas"] = [
        {
            "repository": "api",
            "developer_id": "dev01",
            "area": f"area-{index}",
            "commits": 1,
            "file_change_entries": index,
            "additions": 100 - index,
            "deletions": 0,
        }
        for index in range(8)
    ]
    result = view(report, product="api", selected=["dev01"])
    assert [row["area"] for row in result["areas"]] == [
        "area-7",
        "area-6",
        "area-5",
        "area-4",
        "area-3",
    ]
    assert all(row["developer_id"] == "dev01" for row in result["areas"])


def test_extreme_month_ranges_are_bounded_without_changing_saved_evidence():
    report = sample()
    report["since"] = "0001-01-01"
    report["until"] = "9999-12-31"
    before = json.dumps(report, sort_keys=True)
    result = view(report)
    assert len(result["monthly"]) == 1200
    assert result["range"]["limited"]
    assert result["monthly"][0]["month"] == "Earlier"
    assert sum(month["total"] for month in result["monthly"]) == 10
    assert (
        sum(segment["commits"] for month in result["monthly"] for segment in month["segments"])
        == 10
    )
    assert json.dumps(report, sort_keys=True) == before
    assert "[hidden]{display:none!important}" in DEVELOPER_STYLE


@pytest.mark.parametrize("totals", [None, {}, {"commits": None}])
def test_missing_or_null_collection_totals_stay_unknown(totals):
    report = sample()
    if totals is None:
        report.pop("totals")
    else:
        report["totals"] = totals
    report["status"] = "failed"
    result = view(report)
    assert result["totals"]["commits"] is None
    assert result["totals"]["file_change_entries"] is None
    assert not result["measurementAvailable"]
    assert all(month["total"] is None for month in result["monthly"])


def test_selecting_unavailable_repository_does_not_turn_missing_history_into_zero():
    report = sample()
    report["repositories"].append(
        {
            "path": "private",
            "status": "failed",
            "commits": None,
            "reason": "History was inaccessible.",
        }
    )
    overall = view(report)
    assert overall["totals"]["commits"] == 10
    assert overall["measuredRepositories"] == 2
    assert overall["repositoriesTotal"] == 3
    unavailable = view(report, product="private")
    assert unavailable["totals"]["commits"] is None
    assert unavailable["totals"]["file_change_entries"] is None
    assert not unavailable["measurementAvailable"]
    assert unavailable["unavailableRepositories"][0]["reason"] == "History was inaccessible."
    assert unavailable["repositories"][0]["total"] is None


def test_optional_collection_time_and_cross_report_alias_scope_are_explicit():
    report = sample()
    report["collected_at"] = "2026-12-01T09:10:11Z"
    output = render(report)
    assert "Contributor history collected: 2026-12-01T09:10:11Z" in output
    assert "Do not match dev numbers across separate child or overall reports" in output
