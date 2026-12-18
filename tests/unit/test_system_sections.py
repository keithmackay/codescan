import re
from dataclasses import asdict
from html import escape
from html.parser import HTMLParser

from codespyglass.analyzers.inventory import FileInventory
from codespyglass.languages.runner import SourceAnalysis, analyze_source
from codespyglass.models import AnalyzerStatus, Evidence, Finding
from codespyglass.priorities import build_priority_assessments
from codespyglass.renderers.markdown import render_report
from codespyglass.renderers.system_sections import (
    render_language_scorecards,
    render_missing_evidence,
    render_repository_activity,
    render_system_overview,
)
from codespyglass.subprojects import Subproject, build_project_composition


def _e(value):
    return escape(str(value), quote=True)


def _composition():
    projects = [
        Subproject("api", "api", "API", "git_marker", True),
        Subproject("web", "web", "Web", "git_marker", True),
    ]
    return build_project_composition(
        [
            FileInventory("api/main.py", "Python", 20, 0, 20, 100),
            FileInventory("web/main.ts", "TypeScript", 80, 0, 80, 100),
        ],
        projects=projects,
    )


def _activity(mode="separate"):
    return {
        "display_mode": mode,
        "repositories": [
            {
                "path": "api",
                "name": "API",
                "status": "completed",
                "commits": 1300,
                "author_accounts": 8,
                "last_commit_at": "2026-11-30T00:00:00Z",
            },
            {
                "path": "web",
                "name": "Web",
                "status": "partial",
                "commits": 90,
                "author_accounts": 4,
                "shallow": True,
                "reason": "Shallow checkout.",
            },
        ],
        "aggregate": {
            "commit_records": 1390,
            "repositories_measured": 2,
            "repositories_total": 2,
            "basis": "Shared history may be counted more than once. Author accounts are not added across repositories.",
        },
    }


class Audit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.external_resources = []
        self.tags = []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        self.tags.append(tag)
        if attrs.get("id"):
            self.ids.append(attrs["id"])
        if attrs.get("src"):
            self.external_resources.append(attrs["src"])


def test_top_composition_explains_system_and_application_denominators_without_grading_size():
    report = render_system_overview(_composition(), _activity(), escape=_e)
    assert '<h2 id="what-it-is-heading">1. Composition</h2>' in report
    assert "<strong>&lt;1k</strong> nonblank lines" in report
    assert "<strong>2</strong> application / project scopes" in report
    assert "Languages / file formats" in report
    assert "<strong>2</strong> primary languages / file formats, <strong>0</strong> other" in report
    assert "Composition by application / project" in report
    assert "80.0%" in report and "20.0%" in report
    assert "TypeScript: &lt;1k (100.0%)" in report
    assert "% of scope" in report and "% of system" in report
    assert "including configuration, documentation and generated files" in report
    assert "priority-1" not in report
    assert 'data-explorer-project="api"' in report
    assert 'data-explorer-project="web"' in report
    audit = Audit()
    audit.feed(report)
    assert len(audit.ids) == len(set(audit.ids))
    assert not audit.external_resources


def test_purpose_categories_and_formats_reconcile_without_treating_metadata_as_source():
    items = [
        FileInventory("api/main.py", "Python", 20, 0, 20, 100),
        FileInventory("api/settings.yaml", "unknown", 5, 0, 5, 80),
        FileInventory("api/pnpm-lock.yaml", "unknown", 100, 0, 100, 2000),
        FileInventory("api/README.md", "unknown", 10, 0, 10, 100),
        FileInventory("api/cache.generated.js", "JavaScript", 40, 0, 40, 500),
        FileInventory("api/third_party/lib.js", "JavaScript", 30, 0, 30, 400),
        FileInventory("api/logo.png", "unknown", 0, 0, 0, 700, is_binary=True),
        FileInventory("api/data.mystery", "unknown", 500, 0, 500, 900),
    ]
    structure = build_project_composition(
        items, projects=[Subproject("api", "api", "API", "git_marker", True)]
    )
    assert structure["loc"] == sum(item.loc for item in items) == 705
    assert sum(row["loc"] for row in structure["categories"]) == 705
    assert sum(row["files"] for row in structure["categories"]) == len(items)
    assert structure["source_loc"] == 20
    html = render_system_overview(structure, None, escape=_e)
    assert "<strong>&lt;1k</strong> nonblank lines" in html
    assert "<strong>&lt;1k</strong> classified source-code lines" in html
    assert "Configuration and data" in html
    assert "Dependency and project metadata" in html
    assert "Generated and build artifacts" in html
    assert "Third-party and vendored files" in html
    assert "Assets and binaries" in html
    assert "Unrecognized files" in html
    assert "YAML" in html and "Markdown" in html and "PNG image" in html
    assert 'data-explorer-category="unknown"' in html
    assert 'data-explorer-category="dependency_metadata" data-explorer-project="api"' in html
    assert "not analyzer support or a quality grade" in html
    assert "priority-5" not in html
    markdown = render_report("Fixture", items, project_structure=structure)
    assert "All-file nonblank lines: &lt;1k" in markdown
    assert "Classified source-code lines: &lt;1k" in markdown
    assert "### File purposes / origins" in markdown
    assert "### File purposes by application" in markdown
    assert "| YAML | 2 | &lt;1k |" in markdown
    assert "| Dependency and project metadata | 1 | &lt;1k |" in markdown


def test_composition_keeps_rule_languages_and_one_percent_formats_with_collapsed_other():
    items = [
        FileInventory("app/main.py", "Python", 9000, 0, 9000, 9000),
        FileInventory("app/settings.json", "unknown", 500, 0, 500, 500),
        FileInventory("app/NOTES.rtf", "unknown", 100, 0, 100, 100),
        FileInventory("app/README.md", "unknown", 300, 0, 300, 300),
        FileInventory("app/style.css", "unknown", 99, 0, 99, 99),
        FileInventory("app/query.sql", "SQL", 1, 0, 1, 1),
        FileInventory("app/empty.go", "Go", 0, 0, 0, 0),
        FileInventory("app/logo.png", "unknown", 0, 0, 0, 100, is_binary=True),
    ]
    structure = build_project_composition(
        items, projects=[Subproject("app", "app", "App", "git_marker", True)]
    )
    html = render_system_overview(structure, None, escape=_e)
    table = re.search(
        r"<table[^>]*><caption>Languages / file formats</caption>(.*?)</table>", html, re.DOTALL
    ).group(1)
    assert "Python" in table and "SQL" in table and "Go" in table
    assert "JSON" in table and "RTF" in table and "Markdown" in table
    assert "CSS" not in table and "PNG image" not in table
    assert '<th scope="row">Other</th><td data-sort-value="99">&lt;1k</td>' in table
    assert (
        sum(
            int(value.replace(",", ""))
            for value in re.findall(r'</th><td data-sort-value="([\d,]+)">', table)
        )
        == 10000
    )
    assert '<details class="sys-other-formats">' in html
    assert "<summary>Show Other breakdown (2 formats)</summary>" in html
    detail = re.search(
        r"<table[^>]*><caption>Other formats</caption>(.*?)</table>", html, re.DOTALL
    ).group(1)
    assert "CSS" in detail and "PNG image" in detail
    assert "at least 1% of all system nonblank lines" in html
    project_table = re.search(
        r"<table[^>]*><caption>Languages / file formats in App</caption>(.*?)</table>",
        html,
        re.DOTALL,
    ).group(1)
    assert "Other" in project_table and "CSS" not in project_table
    markdown = render_report("Fixture", items, project_structure=structure)
    main = markdown.split("### Languages / file formats", 1)[1].split("<details>", 1)[0]
    assert "| SQL |" in main and "| Go |" in main and "| RTF |" in main
    assert "| Other | 2 | &lt;1k | 0.99% |" in main
    assert "| CSS |" not in main
    assert "<summary>Show Other breakdown (2 formats)</summary>" in markdown
    assert "| CSS | 1 | &lt;1k | 0.99% |" in markdown


def test_composition_default_sort_is_numeric_loc_descending_without_javascript():
    items = [
        FileInventory("api/main.py", "Python", 9, 0, 9, 9),
        FileInventory("api/package-lock.json", "unknown", 80, 0, 80, 80),
        FileInventory("web/README.md", "unknown", 1300, 0, 1300, 1300),
        FileInventory("web/logo.png", "unknown", 0, 0, 0, 100, is_binary=True),
    ]
    structure = build_project_composition(
        items,
        projects=[
            Subproject("api", "api", "API", "git_marker", True),
            Subproject("web", "web", "Web", "git_marker", True),
        ],
    )
    report = render_system_overview(structure, None, escape=_e)
    tables = re.findall(r"<table\b([^>]*)>(.*?)</table>", report, re.DOTALL)
    assert tables
    for attributes, body in tables:
        assert "data-sortable" in attributes
        column = int(re.search(r'data-default-sort="(\d+)"', attributes).group(1))
        headings = re.search(r"<thead>(.*?)</thead>", body, re.DOTALL).group(1)
        assert headings.count('class="sys-sort-button"') == headings.count('<th scope="col"')
        assert 'aria-sort="descending"' in headings
        assert " disabled " in headings
        values = []
        rows = re.search(r"<tbody>(.*?)</tbody>", body, re.DOTALL).group(1)
        for row in re.findall(r"<tr>(.*?)</tr>", rows, re.DOTALL):
            cells = re.findall(r"<(?:td|th)\b([^>]*)>.*?</(?:td|th)>", row, re.DOTALL)
            if len(cells) <= column:
                continue
            value = re.search(r'data-sort-value="([^"]*)"', cells[column]).group(1)
            values.append(float(value))
        assert values == sorted(values, reverse=True)
    assert '<td data-sort-value="1300">1k<br>' in report
    assert "<strong>3</strong> primary languages / file formats, <strong>1</strong> other" in report


def test_missing_classification_is_explicit_and_untrusted_category_labels_are_escaped():
    structure = _composition()
    structure.pop("categories", None)
    structure.pop("source_loc", None)
    for project in structure["projects"]:
        project.pop("categories", None)
        project.pop("source_loc", None)
    legacy = render_system_overview(structure, None, escape=_e)
    assert "classification was not supplied" in legacy
    assert "<strong>Not measured</strong> classified source-code lines" in legacy
    structure["categories"] = [
        {
            "category": 'unknown" data-x="bad',
            "label": "<img src=x onerror=alert(1)>",
            "loc": 100,
            "files": 2,
            "percentage": 100,
        }
    ]
    rendered = render_system_overview(structure, None, escape=_e)
    assert "<img" not in rendered
    assert "&lt;img src=x onerror=alert(1)&gt;" in rendered
    assert 'data-explorer-category="unknown&quot; data-x=&quot;bad"' in rendered


def test_language_tables_show_named_priorities_raw_measurements_and_sql_na():
    source = analyze_source(
        "python",
        ("def f(value):\n" + "    if value:\n        return 1\n" * 20 + "    return 0\n").encode(),
        path="api/main.py",
    )
    sql = analyze_source("sql", b"SELECT 1;", ".sql", "db/schema.sql", dialect="tsql")
    structure = build_project_composition([], language_analysis=[source, sql])
    for row in structure["language_metrics"]:
        chosen = [source] if row["language"] == "python" else [sql]
        row["priority_assessments"] = [
            asdict(a) for a in build_priority_assessments(language_analysis=chosen)
        ]
    report = render_language_scorecards(structure, escape=_e)
    assert "How the metrics differ by language" in report
    assert "There is no combined language grade" in report
    assert "21</a>" in report
    assert "2 · Strongly recommend fixing" in report
    assert 'data-explorer-metric="maintainability.branching"' in report
    assert 'data-explorer-language="python"' in report
    assert "Not applicable" in report
    assert "sql.statements.count" in report
    assert "SQL, infrastructure and complete measurement profiles" in report


def test_activity_respects_separate_or_aggregate_without_inventing_combined_authors():
    separate = render_repository_activity(_activity(), escape=_e)
    assert "1,300" in separate and ">90<" in separate
    assert "1,390 observed repository-commit records" not in separate
    assert "See each repository separately" not in separate
    aggregate = render_repository_activity(_activity("aggregate"), escape=_e)
    assert "1,390 observed repository-commit records" in aggregate
    assert "See each repository separately" in aggregate
    assert "Author accounts are not added across repositories" in aggregate
    assert "Shallow checkout." in aggregate
    assert render_repository_activity(None, escape=_e) == ""


def test_missing_keeps_generated_gaps_separate_and_optional_checks_out_of_failures():
    generated = SourceAnalysis(
        "dist/large.js",
        "javascript",
        "partial",
        "Tree-sitter",
        "1",
        None,
        None,
        reason="Source exceeds the 2 MiB limit.",
        source_origin="generated",
    )
    report = render_missing_evidence(
        [],
        [
            AnalyzerStatus("language.java", "skipped", "Parsed 0/0 files."),
            AnalyzerStatus("complexity", "skipped", "No Python files."),
            AnalyzerStatus("source_security", "skipped", "No Python files."),
            AnalyzerStatus("developer_activity", "skipped", "Not selected."),
        ],
        [generated],
        None,
        escape=_e,
    )
    assert "3. What is missing" in report
    assert "Generated/vendor artifact checks kept separate (1)" in report
    assert "Project-source checks to complete" not in report
    assert "Source exceeds the 2 MiB limit." in report
    assert "Optional identity-based analysis not selected" in report
    assert "not a failed product metric" in report
    assert "Parsed 0/0" not in report
    assert "No Python files." not in report


def test_missing_reports_real_project_and_repository_gaps_with_next_steps():
    source = SourceAnalysis(
        "api/main.py", "python", "partial", "AST", "1", None, None, reason="Malformed source."
    )
    priorities = build_priority_assessments(language_analysis=[source])
    report = render_missing_evidence(
        priorities,
        [AnalyzerStatus("vulnerability_lookup", "failed", "Scanner failed.")],
        [source],
        _activity(),
        escape=_e,
    )
    assert "Project-source checks to complete (1)" in report
    assert "Malformed source." in report
    assert "Scanner failed." in report
    assert "Repository history to complete" in report
    assert "Shallow checkout." in report
    assert "<strong>Next step:</strong>" in report


def test_nocallable_sql_scope_is_not_listed_as_missing_function_analysis():
    sql = analyze_source("sql", b"SELECT 1;", ".sql", "schema.sql", dialect="tsql")
    priorities = build_priority_assessments(language_analysis=[sql])
    report = render_missing_evidence(priorities, [], [sql], None, escape=_e)
    assert "Complicated functions" not in report
    assert "Long functions" not in report
    assert "Deeply nested logic" not in report


def test_hostile_project_labels_and_activity_are_escaped_and_previews_bounded():
    structure = _composition()
    for project in structure["projects"]:
        project["name"] = "<script>alert(1)</script>"
        project["id"] = '"><img src=x onerror=alert(1)>'
    structure["projects"].extend(
        [
            {
                "id": f"project-{n}",
                "name": f"OverflowScope{n}",
                "path": f"overflow{n}",
                "files": 0,
                "loc": 0,
                "languages": [],
            }
            for n in range(35)
        ]
    )
    html = render_system_overview(structure, None, escape=_e)
    assert "<script>" not in html and "<img src=" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "OverflowScope34" not in html
    assert "Previews show up to 30" in html
    assert "Browse the complete composition" in html
    assert 'data-explorer-search="project_structure"' in html
    audit = Audit()
    audit.feed(html)
    assert "script" not in audit.tags and "img" not in audit.tags


def test_no_project_origin_measurements_do_not_claim_a_bad_or_green_code_grade():
    source = analyze_source("javascript", b"function f() { return 1; }", path="dist/app.js")
    structure = build_project_composition([], language_analysis=[source])
    report = render_language_scorecards(structure, escape=_e)
    assert "No project-source scope" in report
    assert "priority-5" not in report
    assert "0/0 completed" in report


def test_missing_includes_graded_visibility_gaps_but_not_measured_low_coverage():
    no_artifact = next(
        item
        for item in build_priority_assessments(
            analyzers=[AnalyzerStatus("tests_docs_discovery", "completed")]
        )
        if item.metric_id == "testing.coverage_evidence"
    )
    assert no_artifact.level is not None
    report = render_missing_evidence([no_artifact], [], [], None, escape=_e)
    assert "Test coverage evidence" in report
    assert "<strong>Next step:</strong>" in report
    supplied = Finding(
        "COVERAGE-ARTIFACT-001",
        "testing",
        "Coverage artifact",
        "Supplied coverage.",
        evidence=[Evidence("coverage", detail="50/100 lines")],
    )
    measured = next(
        item
        for item in build_priority_assessments(
            findings=[supplied], analyzers=[AnalyzerStatus("tests_docs_discovery", "completed")]
        )
        if item.metric_id == "testing.coverage_evidence"
    )
    assert measured.level == 3
    report = render_missing_evidence([measured], [], [], None, escape=_e)
    assert "Test coverage evidence" not in report
    assert "no recorded incomplete results" in report


def test_separate_report_links_accept_only_generated_relative_report_paths():
    structure = build_project_composition([])
    structure["subproject_reports"] = [
        {
            "name": "Valid",
            "report_path": "subprojects/project-123/report.html",
            "status": "completed",
        },
        {"name": "Escaped", "report_path": "subprojects/%2e%2e/report.html", "status": "completed"},
        {
            "name": "Remote",
            "report_path": "https://example.invalid/report.html",
            "status": "completed",
        },
    ]
    report = render_system_overview(structure, None, escape=_e)
    assert 'href="subprojects/project-123/report.html"' in report
    assert 'href="subprojects/%2e%2e' not in report
    assert 'href="https://example.invalid' not in report


def test_failed_child_report_is_visible_in_what_is_missing():
    report = render_missing_evidence(
        [],
        [],
        [],
        None,
        escape=_e,
        collection_reports=[
            {"name": "<unsafe>", "status": "failed", "message": "Access unavailable"}
        ],
    )
    assert "Separate project reports to complete" in report
    assert "&lt;unsafe&gt;" in report
    assert "Access unavailable" in report
    assert "no recorded incomplete results" not in report
