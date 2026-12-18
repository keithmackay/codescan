from dataclasses import replace

import pytest

from codespyglass.analyzers.inventory import FileInventory
from codespyglass.languages.runner import analyze_source
from codespyglass.models import AnalyzerStatus, Evidence, Finding
from codespyglass.report_context import build_report_context
from codespyglass.subprojects import Subproject, SubprojectDiscovery


def _discovery(projects=(), root_is_git=False):
    return SubprojectDiscovery(list(projects), "completed", [], root_is_git, 1)


def _file(path, language="Python", loc=10):
    return FileInventory(path, language, loc, 0, loc, 100)


def _python(path, branches=0):
    source = "def run(value):\n"
    for index in range(branches):
        source += f"    if value == {index}:\n        return {index}\n"
    source += "    return 0\n"
    return analyze_source("python", source.encode(), ".py", path)


def _priorities(row):
    return {item["metric_id"]: item for item in row["priority_assessments"]}


def test_language_grades_are_independent_and_do_not_inherit_system_worst_case():
    python = _python("service/app.py", 30)
    javascript = analyze_source("javascript", b"function run() { return 1; }", ".js", "web/app.js")
    context = build_report_context(
        [_file(python.path, loc=80), _file(javascript.path, "JavaScript", 20)],
        [python, javascript],
        [],
        [],
        discovery=_discovery(),
        root_label="example",
    )
    languages = {row["language"]: row for row in context["language_metrics"]}
    py, js = _priorities(languages["python"]), _priorities(languages["javascript"])
    assert py["maintainability.branching"]["level"] == 2
    assert js["maintainability.branching"]["level"] == 5
    assert "31" in py["maintainability.branching"]["summary"]
    assert "1" in js["maintainability.branching"]["summary"]
    assert all(item["path"] == python.path for item in py["maintainability.branching"]["examples"])
    assert all(
        item["path"] == javascript.path for item in js["maintainability.branching"]["examples"]
    )
    assert sum(row["loc"] for row in context["languages"]) == context["loc"] == 100


def test_project_and_language_scoping_use_the_deepest_nonoverlapping_boundary():
    projects = [
        Subproject("parent", "app", "Parent", "git_marker", True),
        Subproject("nested", "app/nested", "Nested", "git_marker", True),
    ]
    good, bad, shared = (
        _python("app/good.py"),
        _python("app/nested/bad.py", 30),
        _python("application/shared.py"),
    )
    context = build_report_context(
        [_file(source.path) for source in (good, bad, shared)],
        [good, bad, shared],
        [],
        [],
        discovery=_discovery(projects),
        root_label="Shared root",
    )
    by_project = {row["id"]: row for row in context["projects"]}
    assert set(by_project) == {"root", "parent", "nested"}
    assert sum(row["files"] for row in by_project.values()) == 3
    for key, expected, source in (("parent", 5, good), ("nested", 2, bad), ("root", 5, shared)):
        row = by_project[key]["language_metrics"][0]
        assert row["files_total"] == 1
        metric = _priorities(row)["maintainability.branching"]
        assert metric["level"] == expected
        assert [example["path"] for example in metric["examples"]] == [source.path]


def test_finding_evidence_is_filtered_by_language_and_project_before_grading():
    python = _python("backend/run.py")
    javascript = analyze_source(
        "javascript", b"function run() { return 1; }", ".js", "frontend/run.js"
    )
    finding = Finding(
        "SEC-SYNTHETIC-001",
        "security",
        "Selected review candidate",
        "Two scoped candidates.",
        severity="medium",
        confidence="medium",
        evidence=[
            Evidence("source_security_rule", python.path, "line 2"),
            Evidence("source_security_rule", "unrelated/outside.py", "line 9"),
        ],
    )
    context = build_report_context(
        [_file(python.path), _file(javascript.path, "JavaScript")],
        [python, javascript],
        [finding],
        [],
        discovery=_discovery(),
        root_label="example",
    )
    languages = {row["language"]: row for row in context["language_metrics"]}
    py = _priorities(languages["python"])["security.source_patterns"]
    js = _priorities(languages["javascript"])["security.source_patterns"]
    assert py["level"] == 3
    assert "1 selected review candidate" in py["summary"]
    assert [item["path"] for item in py["examples"]] == [python.path]
    assert js["level"] == 5
    assert "finding:SEC-SYNTHETIC-001" not in js["evidence_refs"]
    assert len(finding.evidence) == 2  # Original evidence is never mutated.


def test_shared_finding_is_split_into_each_language_evidence_without_duplicate_scope():
    first, second = _python("first/a.py"), _python("second/b.py")
    projects = [
        Subproject("one", "first", "One", "git_marker", True),
        Subproject("two", "second", "Two", "git_marker", True),
    ]
    finding = Finding(
        "SEC-SHARED-001",
        "security",
        "Shared rule",
        "Two candidates.",
        evidence=[
            Evidence("source_security_rule", first.path, "line 2"),
            Evidence("source_security_rule", second.path, "line 2"),
        ],
    )
    context = build_report_context(
        [_file(first.path), _file(second.path)],
        [first, second],
        [finding],
        [],
        discovery=_discovery(projects),
        root_label="example",
    )
    for row in context["projects"]:
        metric = _priorities(row["language_metrics"][0])["security.source_patterns"]
        assert metric["level"] == 3
        assert "1 selected review candidate" in metric["summary"]
        assert len(metric["examples"]) == 1
        assert metric["examples"][0]["path"].startswith(row["path"] + "/")


def test_sql_and_infrastructure_preserve_inapplicable_callable_metrics():
    sql = analyze_source("sql", b"SELECT 1;", ".sql", "db/check.sql", dialect="tsql")
    docker = analyze_source("dockerfile", b"FROM debian:12\n", "", "Dockerfile")
    context = build_report_context(
        [_file(sql.path, "SQL"), _file(docker.path, "Dockerfile")],
        [sql, docker],
        [],
        [],
        discovery=_discovery(),
        root_label="example",
    )
    by_language = {row["language"]: row for row in context["language_metrics"]}
    assert set(_priorities(by_language["sql"])) == {
        "security.source_patterns",
        "analysis.source_coverage",
    }
    assert set(_priorities(by_language["dockerfile"])) == {
        "infrastructure.configuration",
        "analysis.source_coverage",
    }
    raw = {row["metric_id"]: row for row in by_language["sql"]["raw_metrics"]}
    assert raw["complexity.cyclomatic.syntax"]["status"] == "not_applicable"
    assert raw["complexity.cyclomatic.syntax"]["value"] is None
    assert raw["complexity.cyclomatic.syntax"]["unit"] == "decisions"
    assert raw["sql.statements.count"]["value"] == 1
    assert by_language["sql"]["project_functions"] is None


@pytest.mark.parametrize("origin", ["generated", "vendor", "unknown"])
def test_nonproject_functions_remain_in_raw_metrics_but_cannot_earn_a_priority(origin):
    source = replace(_python("bundle.py", 30), source_origin=origin)
    context = build_report_context(
        [_file(source.path)], [source], [], [], discovery=_discovery(), root_label="example"
    )
    row = context["language_metrics"][0]
    assert row["files_total"] == 1 and row["project_files_total"] == 0
    assert row["generated_vendor_unknown_files_excluded"] == 1
    assert all(metric["level"] is None for metric in row["priority_assessments"])
    assert row["raw_metrics"]


def test_partial_language_never_inherits_green_from_another_language_or_global_analyzer():
    good = _python("good.py")
    broken = analyze_source("javascript", b"function (", ".js", "bad.js")
    context = build_report_context(
        [_file(good.path), _file(broken.path, "JavaScript")],
        [good, broken],
        [],
        [AnalyzerStatus("source_security", "completed")],
        discovery=_discovery(),
        root_label="example",
    )
    row = next(row for row in context["language_metrics"] if row["language"] == "javascript")
    metrics = _priorities(row)
    assert metrics["security.source_patterns"]["level"] is None
    assert metrics["maintainability.branching"]["level"] is None
    assert metrics["analysis.source_coverage"]["level"] == 1


def test_global_dependencies_testing_docs_and_history_are_not_assigned_to_languages():
    source = _python("app.py")
    findings = [
        Finding(
            "TESTS-DISCOVERED-001",
            "testing",
            "Tests",
            "Tests found.",
            evidence=[Evidence("file", source.path)],
        ),
        Finding(
            "DOCS-DISCOVERED-001",
            "documentation",
            "Docs",
            "Docs found.",
            evidence=[Evidence("file", source.path)],
        ),
        Finding("GIT-CONCENTRATION-001", "contributor_concentration", "History", "History."),
    ]
    context = build_report_context(
        [_file(source.path)], [source], findings, [], discovery=_discovery(), root_label="example"
    )
    ids = set(_priorities(context["language_metrics"][0]))
    assert ids == {
        "maintainability.branching",
        "maintainability.function_length",
        "maintainability.nesting",
        "security.source_patterns",
        "analysis.source_coverage",
    }
    assert "not attributed to a language" in context["language_priority_basis"]


def test_activity_coverage_distinguishes_measured_zero_and_unavailable_history():
    projects = [
        Subproject("a", "a", "A", "git_marker", True),
        Subproject("b", "b", "B", "git_marker", True),
    ]
    discovery = _discovery(projects)
    activity = {
        "status": "partial",
        "display_mode": "aggregate",
        "repositories": [
            {"path": "a", "commits": 0},
            {"path": "b", "commits": None},
        ],
    }
    context = build_report_context(
        [], [], [], [], discovery=discovery, root_label="example", repository_activity=activity
    )
    assert context["repository_activity_coverage"] == {
        "status": "partial",
        "display_mode": "aggregate",
        "repositories_discovered": 2,
        "repositories_listed": 2,
        "repositories_measured": 1,
        "basis": "Exact local Git worktree roots; measured zero commits differs from unavailable history.",
    }
    assert context["discovery"]["status"] == "completed"


def test_missing_or_incomplete_activity_cannot_report_complete_discovery_coverage():
    discovery = _discovery([Subproject("a", "a", "A", "git_marker", True)], root_is_git=True)
    missing = build_report_context([], [], [], [], discovery=discovery, root_label="example")
    assert missing["repository_activity_coverage"]["status"] == "unknown"
    assert missing["repository_activity_coverage"]["repositories_discovered"] == 2
    partial = build_report_context(
        [],
        [],
        [],
        [],
        discovery=discovery,
        root_label="example",
        repository_activity={"status": "completed", "repositories": [{"commits": 1}]},
    )
    assert partial["repository_activity_coverage"]["status"] == "partial"


def test_inventory_only_formats_have_composition_without_invented_source_grades():
    context = build_report_context(
        [_file("README.md", "Markdown", 10)],
        [],
        [],
        [],
        discovery=_discovery(),
        root_label="example",
    )
    assert context["languages"][0]["language"] == "Markdown"
    assert context["language_metrics"] == []
    assert context["projects"][0]["language_metrics"] == []
