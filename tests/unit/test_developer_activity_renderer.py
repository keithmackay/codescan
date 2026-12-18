"""Public contributor evidence, exact filtered counts and standalone rendering."""

import json
import re
import shutil
import subprocess
from html import escape
from html.parser import HTMLParser

import pytest

from codespyglass.renderers.developer_activity import (
    _AGGREGATION,
    _CONTROLLER,
    _LANGUAGE_AGGREGATION,
    DEVELOPER_STYLE,
    render_developer_activity,
)
from codespyglass.renderers.line_units import KLOC_JS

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
        "language_activity": [
            {
                "repository": "api",
                "developer_id": "dev01",
                "language": "Python",
                "year": 2024,
                "additions": 30,
                "deletions": 5,
                "file_change_entries": 5,
                "binary_file_entries": 0,
            },
            {
                "repository": "web",
                "developer_id": "dev01",
                "language": "TypeScript",
                "year": 2024,
                "additions": 30,
                "deletions": 5,
                "file_change_entries": 7,
                "binary_file_entries": 0,
            },
            {
                "repository": "api",
                "developer_id": "dev02",
                "language": "Python",
                "year": 2024,
                "additions": 10,
                "deletions": 5,
                "file_change_entries": 3,
                "binary_file_entries": 0,
            },
            {
                "repository": "web",
                "developer_id": "dev02",
                "language": "TypeScript",
                "year": 2024,
                "additions": 20,
                "deletions": 5,
                "file_change_entries": 3,
                "binary_file_entries": 0,
            },
        ],
        "language_activity_coverage": {
            "status": "completed",
            "file_change_entries": 18,
            "reported_file_change_entries": 18,
            "unclassified_file_change_entries": 0,
            "limitations": [],
        },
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
        self.language_headers = []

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
        if tag == "th" and "data-language-sort" in attrs:
            self.language_headers.append(attrs)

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


def language_view(report, product="", selected=None, language=""):
    return _language_operation(
        {"report": report, "product": product, "selected": selected, "language": language}
    )


def contribution_view(report, product="", selected=None, **options):
    return _language_operation(
        {
            "summary": True,
            "report": report,
            "product": product,
            "selected": selected,
            "options": options,
        }
    )


def contribution_sample():
    report = sample()
    report["developers"][0].update(
        first_commit_at="2023-12-01T12:00:00Z", last_commit_at="2024-01-31T12:00:00Z"
    )
    report["repository_developers"][0].update(
        first_commit_at="2023-12-01T12:00:00Z", last_commit_at="2024-01-31T12:00:00Z"
    )
    report["repository_developers"][2].update(
        first_commit_at="2024-01-05T12:00:00Z", last_commit_at="2024-01-06T12:00:00Z"
    )

    def row(repository, language, year, kind, added, removed, month, first, last):
        return {
            "repository": repository,
            "developer_id": "dev01",
            "language": language,
            "year": year,
            "contribution_kind": kind,
            "additions": added,
            "deletions": removed,
            "file_change_entries": 1,
            "binary_file_entries": 0,
            "first_commit_at": first,
            "last_commit_at": last,
            "monthly_changes": [
                {
                    "month": month,
                    "additions": added,
                    "deletions": removed,
                    "file_change_entries": 1,
                    "binary_file_entries": 0,
                }
            ],
        }

    report["language_activity"] = [
        row(
            "api",
            "Python",
            2023,
            "no_ai_coauthor_recorded",
            1200,
            300,
            "2023-12",
            "2023-12-10T00:00:00Z",
            "2023-12-15T00:00:00Z",
        ),
        row(
            "api",
            "Python",
            2024,
            "ai_coauthored",
            600,
            150,
            "2024-01",
            "2024-01-10T00:00:00Z",
            "2024-01-10T00:00:00Z",
        ),
        row(
            "web",
            "JavaScript",
            2024,
            "no_ai_coauthor_recorded",
            200,
            50,
            "2024-01",
            "2024-01-05T00:00:00Z",
            "2024-01-06T00:00:00Z",
        ),
    ]
    return report


def _language_operation(payload):
    if not NODE:
        pytest.skip("Node.js unavailable")
    code = (
        _LANGUAGE_AGGREGATION
        + """
const input=JSON.parse(require('fs').readFileSync(0,'utf8')), before=JSON.stringify(input);
let result;
if(input.operation==='sparkline') result=buildDeveloperSparkline(input.record,input.report);
else if(input.operation==='window') result=developerSparklineWindow(input.report);
else if(input.operation==='scale') result=developerSparklineScale(input.rows,input.report);
else if(input.operation==='path') result=developerSparklinePath(input.months,input.field,input.maximum);
else if(input.operation==='page') result=developerPageState(input.total,input.page);
else if(input.operation==='preview') result=developerContributorRows(input.sort ? sortDeveloperLanguageRows(input.rows,input.field,input.direction) : input.rows,input.expanded);
else result=input.rows ? sortDeveloperLanguageRows(input.rows,input.field,input.direction) : input.summary ? buildDeveloperContributionView(input.report,input.product,input.selected,input.options) : buildDeveloperLanguageActivity(input.report,input.product,input.selected,input.language);
process.stdout.write(JSON.stringify({result,unchanged:before===JSON.stringify(input)}));
"""
    )
    completed = subprocess.run(
        [NODE, "-e", code],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    result = json.loads(completed.stdout)
    assert result["unchanged"]
    return result["result"]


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
        item["text"] for item in audit.scripts if item["id"] == "codespyglass-developer-data"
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
    assert [series["id"] for series in result["series"]] == [
        *(f"dev{index:02}" for index in range(10, 2, -1)),
        "activity-other",
    ]
    assert [segment["id"] for segment in result["monthly"][0]["segments"]] == [
        series["id"] for series in result["series"]
    ]
    other = next(
        segment for segment in result["monthly"][0]["segments"] if segment["id"] == "activity-other"
    )
    assert other["commits"] == 3
    assert sum(segment["commits"] for segment in result["monthly"][0]["segments"]) == 55
    assert sum(segment["commits"] for segment in result["repositoryBars"][0]["segments"]) == 55


def test_contributor_commit_order_updates_with_scope_and_keeps_ties_aliases_and_counts():
    report = sample()
    report["developers"].append({"id": "dev03", "label": "dev 03", "commits": 9})
    commits = {
        "api": {"dev01": 1, "dev02": 8, "dev03": 8},
        "web": {"dev01": 20, "dev02": 1, "dev03": 1},
    }
    report["repository_developers"] = [
        {"repository": repository, "developer_id": developer, "commits": total}
        for repository, contributors in commits.items()
        for developer, total in contributors.items()
    ]
    report["timeline"] = [dict(row, month="2024-01") for row in report["repository_developers"]]
    report["areas"] = [
        {
            "repository": "api",
            "developer_id": developer,
            "area": developer,
            "file_change_entries": 1,
        }
        for developer in ("dev01", "dev02", "dev03")
    ]
    before = json.dumps(report, sort_keys=True)
    overall = view(report, mode="developer")
    scoped = view(report, product="api", selected=["dev03", "dev01", "dev02"], mode="developer")
    assert overall["contributorOrder"] == ["dev01", "dev02", "dev03"]
    assert scoped["contributorOrder"] == scoped["selected"] == ["dev02", "dev03", "dev01"]
    assert [series["id"] for series in scoped["series"]] == ["dev02", "dev03", "dev01"]
    assert [row["developer_id"] for row in scoped["areas"]] == ["dev02", "dev03", "dev01"]
    assert scoped["totals"]["commits"] == sum(commits["api"].values()) == 17
    assert sum(segment["commits"] for segment in scoped["monthly"][0]["segments"]) == 17
    selected = view(report, product="api", selected=["dev01", "dev03"], mode="developer")
    assert selected["selected"] == ["dev03", "dev01"]
    assert selected["totals"]["commits"] == 9
    for series in selected["series"]:
        assert series == next(row for row in overall["series"] if row["id"] == series["id"])
    assert json.dumps(report, sort_keys=True) == before


def test_static_contributor_selector_and_roster_rank_commit_totals_without_relabeling():
    report = sample()
    report["developers"].extend(
        [
            {"id": "dev03", "label": "dev 03", "commits": 20},
            {"id": "dev04", "label": "dev 04", "commits": 20},
        ]
    )
    output = render(report)
    selector = output.split('<select id="dev-contributors"', 1)[1].split("</select>", 1)[0]
    assert re.findall(r'<option value="([^"]+)"', selector) == ["dev03", "dev04", "dev01", "dev02"]
    roster = output.split("<caption>Contributor roster</caption>", 1)[1].split("</table>", 1)[0]
    assert [label for label in re.findall(r"</span> (dev \d+)</td>", roster)] == [
        "dev 03",
        "dev 04",
        "dev 01",
        "dev 02",
    ]
    assert 'style="background:hsl(274, 62%, 36%)"></span> dev 03' in roster
    audit = Audit()
    audit.feed(output)
    assert (
        json.loads(
            next(
                item["text"]
                for item in audit.scripts
                if item["id"] == "codespyglass-developer-data"
            )
        )
        == report
    )


def test_roster_only_counts_order_the_list_without_inventing_scoped_chart_activity():
    report = sample()
    report["developers"][1]["commits"] = 20
    report["repository_developers"] = []
    report["timeline"] = []
    overall = view(report, mode="developer")
    assert overall["contributorOrder"] == ["dev02", "dev01"]
    assert overall["series"] == []
    scoped = view(report, product="api", mode="developer")
    assert scoped["contributorOrder"] == ["dev01", "dev02"]
    assert scoped["series"] == []


def test_scope_ranking_reorders_existing_selector_options_without_changing_selection():
    if not NODE:
        pytest.skip("Node.js unavailable")
    fragment = next(
        line for line in _CONTROLLER.splitlines() if "view.contributorOrder.some" in line
    )
    script = (
        _AGGREGATION
        + """
const report=JSON.parse(require('fs').readFileSync(0,'utf8'));
const original=[{value:'dev01',selected:true},{value:'dev02',selected:false}];
const selected={options:original.slice(),append(option){this.options.splice(this.options.indexOf(option),1);this.options.push(option);}};
let view=buildDeveloperActivityView(report,'api',['dev01'],'developer');
"""
        + fragment
        + "\nconst api=selected.options.map(option=>({...option}));\n"
        + "view=buildDeveloperActivityView(report,'web',['dev01'],'developer');\n"
        + fragment
        + "\nprocess.stdout.write(JSON.stringify({api,web:selected.options,retained:selected.options.every(option=>original.includes(option))}));"
    )
    report = sample()
    report["repository_developers"][0]["commits"] = 1
    report["repository_developers"][1]["commits"] = 8
    report["timeline"] = [dict(row, month="2024-01") for row in report["repository_developers"]]
    completed = subprocess.run(
        [NODE, "-e", script],
        input=json.dumps(report),
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    result = json.loads(completed.stdout)
    assert result["api"] == [
        {"value": "dev02", "selected": False},
        {"value": "dev01", "selected": True},
    ]
    assert result["web"] == list(reversed(result["api"]))
    assert result["retained"]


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


def test_partial_clone_line_counts_stay_unavailable_in_filtered_totals():
    report = sample()
    for record in report["repository_developers"]:
        if record["repository"] == "web":
            record.update(additions=None, deletions=None, line_unmeasured_file_entries=7)
    overall = view(report)
    assert overall["totals"]["commits"] == 10
    assert overall["totals"]["file_change_entries"] == 18
    assert overall["totals"]["additions"] is None
    assert overall["totals"]["deletions"] is None
    measured = view(report, product="api")
    assert (measured["totals"]["additions"], measured["totals"]["deletions"]) == (40, 10)
    unmeasured = view(report, product="web")
    assert unmeasured["totals"]["file_change_entries"] == 10
    assert unmeasured["totals"]["additions"] is None


def test_optional_collection_time_and_cross_report_alias_scope_are_explicit():
    report = sample()
    report["collected_at"] = "2026-12-01T09:10:11Z"
    output = render(report)
    assert "Contributor history collected: 2026-12-01T09:10:11Z" in output
    assert "Do not match dev numbers across separate child or overall reports" in output


def test_language_year_table_has_labeled_filters_sortable_columns_and_complete_native_evidence():
    output = render(sample())
    audit = Audit()
    audit.feed(output)
    assert "developer-language-activity" in audit.ids
    assert "dev-language" in audit.inputs and "dev-language" in audit.labels
    assert len(audit.language_headers) == 7
    assert {header["data-language-sort"] for header in audit.language_headers} == {
        "developer_label",
        "language",
        "additions",
        "deletions",
        "average_additions",
        "average_deletions",
        "observed_days",
    }
    assert [
        header["data-language-sort"]
        for header in audit.language_headers
        if header["aria-sort"] == "descending"
    ] == ["average_additions"]
    assert "Complete contributor / language / year records" in output
    assert "<td>2024</td>" in output and "<td>2,024</td>" not in output
    assert "binary-only rows show Not measured" in output
    assert "do not measure productivity or current code ownership" in output
    assert "The language selector changes only this table" in output
    assert "Previous 100 rows" in output and "Next 100 rows" in output
    assert "setAttribute('aria-sort'" in _CONTROLLER
    assert "sortDeveloperLanguageRows(view.rows" in _CONTROLLER
    assert "rows.slice(start,start+languagePageSize)" in _CONTROLLER
    assert 'aria-hidden="true">▼' in output


def test_language_rows_aggregate_repositories_and_apply_product_developer_language_filters():
    report = sample()
    report["language_activity"][1]["language"] = "Python"
    rows = language_view(report)["rows"]
    first = next(row for row in rows if row["developer_id"] == "dev01")
    assert first["developer_label"] == "dev 01"
    assert first["additions"] == 60 and first["deletions"] == 10
    assert first["file_change_entries"] == 12
    selected = language_view(report, product="api", selected=["dev02"], language="Python")
    assert selected["available"]
    assert len(selected["rows"]) == 1
    assert selected["rows"][0]["additions"] == 10
    assert selected["rows"][0]["developer_label"] == "dev 02"
    assert language_view(report, selected=[])["rows"] == []
    assert language_view(report, language="Ruby")["rows"] == []


def test_years_and_unknown_formats_remain_separate_without_reclassifying_history():
    report = sample()
    base = report["language_activity"][0]
    report["language_activity"] = [
        base,
        dict(base, year=2025, additions=2),
        dict(base, language="unknown", additions=3),
    ]
    rows = language_view(report)["rows"]
    assert {(row["language"], row["year"], row["additions"]) for row in rows} == {
        ("Python", 2024, 30),
        ("Python", 2025, 2),
        ("unknown", 2024, 3),
    }


def test_binary_only_counts_are_unknown_but_mixed_rows_keep_measured_text_counts():
    report = sample()
    binary = {
        "repository": "api",
        "developer_id": "dev01",
        "language": "PNG image",
        "year": 2024,
        "additions": 0,
        "deletions": 0,
        "file_change_entries": 2,
        "binary_file_entries": 2,
    }
    report["language_activity"] = [binary]
    row = language_view(report)["rows"][0]
    assert row["binary_only"] and row["additions"] is None and row["deletions"] is None
    assert "Not measured (binary only)" in render(report)
    report["language_activity"].append(
        dict(binary, additions=9, deletions=3, file_change_entries=1, binary_file_entries=0)
    )
    row = language_view(report)["rows"][0]
    assert not row["binary_only"]
    assert (row["additions"], row["deletions"], row["binary_file_entries"]) == (9, 3, 2)


@pytest.mark.parametrize(
    "field",
    [
        "developer_label",
        "language",
        "year",
        "additions",
        "deletions",
        "file_change_entries",
        "binary_file_entries",
    ],
)
def test_every_language_table_column_sorts_both_ways_using_raw_values(field):
    rows = [
        {
            "developer_label": "dev 03",
            "language": "TypeScript",
            "year": 2024,
            "additions": 1300,
            "deletions": 9,
            "file_change_entries": 80,
            "binary_file_entries": 9,
        },
        {
            "developer_label": "dev 01",
            "language": "c#",
            "year": 2022,
            "additions": 9,
            "deletions": 80,
            "file_change_entries": 1300,
            "binary_file_entries": 0,
        },
        {
            "developer_label": "dev 02",
            "language": "Python",
            "year": 2023,
            "additions": 80,
            "deletions": 1300,
            "file_change_entries": 9,
            "binary_file_entries": 1,
        },
    ]
    for direction in ["ascending", "descending"]:
        result = _language_operation({"rows": rows, "field": field, "direction": direction})
        key = lambda row: row[field].lower() if isinstance(row[field], str) else row[field]
        assert result == sorted(rows, key=key, reverse=direction == "descending")


def test_language_sort_keeps_missing_values_last_and_equal_values_stable_both_directions():
    rows = [
        {"id": "a", "additions": 80},
        {"id": "missing", "additions": None},
        {"id": "b", "additions": 80},
        {"id": "zero", "additions": 0},
    ]
    ascending = _language_operation({"rows": rows, "field": "additions", "direction": "ascending"})
    descending = _language_operation(
        {"rows": rows, "field": "additions", "direction": "descending"}
    )
    assert [row["id"] for row in ascending] == ["zero", "a", "b", "missing"]
    assert [row["id"] for row in descending] == ["a", "b", "zero", "missing"]


def test_language_coverage_distinguishes_missing_failed_and_measured_empty_data():
    report = sample()
    del report["language_activity"]
    del report["language_activity_coverage"]
    assert not language_view(report)["available"]
    assert "not collected in this saved scan" in render(report)
    report["language_activity"] = []
    report["language_activity_coverage"] = {"status": "completed"}
    report["repositories"].append({"path": "unavailable", "status": "failed", "commits": None})
    assert language_view(report)["available"]
    assert not language_view(report, product="unavailable")["available"]
    report["language_activity_coverage"]["status"] = "failed"
    assert not language_view(report)["available"]


def test_partial_language_coverage_and_hostile_format_names_remain_explicit_and_inert():
    report = sample()
    hostile = '</script><img src=x onerror="alert(1)">&'
    report["language_activity"][0]["language"] = hostile
    report["language_activity_coverage"].update(
        status="partial",
        reported_file_change_entries=10,
        unclassified_file_change_entries=2,
        limitations=["8 file touches were omitted by the row cap.", hostile],
    )
    output = render(report)
    audit = Audit()
    audit.feed(output)
    assert "img" not in audit.tags
    assert "File touches in reported rows: 10 of 18" in output
    assert "Unclassified file touches: 2" in output
    assert "8 file touches were omitted" in output
    assert (
        json.loads(
            next(
                item["text"]
                for item in audit.scripts
                if item["id"] == "codespyglass-developer-data"
            )
        )
        == report
    )


def test_large_language_history_has_bounded_native_dom_and_all_rows_in_text_evidence():
    report = sample()
    base = report["language_activity"][0]
    report["language_activity"] = [
        dict(base, repository=f"repo-{index:04}") for index in range(1002)
    ]
    report["areas"] = []
    audit = Audit()
    output = render(report)
    audit.feed(output)
    assert "Read all 1,002 rows as a compact text table" in output
    assert "repo-1001" in "".join(audit.pre_text)
    assert audit.tbody_rows < 1100


def test_language_aggregation_does_not_show_rounded_overflow_as_an_exact_count():
    report = sample()
    base = report["language_activity"][0]
    report["language_activity"] = [
        dict(base, additions=2**53 - 1),
        dict(base, repository="web", additions=2),
    ]
    row = language_view(report)["rows"][0]
    assert row["additions"] is None
    assert row["deletions"] == 10


def test_average_and_consolidated_are_defaults_with_accessible_multi_language_controls():
    output = render(contribution_sample())
    for fragment in [
        'value="average" selected>Average',
        'value="all" selected>Consolidated',
        'id="dev-language" multiple',
        'id="dev-language-mode"',
        'value="exclude"',
        'id="dev-languages-all"',
        'id="dev-languages-clear"',
    ]:
        assert fragment in output
    assert "Added total" in output
    assert "Green: added (+)" in output
    assert "Red: removed (−)" in output
    assert "Read timeline counts" not in _CONTROLLER
    assert "Included languages / file formats" in _CONTROLLER
    assert "event.key==='Escape'" in _CONTROLLER
    assert "Absence of an AI label does not prove that AI was not used" in output
    assert "Period details" not in _CONTROLLER
    assert "Observed period and rate calculation" in _CONTROLLER
    assert ".dev-language-table{min-width:900px}" in DEVELOPER_STYLE


def test_average_keeps_coauthor_groups_separate_and_uses_one_contributor_span():
    rows = contribution_view(contribution_sample(), selected=["dev01"])["rows"]
    assert len(rows) == 2
    assert {row["contribution_kind"] for row in rows} == {
        "ai_coauthored",
        "no_ai_coauthor_recorded",
    }
    assert {row["observed_days"] for row in rows} == {62}
    assert {row["rate_days"] for row in rows} == {62}
    assert {row["span_start"] for row in rows} == {"2023-12-01"}
    assert {row["span_end"] for row in rows} == {"2024-01-31"}
    assert all(row["language"] == "all" for row in rows)
    assert all(
        row["average_additions"] == pytest.approx(row["additions"] * 365.25 / 62) for row in rows
    )
    assert sum(row["additions"] for row in rows) == 2000
    assert sum(row["deletions"] for row in rows) == 500
    no_ai = next(row for row in rows if row["contribution_kind"] == "no_ai_coauthor_recorded")
    assert no_ai["active_years"] == 2
    assert no_ai["included_languages"] == ["JavaScript", "Python"]


def test_language_include_exclude_and_separate_rows_preserve_totals_and_span():
    report = contribution_sample()
    included = contribution_view(report, selected=["dev01"], languages=["Python"])["rows"]
    excluded = contribution_view(
        report, selected=["dev01"], languages=["JavaScript"], languageMode="exclude"
    )["rows"]
    assert included == excluded
    assert all(row["observed_days"] == 62 for row in included)
    assert all(row["included_languages"] == ["Python"] for row in included)
    assert contribution_view(report, languages=[])["rows"] == []
    assert len(contribution_view(report, languages=[], languageMode="exclude")["rows"]) == 2
    assert (
        contribution_view(report, languages=["Python", "JavaScript"], languageMode="exclude")[
            "rows"
        ]
        == []
    )
    separate = contribution_view(report, languageDisplay="separate")["rows"]
    assert len(separate) == 3 and {row["language"] for row in separate} == {"Python", "JavaScript"}
    assert sum(row["additions"] for row in separate) == 2000


def test_product_specific_rates_use_repository_author_dates_including_empty_commits():
    report = contribution_sample()
    report["developers"][0]["first_commit_at"] = "2010-01-01T00:00:00Z"
    rows = contribution_view(report, product="web", selected=["dev01"])["rows"]
    assert len(rows) == 1
    assert rows[0]["observed_days"] == 2
    assert rows[0]["rate_days"] == 30
    assert rows[0]["span_start"] == "2024-01-05"
    assert rows[0]["average_additions"] == pytest.approx(200 * 365.25 / 30)


def test_detail_preserves_partial_year_totals_and_uses_shared_year_intersections():
    rows = contribution_view(contribution_sample(), selected=["dev01"], view="detail")["rows"]
    assert len(rows) == 3
    assert sum(row["additions"] for row in rows) == 2000
    assert sum(row["deletions"] for row in rows) == 500
    assert {row["observed_days"] for row in rows} == {31}
    assert {row["rate_days"] for row in rows} == {31}
    assert all(
        row["average_additions"] == pytest.approx(row["additions"] * 365.25 / 31) for row in rows
    )


def test_one_day_history_uses_explicit_thirty_day_floor_without_losing_totals():
    report = contribution_sample()
    raw = report["language_activity"][1]
    report["language_activity"] = [raw]
    for record in [report["developers"][0], report["repository_developers"][0]]:
        record.update(first_commit_at="2024-01-10T23:00:00Z", last_commit_at="2024-01-10T23:00:00Z")
    row = contribution_view(report, product="api", selected=["dev01"])["rows"][0]
    assert row["observed_days"] == 1 and row["rate_days"] == 30 and row["short_history"]
    assert row["additions"] == 600 and row["deletions"] == 150
    assert row["average_additions"] == pytest.approx(600 * 365.25 / 30)


def test_legacy_data_uses_unknown_ai_classification_and_explicit_calendar_fallback():
    report = sample()
    for developer in report["developers"]:
        developer.pop("first_commit_at", None)
        developer.pop("last_commit_at", None)
    rows = contribution_view(report)["rows"]
    assert all(row["contribution_kind"] == "unknown" for row in rows)
    assert all(
        row["span_basis"] == "calendar_year_fallback" and row["observed_days"] is None
        for row in rows
    )
    assert all(row["average_additions"] == row["additions"] for row in rows)
    assert all(row["monthly"] == [] for row in rows)


def test_calendar_gaps_are_in_the_rate_denominator_but_not_active_year_count():
    report = contribution_sample()
    raw = report["language_activity"][0]
    report["language_activity"] = [
        dict(
            raw,
            year=2020,
            first_commit_at="2020-01-01T00:00:00Z",
            last_commit_at="2020-01-01T00:00:00Z",
        ),
        dict(
            raw,
            year=2024,
            first_commit_at="2024-12-31T00:00:00Z",
            last_commit_at="2024-12-31T00:00:00Z",
        ),
    ]
    report["developers"][0].update(
        first_commit_at="2020-01-01T00:00:00Z", last_commit_at="2024-12-31T00:00:00Z"
    )
    row = contribution_view(report, selected=["dev01"])["rows"][0]
    assert row["active_years"] == 2 and row["span_years"] == 5
    assert row["observed_days"] == 1827
    assert row["average_additions"] == pytest.approx(2400 * 365.25 / 1827)


def test_monthly_changes_reconcile_and_inconsistent_legacy_months_fall_back_to_annual():
    report = contribution_sample()
    rows = contribution_view(report)["rows"]
    assert all(
        sum(month["additions"] for month in row["monthly"]) == row["additions"] for row in rows
    )
    report["language_activity"][0]["monthly_changes"][0]["additions"] += 1
    no_ai = next(
        row
        for row in contribution_view(report)["rows"]
        if row["contribution_kind"] == "no_ai_coauthor_recorded"
    )
    assert no_ai["monthly"] == []
    assert sum(year["additions"] for year in no_ai["annual"]) == no_ai["additions"]


def test_binary_only_average_rates_and_totals_remain_unknown():
    report = contribution_sample()
    raw = report["language_activity"][0]
    report["language_activity"] = [
        dict(
            raw,
            language="PNG image",
            additions=0,
            deletions=0,
            binary_file_entries=1,
            monthly_changes=[
                {
                    "month": "2023-12",
                    "additions": 0,
                    "deletions": 0,
                    "file_change_entries": 1,
                    "binary_file_entries": 1,
                }
            ],
        )
    ]
    row = contribution_view(report)["rows"][0]
    assert row["binary_only"]
    assert row["additions"] is None and row["deletions"] is None
    assert row["average_additions"] is None and row["average_deletions"] is None
    assert row["monthly"][0]["additions"] is None


@pytest.mark.parametrize(
    "field", ["average_additions", "average_deletions", "observed_days", "total_changes"]
)
def test_new_average_columns_sort_numeric_rates_and_spans_both_ways(field):
    rows = [
        {"id": "large", field: 1300.1},
        {"id": "small", field: 9.9},
        {"id": "medium", field: 80.2},
        {"id": "missing", field: None},
    ]
    for direction, expected in [
        ("ascending", ["small", "medium", "large", "missing"]),
        ("descending", ["large", "medium", "small", "missing"]),
    ]:
        result = _language_operation({"rows": rows, "field": field, "direction": direction})
        assert [row["id"] for row in result] == expected


@pytest.mark.parametrize("missing_dates", [True, False])
def test_hybrid_row_dates_cannot_invent_a_short_exact_span_or_reversed_year(missing_dates):
    report = contribution_sample()
    for record in report["repository_developers"]:
        record.pop("first_commit_at", None)
        record.pop("last_commit_at", None)
    early = report["language_activity"][0]
    if missing_dates:
        early.pop("first_commit_at")
        early.pop("last_commit_at")
    else:
        early.update(first_commit_at="2024-01-10T00:00:00Z", last_commit_at="2024-01-10T00:00:00Z")
    average = contribution_view(report, product="api", selected=["dev01"])["rows"]
    assert all(row["span_basis"] == "calendar_year_fallback" for row in average)
    assert all(row["observed_days"] is None and row["rate_days"] is None for row in average)
    assert all(row["average_additions"] == row["additions"] / 2 for row in average)
    detail = contribution_view(report, product="api", selected=["dev01"], view="detail")["rows"]
    assert {(row["year"], row["span_start"], row["span_end"]) for row in detail} == {
        (2023, "2023-01-01", "2023-12-31"),
        (2024, "2024-01-01", "2024-12-31"),
    }
    assert all(row["average_additions"] == row["additions"] for row in detail)


def test_complete_authoritative_repository_bounds_support_undated_legacy_rows():
    report = contribution_sample()
    report["language_activity"][0].pop("first_commit_at")
    report["language_activity"][0].pop("last_commit_at")
    rows = contribution_view(report, product="api", selected=["dev01"])["rows"]
    assert all(row["span_basis"] == "observed_commit_days" for row in rows)
    assert all(row["observed_days"] == row["rate_days"] == 62 for row in rows)


def test_complete_language_row_bounds_remain_usable_without_authoritative_dates():
    report = contribution_sample()
    for record in report["repository_developers"]:
        record.pop("first_commit_at", None)
        record.pop("last_commit_at", None)
    rows = contribution_view(report, product="api", selected=["dev01"])["rows"]
    assert all(row["span_basis"] == "observed_commit_days" for row in rows)
    assert all(row["observed_days"] == row["rate_days"] == 32 for row in rows)


def test_authoritative_dates_that_exclude_retained_years_are_not_repaired_by_partial_rows():
    report = contribution_sample()
    for record in [report["developers"][0], *report["repository_developers"]]:
        record.update(first_commit_at="2024-01-10T00:00:00Z", last_commit_at="2024-01-10T00:00:00Z")
    report["language_activity"][0].pop("first_commit_at")
    report["language_activity"][0].pop("last_commit_at")
    rows = contribution_view(report, selected=["dev01"])["rows"]
    assert all(row["span_basis"] == "calendar_year_fallback" for row in rows)
    assert all(
        row["span_start"] == "2023-01-01" and row["span_end"] == "2024-12-31" for row in rows
    )


def test_matching_month_totals_do_not_allow_months_from_another_annual_year():
    report = contribution_sample()
    report["language_activity"][0]["monthly_changes"][0]["month"] = "2024-12"
    rows = contribution_view(report, selected=["dev01"])["rows"]
    no_ai = next(row for row in rows if row["contribution_kind"] == "no_ai_coauthor_recorded")
    ai = next(row for row in rows if row["contribution_kind"] == "ai_coauthored")
    assert no_ai["monthly"] == []
    assert sum(period["additions"] for period in no_ai["annual"]) == no_ai["additions"] == 1400
    assert ai["monthly"][0]["month"] == "2024-01"


def spark_record(start, end, entries):
    return {
        "span_basis": "observed_commit_days",
        "span_start": start,
        "span_end": end,
        "monthly_available": True,
        "binary_only": False,
        "monthly": [
            {
                "month": month,
                "additions": added,
                "deletions": removed,
                "file_change_entries": 1,
                "binary_file_entries": 0,
            }
            for month, added, removed in entries
        ],
    }


def test_fixed_sparkline_axis_preserves_blank_right_for_old_author_and_blank_left_for_joiner():
    report = {"collected_at": "2026-12-04T12:00:00Z", "until": None}
    old = spark_record("2024-06-01", "2025-03-31", [("2025-02", 10000, 1000)])
    recent = spark_record(
        "2026-11-12", "2026-12-02", [("2026-11", 1000, 100), ("2026-12", 2000, 200)]
    )
    before = _language_operation({"operation": "sparkline", "record": old, "report": report})
    after = _language_operation({"operation": "sparkline", "record": recent, "report": report})
    assert before["start"] == after["start"] == "2025-01"
    assert before["end"] == after["end"] == "2026-12"
    assert len(before["months"]) == len(after["months"]) == 24
    assert [point["month"] for point in before["months"]] == [
        point["month"] for point in after["months"]
    ]
    assert all(point["additions"] is None for point in before["months"][3:])
    assert all(point["additions"] is None for point in after["months"][:22])
    assert [point["additions"] for point in after["months"][-2:]] == [1000, 2000]


def test_sparkline_window_uses_utc_report_month_and_historical_until_not_last_author_commit():
    report = {"collected_at": "2026-12-01T00:00:00+02:00"}
    assert _language_operation({"operation": "window", "report": report})["end"] == "2026-11"
    report["until"] = "2024-06-30"
    window = _language_operation({"operation": "window", "report": report})
    assert (window["start"], window["end"]) == ("2022-07", "2024-06")
    report["until"] = "2027-12-31"
    assert _language_operation({"operation": "window", "report": report})["end"] == "2026-11"
    assert _language_operation({"operation": "window", "report": {}}) is None


def test_only_gaps_inside_observed_month_span_become_measured_zero():
    record = spark_record(
        "2026-01-10", "2026-03-02", [("2026-01", 1000, 100), ("2026-03", 2000, 200)]
    )
    result = _language_operation(
        {
            "operation": "sparkline",
            "record": record,
            "report": {"collected_at": "2026-12-04T00:00:00Z"},
        }
    )
    assert result["months"][13] == {
        "month": "2026-02",
        "additions": 0,
        "deletions": 0,
        "observed": True,
    }
    assert result["months"][11]["additions"] is None and not result["months"][11]["observed"]
    assert result["months"][15]["additions"] is None and not result["months"][15]["observed"]
    assert (result["additions"], result["deletions"]) == (3000, 300)


def test_legacy_annual_data_is_not_distributed_into_invented_monthly_activity():
    record = spark_record("2025-01-01", "2026-12-31", [])
    record.update(
        monthly_available=False, annual=[{"year": 2026, "additions": 12000, "deletions": 1000}]
    )
    result = _language_operation(
        {
            "operation": "sparkline",
            "record": record,
            "report": {"collected_at": "2026-12-04T00:00:00Z", "status": "completed"},
        }
    )
    assert result["status"] == "not_measured"
    assert len(result["months"]) == 24
    assert all(
        point["additions"] is None and point["deletions"] is None for point in result["months"]
    )
    assert result["additions"] is None and result["deletions"] is None


def test_common_sparkline_scale_and_broken_line_paths_do_not_compare_different_axes():
    report = {"collected_at": "2026-12-04T00:00:00Z"}
    large = spark_record(
        "2026-11-01", "2026-12-31", [("2026-11", 10000, 5000), ("2026-12", 10000, 5000)]
    )
    small = spark_record(
        "2026-11-01", "2026-12-31", [("2026-11", 1000, 100), ("2026-12", 2000, 200)]
    )
    maximum = _language_operation({"operation": "scale", "rows": [large, small], "report": report})
    assert maximum == 10000
    history = _language_operation({"operation": "sparkline", "record": small, "report": report})
    path = _language_operation(
        {"operation": "path", "months": history["months"], "field": "additions", "maximum": maximum}
    )
    assert path.startswith("M149.39,16.60") and path.endswith("L156.00,15.20")
    points = [{"additions": None} for _ in range(24)]
    points[0]["additions"] = 1
    points[2]["additions"] = 2
    path = _language_operation(
        {"operation": "path", "months": points, "field": "additions", "maximum": 2}
    )
    assert path.count("M") == 2 and "L" not in path


def test_window_totals_do_not_replace_full_selected_period_counts():
    record = spark_record(
        "2024-12-01",
        "2026-12-31",
        [("2024-12", 8000, 500), ("2025-01", 1000, 100), ("2026-12", 2000, 200)],
    )
    record.update(additions=11000, deletions=800)
    result = _language_operation(
        {
            "operation": "sparkline",
            "record": record,
            "report": {"collected_at": "2026-12-04T00:00:00Z"},
        }
    )
    assert (result["additions"], result["deletions"]) == (3000, 300)
    assert (record["additions"], record["deletions"]) == (11000, 800)


def test_unknown_monthly_binary_counts_stay_gaps_and_never_become_zero_totals():
    record = spark_record(
        "2026-01-01", "2026-02-28", [("2026-01", None, None), ("2026-02", 200, 20)]
    )
    result = _language_operation(
        {
            "operation": "sparkline",
            "record": record,
            "report": {"collected_at": "2026-12-04T00:00:00Z"},
        }
    )
    assert result["status"] == "partial"
    assert result["months"][12]["observed"] and result["months"][12]["additions"] is None
    assert result["additions"] is None and result["deletions"] is None


@pytest.mark.parametrize(
    "total,page,hidden,previous_disabled,next_disabled,current",
    [
        (0, 0, True, True, True, 0),
        (100, 0, True, True, True, 0),
        (101, 0, False, True, False, 0),
        (101, 1, False, False, True, 1),
        (201, 1, False, False, False, 1),
        (201, 2, False, False, True, 2),
        (201, 99, False, False, True, 2),
    ],
)
def test_contributor_pagination_hides_single_page_and_disables_real_boundaries(
    total, page, hidden, previous_disabled, next_disabled, current
):
    result = _language_operation({"operation": "page", "total": total, "page": page})
    assert result["hidden"] is hidden
    assert result["previousDisabled"] is previous_disabled
    assert result["nextDisabled"] is next_disabled
    assert result["page"] == current


def test_compact_contributor_rows_keep_ai_positive_unknown_and_exact_raw_json():
    report = contribution_sample()
    report["developers"][0]["additions"] = 666651
    output = render(report)
    static = re.sub(r"<script\b[^>]*>.*?</script>", "", output, flags=re.DOTALL | re.IGNORECASE)
    assert "667k" in static and "666,651" not in static
    assert "No AI coauthor recorded" not in output
    assert "AI coauthor recorded" in output and "AI coauthorship not assessed" in output
    assert "Read timeline counts" not in output
    assert "Total changes / trend" not in output
    assert "formatKloc" in _CONTROLLER and "/*LINE_UNITS*/" not in _CONTROLLER
    assert "get('dev-language-pagination').hidden=pagination.hidden" in _CONTROLLER
    assert "totals.setAttribute('role','group')" in _CONTROLLER
    assert DEVELOPER_STYLE.count(".dev-language-table{min-width:") == 1
    assert "min-width:850px" not in DEVELOPER_STYLE and "min-width:1100px" not in DEVELOPER_STYLE
    spark = _CONTROLLER.split("const sparkline=", 1)[1].split("const renderLanguageTable", 1)[0]
    assert "svgElement('path'" in spark and "svgElement('rect'" not in spark
    audit = Audit()
    audit.feed(output)
    assert (
        json.loads(
            next(
                item["text"]
                for item in audit.scripts
                if item["id"] == "codespyglass-developer-data"
            )
        )
        == report
    )


@pytest.mark.parametrize(
    "coverage",
    [
        {"row_limit_reached": True},
        {"omitted_file_change_entries": 1},
        {"omitted_additions": 2500},
        {"omitted_binary_file_entries": 1},
        {"reported_file_change_entries": 1, "file_change_entries": 2},
    ],
)
def test_language_row_omissions_never_become_quiet_zero_months(coverage):
    record = spark_record("2025-01-01", "2026-12-31", [("2025-02", 1000, 100)])
    report = {
        "collected_at": "2026-12-04T00:00:00Z",
        "status": "completed",
        "language_activity_coverage": coverage,
    }
    result = _language_operation({"operation": "sparkline", "record": record, "report": report})
    assert result["status"] == "incomplete_source"
    assert result["additions"] is None and result["deletions"] is None
    assert all(
        point["additions"] is None and point["deletions"] is None and not point["observed"]
        for point in result["months"]
    )


def test_global_language_cap_suppresses_all_product_scopes_without_erasing_retained_counts():
    report = contribution_sample()
    report.update(collected_at="2024-02-01T00:00:00Z", until=None)
    report["language_activity_coverage"].update(
        row_limit_reached=True, omitted_file_change_entries=1
    )
    for product in ["api", "web"]:
        rows = contribution_view(report, product=product, selected=["dev01"])["rows"]
        assert rows and sum(row["additions"] for row in rows) > 0
        for row in rows:
            result = _language_operation(
                {"operation": "sparkline", "record": row, "report": report}
            )
            assert result["status"] == "incomplete_source" and result["additions"] is None
    assert "source rows were capped or omitted" in render(report)
    assert "table totals describe retained observations only" in render(report)


def test_partial_git_history_or_unclassified_formats_do_not_imply_independent_row_omission():
    record = spark_record("2025-01-01", "2026-12-31", [("2025-02", 1000, 100)])
    report = {
        "collected_at": "2026-12-04T00:00:00Z",
        "status": "partial",
        "language_activity_coverage": {
            "status": "partial",
            "row_limit_reached": False,
            "omitted_file_change_entries": 0,
            "file_change_entries": 1,
            "reported_file_change_entries": 1,
            "unclassified_file_change_entries": 1,
        },
    }
    result = _language_operation({"operation": "sparkline", "record": record, "report": report})
    assert result["status"] == "measured" and result["additions"] == 1000
    assert any(point["additions"] == 0 and point["observed"] for point in result["months"])


@pytest.mark.parametrize(
    "start,end,month",
    [
        ("2023-01-01", "2024-12-31", "2024-12"),
        ("2027-01-01", "2027-02-01", "2027-01"),
    ],
)
def test_complete_history_outside_the_chart_window_has_recorded_zero_totals_but_blank_paths(
    start, end, month
):
    record = spark_record(start, end, [(month, 1000, 100)])
    report = {"collected_at": "2026-12-04T00:00:00Z", "status": "completed"}
    result = _language_operation({"operation": "sparkline", "record": record, "report": report})
    assert result["recorded_zero"]
    assert result["additions"] == result["deletions"] == 0
    assert all(
        point["additions"] is None and point["deletions"] is None and not point["observed"]
        for point in result["months"]
    )
    assert (
        _language_operation(
            {"operation": "path", "months": result["months"], "field": "additions", "maximum": 1}
        )
        == ""
    )


def test_recorded_zero_is_allowed_only_for_complete_selected_repository_history():
    report = contribution_sample()
    report.update(collected_at="2026-12-04T00:00:00Z", until=None, status="partial")
    report["repositories"][1].update(status="failed", commits=None)
    complete = contribution_view(report, product="api", selected=["dev01"])["rows"]
    incomplete = contribution_view(report, selected=["dev01"])["rows"]
    assert complete and incomplete
    for row in complete:
        result = _language_operation({"operation": "sparkline", "record": row, "report": report})
        assert row["scope_history_complete"] and result["recorded_zero"]
        assert result["additions"] == result["deletions"] == 0
    for row in incomplete:
        result = _language_operation({"operation": "sparkline", "record": row, "report": report})
        assert not row["scope_history_complete"] and not result["recorded_zero"]
        assert result["additions"] is None and result["deletions"] is None


def test_explicit_unavailable_repository_prevents_zero_despite_inconsistent_global_status():
    report = {
        "collected_at": "2026-12-04T00:00:00Z",
        "status": "completed",
        "repositories": [{"path": "missing", "status": "failed", "commits": None}],
    }
    record = spark_record("2023-01-01", "2024-12-31", [("2024-12", 1000, 100)])
    result = _language_operation({"operation": "sparkline", "record": record, "report": report})
    assert not result["recorded_zero"]
    assert result["additions"] is None and result["deletions"] is None


def test_compact_table_follows_charts_with_accessible_expand_control_and_complete_evidence():
    report = contribution_sample()
    output = render(report)
    assert output.index('id="dev-charts"') < output.index('id="developer-language-activity"')
    assert (
        'id="dev-language-expand" aria-controls="dev-language-rows" aria-expanded="false" hidden'
        in output
    )
    assert "Show all contributors" in output
    assert "Complete contributor / language / year records" in output
    assert "observed span for period details" in output
    assert "ⓘ" not in _CONTROLLER and "dev-period-details" not in _CONTROLLER
    assert (
        "line.append(document.createTextNode(record.developer_label),document.createTextNode(' · '),history.totals)"
        in _CONTROLLER
    )
    assert "cell.append(line);if(kindLabel" in _CONTROLLER
    assert "if(history.chart)cell.append(history.chart)" in _CONTROLLER
    assert "developerContributorRows(rows,languageExpanded)" in _CONTROLLER
    assert "developerPageState(contributorRows.rows.length" in _CONTROLLER
    assert "developerSparklineScale(rows,report" in _CONTROLLER
    audit = Audit()
    audit.feed(output)
    assert len(audit.ids) == len(set(audit.ids))
    assert (
        json.loads(
            next(
                item["text"]
                for item in audit.scripts
                if item["id"] == "codespyglass-developer-data"
            )
        )
        == report
    )


def test_preview_selects_distinct_contributors_and_keeps_all_their_ai_language_year_rows():
    rows = [
        {"developer_id": "dev01", "contribution_kind": "no_ai_coauthor_recorded", "year": 2025},
        {"developer_id": "dev01", "contribution_kind": "ai_coauthored", "year": 2026},
        {"developer_id": "dev02", "language": "Python"},
        {"developer_id": "dev03", "language": "Java"},
        {"developer_id": "dev04", "language": "TypeScript"},
        {"developer_id": "dev01", "language": "Rust", "year": 2023},
        {"developer_id": "dev03", "contribution_kind": "unknown"},
    ]
    preview = _language_operation({"operation": "preview", "rows": rows})
    assert preview["contributorCount"] == 4
    assert preview["shownContributorCount"] == 3
    assert preview["collapsible"] and not preview["expanded"]
    assert preview["rows"] == [row for row in rows if row["developer_id"] != "dev04"]
    complete = _language_operation({"operation": "preview", "rows": rows, "expanded": True})
    assert complete["rows"] == rows
    assert complete["shownContributorCount"] == 4 and complete["expanded"]
    assert _language_operation({"operation": "preview", "rows": complete["rows"]}) == preview


def test_preview_recomputes_after_sorting_and_filtering_the_full_matching_set():
    rows = [
        {"developer_id": f"dev{index:02}", "average_additions": index * 1000}
        for index in range(1, 7)
    ]
    high = _language_operation(
        {
            "operation": "preview",
            "rows": rows,
            "sort": True,
            "field": "average_additions",
            "direction": "descending",
        }
    )
    low = _language_operation(
        {
            "operation": "preview",
            "rows": rows,
            "sort": True,
            "field": "average_additions",
            "direction": "ascending",
        }
    )
    assert [row["developer_id"] for row in high["rows"]] == ["dev06", "dev05", "dev04"]
    assert [row["developer_id"] for row in low["rows"]] == ["dev01", "dev02", "dev03"]
    filtered = _language_operation({"operation": "preview", "rows": rows[-2:]})
    assert filtered["rows"] == rows[-2:]
    assert filtered["shownContributorCount"] == 2 and not filtered["collapsible"]
    empty = _language_operation({"operation": "preview", "rows": []})
    assert empty["rows"] == [] and not empty["collapsible"]


def test_three_contributor_preview_preserves_real_row_pagination_boundaries():
    rows = [{"developer_id": "dev01", "language": f"format{index}"} for index in range(105)]
    rows.extend({"developer_id": f"dev{index:02}"} for index in range(2, 6))
    preview = _language_operation({"operation": "preview", "rows": rows})
    assert len(preview["rows"]) == 107
    assert {row["developer_id"] for row in preview["rows"]} == {"dev01", "dev02", "dev03"}
    pagination = _language_operation(
        {"operation": "page", "total": len(preview["rows"]), "page": 0}
    )
    assert (
        not pagination["hidden"]
        and pagination["previousDisabled"]
        and not pagination["nextDisabled"]
    )
    pagination = _language_operation(
        {"operation": "page", "total": len(preview["rows"]), "page": 1}
    )
    assert (
        not pagination["hidden"]
        and not pagination["previousDisabled"]
        and pagination["nextDisabled"]
    )


def _dom_fragment(fragment, expression, payload=None):
    """Exercise the shipped controller fragments with a small event-capable DOM."""
    if not NODE:
        pytest.skip("Node.js unavailable")
    dom = r"""
const input=JSON.parse(require('fs').readFileSync(0,'utf8')),report=input.report || {};
class Element {
  constructor(tag,value=''){this.tagName=tag;this.children=[];this.attributes={};this.style={};this.events={};this.hidden=false;this.scrollTop=0;this.value=value;this.classList={add:name=>this.className=name};}
  set textContent(value){this.value=String(value);this.children=[];}
  get textContent(){return this.value+this.children.map(child=>child.textContent).join('');}
  setAttribute(key,value){this.attributes[key]=String(value);}
  getAttribute(key){return this.attributes[key] ?? null;}
  removeAttribute(key){delete this.attributes[key];}
  append(...children){children.forEach(child=>child.parentElement=this);this.children.push(...children);}
  replaceChildren(...children){this.value='';this.children=[];this.append(...children);}
  contains(target){return this===target || this.children.some(child=>child.contains(target));}
  addEventListener(type,handler){(this.events[type] ||= []).push(handler);}
  dispatch(type,extra={}){const event={target:this,preventDefault(){this.prevented=true;},stopPropagation(){this.stopped=true;},...extra};for(const handler of this.events[type] || [])handler(event);return event;}
  click(){this.dispatch('click');}
  focus(){document.activeElement=this;this.dispatch('focus');document.dispatch('focusin',{target:this});}
  getBoundingClientRect(){return this.id==='dev-row-tooltip'?{width:220,height:Math.min(240,parseFloat(this.style.maxHeight) || 240)}:{left:360,bottom:820};}
}
const document=new Element('document');document.body=new Element('body');
const host=new Element('section');host.id='developer-activity';document.body.append(host);
document.createTextNode=value=>new Element('#text',value);
const window=new Element('window');window.innerWidth=390;window.innerHeight=844;
const text=(tag,value)=>new Element(tag,String(value));
const svgElement=(tag,attributes={})=>{const element=new Element(tag);for(const [key,value] of Object.entries(attributes))element.setAttribute(key,value);return element;};
"""
    code = (
        dom
        + _LANGUAGE_AGGREGATION
        + KLOC_JS
        + fragment
        + "\nprocess.stdout.write(JSON.stringify("
        + expression
        + "));"
    )
    completed = subprocess.run(
        [NODE, "-e", code],
        input=json.dumps(payload or {}),
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    return json.loads(completed.stdout)


def test_text_tooltip_hover_keyboard_touch_dismissal_and_rebinding_keep_descriptions_correct():
    fragment = _CONTROLLER.split("    const rowTooltip=", 1)[1].split(
        "    const sparklineWindow=", 1
    )[0]
    fragment = (
        "const rowTooltip="
        + fragment
        + r"""
const all=infoTooltip('all','Included languages / file formats',()=>[text('strong','Included languages'),text('ul','Python; Java')]);
const span=infoTooltip('30 days · 0.99 months','Observed period and rate calculation',()=>[text('span','2026-11-01 to 2026-11-30; 1 active calendar year.')]);
const states={};
all.dispatch('mouseenter');states.hover={hidden:rowTooltip.hidden,description:all.getAttribute('aria-describedby'),text:rowTooltip.textContent};
all.dispatch('mouseleave');rowTooltip.dispatch('mouseenter');states.hoverable=!rowTooltip.hidden;
document.dispatch('keydown',{key:'Escape'});states.escape={hidden:rowTooltip.hidden,description:all.getAttribute('aria-describedby')};
all.dispatch('focus');span.dispatch('focus');states.rebound={oldDescription:all.getAttribute('aria-describedby'),newDescription:span.getAttribute('aria-describedby'),text:rowTooltip.textContent};
span.dispatch('keydown',{key:'Enter'});states.enterOpens=!rowTooltip.hidden;
span.dispatch('keydown',{key:' '});states.spaceCloses=rowTooltip.hidden;
all.click();states.touchOpens=!rowTooltip.hidden;all.click();states.secondTouchCloses=rowTooltip.hidden;
all.dispatch('focus');const arrow=all.dispatch('keydown',{key:'ArrowDown'});states.scroll={position:rowTooltip.scrollTop,prevented:arrow.prevented};
document.dispatch('pointerdown',{target:rowTooltip});states.popupPointerStays=!rowTooltip.hidden;
rowTooltip.focus();states.popupFocusStays=!rowTooltip.hidden;
document.dispatch('focusin',{target:tooltipContent});states.contentFocusStays=!rowTooltip.hidden;
document.dispatch('keydown',{key:'Escape'});states.focusReturn={trigger:document.activeElement===all,hidden:rowTooltip.hidden,description:all.getAttribute('aria-describedby')};all.dispatch('focus');
document.dispatch('pointerdown',{target:document.body});states.outsideCloses=rowTooltip.hidden;
all.dispatch('focus');document.dispatch('focusin',{target:document.body});states.focusAwayCloses=rowTooltip.hidden;
all.dispatch('focus');window.innerHeight=200;window.dispatch('resize');states.viewport={top:rowTooltip.style.top,maxHeight:rowTooltip.style.maxHeight,left:rowTooltip.style.left};
hideTooltip();states.final={children:host.children.length,parent:rowTooltip.parentElement.id,hidden:rowTooltip.hidden,description:all.getAttribute('aria-describedby'),role:rowTooltip.getAttribute('role'),regionName:rowTooltip.getAttribute('aria-label'),scrollTabIndex:rowTooltip.tabIndex,contentRole:tooltipContent.getAttribute('role'),contentTabIndex:tooltipContent.tabIndex ?? null,allName:all.getAttribute('aria-label'),spanName:span.getAttribute('aria-label'),tabIndex:all.tabIndex,mouseleaveHandlers:(all.events.mouseleave || []).length};
"""
    )
    result = _dom_fragment(fragment, "states")
    assert result["hover"] == {
        "hidden": False,
        "description": "dev-row-tooltip-content",
        "text": "Included languagesPython; Java",
    }
    assert result["hoverable"] and result["escape"] == {"hidden": True, "description": None}
    assert result["rebound"]["oldDescription"] is None
    assert result["rebound"]["newDescription"] == "dev-row-tooltip-content"
    assert "2026-11-01" in result["rebound"]["text"]
    for key in [
        "enterOpens",
        "spaceCloses",
        "touchOpens",
        "secondTouchCloses",
        "popupPointerStays",
        "popupFocusStays",
        "contentFocusStays",
        "outsideCloses",
        "focusAwayCloses",
    ]:
        assert result[key]
    assert result["scroll"] == {"position": 40, "prevented": True}
    assert result["focusReturn"] == {"trigger": True, "hidden": True, "description": None}
    assert result["viewport"] == {"top": "8px", "maxHeight": "184px", "left": "162px"}
    assert result["final"]["children"] == 1 and result["final"]["hidden"]
    assert result["final"]["description"] is None and result["final"]["role"] == "region"
    assert result["final"]["parent"] == "developer-activity"
    assert result["final"]["regionName"] == "Contributor row details"
    assert result["final"]["scrollTabIndex"] == 0
    assert (
        result["final"]["contentRole"] == "tooltip" and result["final"]["contentTabIndex"] is None
    )
    assert result["final"]["allName"].startswith("all.")
    assert result["final"]["spanName"].startswith("30 days · 0.99 months.")
    assert result["final"]["tabIndex"] == 0 and result["final"]["mouseleaveHandlers"] == 0


def test_sparkline_dom_draws_red_before_green_and_returns_inline_window_totals():
    record = spark_record("2026-06-01", "2026-06-01", [("2026-06", 10000, 2000)])
    fragment = _CONTROLLER.split("    const sparklineWindow=", 1)[1].split(
        "    const renderLanguageTable", 1
    )[0]
    result = _dom_fragment(
        "const sparklineWindow=" + fragment,
        "(()=>{const result=sparkline(input.record,10000),svg=result.chart.children[0];return {totals:result.totals.textContent,role:result.totals.getAttribute('role'),title:result.totals.title,chartText:result.chart.textContent,series:svg.children.filter(child=>['path','circle'].includes(child.tagName)).map(child=>({tag:child.tagName,color:child.getAttribute('stroke') || child.getAttribute('fill')}))};})()",
        {"report": {"collected_at": "2026-12-05T00:00:00Z"}, "record": record},
    )
    assert result["totals"] == "+10k / -2k"
    assert result["role"] == "group" and "2025-01 to 2026-12" in result["title"]
    assert "+10k / -2k" not in result["chartText"]
    assert [series["color"] for series in result["series"]] == [
        "#b91c1c",
        "#b91c1c",
        "#15803d",
        "#15803d",
    ]
