import json
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from codespyglass.discovery import is_excluded_path
from codespyglass.scan import collect_inventory
from codespyglass.scan_collection import _mapped_globs, _Plan, write_scan_collection
from codespyglass.subprojects import Subproject, SubprojectDiscovery


def _discovery(*paths):
    return SubprojectDiscovery(
        [
            Subproject(f"project-{index}", path, path, "git_repository", True)
            for index, path in enumerate(paths)
        ],
        "completed",
        [],
        False,
        len(paths) + 1,
    )


def _file(root, name, content="line\n"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def _recording_scan(calls, *, fail=None, drift=False, unknown=False, not_requested=False):
    def scan(root, output, **kwargs):
        calls.append((root, output, kwargs))
        if fail and root.name == fail:
            raise RuntimeError("PRIVATE_TARGET_CONTENT_MUST_NOT_LEAK")
        output.mkdir(parents=True, exist_ok=True)
        items, _ = collect_inventory(
            root,
            excludes=kwargs.get("excludes", ()),
            include_hidden=kwargs.get("include_hidden", False),
            exclude_paths=(*kwargs.get("_collection_exclude_paths", ()), output),
        )
        rows = [asdict(item) for item in items]
        if drift:
            rows.append({"path": "unexpected.py", "loc": 8})
        payload = {
            "files": rows,
            "priority_assessments": [
                {
                    "metric_id": "example",
                    "title": "Synthetic check",
                    "level": None if unknown else 2,
                    "kind": "product",
                    "action": "Collect missing evidence",
                    **({"summary": "Not requested for this scan."} if not_requested else {}),
                }
            ],
            "analyzers": [{"name": "synthetic", "status": "completed"}],
        }
        (output / "results.json").write_text(json.dumps(payload))
        (output / "report.html").write_text(
            '<!doctype html><h1>Child report</h1><section id="what-is-missing">Missing</section>'
        )

    return scan


def _run(root, output, discovery, calls, *, layout="subprojects", scan=None, **kwargs):
    write_scan_collection(
        root,
        output,
        discovery=discovery,
        report_layout=layout,
        activity_view="aggregate",
        scan=scan or _recording_scan(calls),
        scan_kwargs=kwargs,
    )
    return json.loads((output / "collection.json").read_text())


def test_subprojects_index_assigns_every_file_once_and_shows_three_sections(tmp_path):
    root, output = tmp_path / "system", tmp_path / "reports"
    _file(root, "README.md")
    _file(root, "app/main.py", "x = 1\ny = 2\n")
    _file(root, "app/deep/other.py")
    _file(root, "app/deep/nested/main.ts")
    _file(root, "worker/main.cs")
    calls = []
    payload = _run(
        root,
        output,
        _discovery("app", "app/deep/nested", "worker"),
        calls,
        identity_seed="PRIVATE_SEED",
        identity_mapping={"PRIVATE": "MAPPING"},
    )

    assert len(calls) == 4
    assert payload["status"] == "completed"
    assert payload["analysis_coverage"] == "completed"
    assert sum(item["files"] for item in payload["reports"]) == payload["composition"]["files"] == 5
    assert sum(item["loc"] for item in payload["reports"]) == payload["composition"]["loc"] == 6
    assert all(item["scope_reconciliation"] == "completed" for item in payload["reports"])
    assert all(item["priority_counts"]["2"] == 1 for item in payload["reports"])
    root_call = next(call for call in calls if call[0] == root)
    assert root_call[2]["_report_label"] == "system · Shared / root files"
    assert all(
        call[2]["report_layout"] == "overall" and not call[2]["_collection_dispatch"]
        for call in calls
    )
    assigned = []
    for record in payload["reports"]:
        child = json.loads((output / record["results_path"]).read_text())
        assigned.extend((Path(record["path"]) / item["path"]).as_posix() for item in child["files"])
    assert len(assigned) == len(set(assigned)) == 5
    html = (output / "report.html").read_text()
    assert (
        html.index("1. Composition") < html.index("2. Analysis") < html.index("3. What is missing")
    )
    assert "Python" in html and "TypeScript" in html and "C#" in html
    assert "No overall score" in html or "no overall score" in html
    assert "PRIVATE_SEED" not in (output / "collection.json").read_text() + html
    assert "PRIVATE_TARGET_CONTENT" not in html
    assert not (output / "results.json").exists()  # Collection catalog is a distinct contract.


def test_unrequested_metrics_are_not_reported_as_nested_coverage_gaps(tmp_path):
    root, output = tmp_path / "system", tmp_path / "reports"
    _file(root, "app/main.py")
    calls = []
    payload = _run(
        root,
        output,
        _discovery("app"),
        calls,
        scan=_recording_scan(calls, not_requested=True),
    )
    child = next(item for item in payload["reports"] if item["path"] == "app")
    assert child["missing_metrics"] == []
    assert child["priority_counts"]["ungraded"] == 0
    assert child["analysis_coverage"] == "completed"


def test_both_generates_children_before_root_and_supplies_relative_links(tmp_path):
    root, output = tmp_path / "system", tmp_path / "reports"
    _file(root, "app/main.py")
    calls = []
    payload = _run(root, output, _discovery("app"), calls, layout="both")
    assert len(calls) == 2
    assert calls[-1][0:2] == (root, output)
    root_kwargs = calls[-1][2]
    assert root_kwargs["report_layout"] == "both"
    assert (
        root_kwargs["_subproject_reports"][0]["report_path"] == "subprojects/project-0/report.html"
    )
    assert not root_kwargs["_collection_dispatch"]
    assert payload["report_layout"] == "both"
    assert (output / "report.html").read_text().startswith("<!doctype html><h1>Child report")
    assert (output / "results.json").exists()


def test_descendant_boundaries_and_dedicated_inroot_output_do_not_hide_siblings(tmp_path):
    root = tmp_path / "system"
    output = root / "reports"
    _file(root, "app/deep/source.py")
    _file(root, "app/deep/nested/main.py")
    calls = []
    payload = _run(root, output, _discovery("app", "app/deep/nested"), calls)
    assert payload["composition"]["files"] == 2
    app_record = next(item for item in payload["reports"] if item["path"] == "app")
    child = json.loads((output / app_record["results_path"]).read_text())
    assert [item["path"] for item in child["files"]] == ["deep/source.py"]
    assert all(record["scope_reconciliation"] == "completed" for record in payload["reports"])


def test_failing_child_does_not_hide_successes_or_leak_exception_content(tmp_path):
    root, output = tmp_path / "system", tmp_path / "reports"
    _file(root, "good/main.py")
    _file(root, "bad/main.py")
    calls = []
    payload = _run(
        root, output, _discovery("good", "bad"), calls, scan=_recording_scan(calls, fail="bad")
    )
    assert len(calls) == 2
    assert payload["status"] == "partial"
    assert len(payload["failed_projects"]) == 1
    assert {item["status"] for item in payload["reports"]} == {"completed", "failed"}
    assert "RuntimeError" in (output / "report.html").read_text()
    assert (
        "PRIVATE_TARGET_CONTENT"
        not in (output / "report.html").read_text() + (output / "collection.json").read_text()
    )


def test_all_output_conflicts_are_checked_before_any_child_report_is_written(tmp_path):
    root, output = tmp_path / "system", tmp_path / "reports"
    _file(root, "a/main.py")
    _file(root, "b/main.py")
    conflict = _file(output, "subprojects/project-1/results.json", "OLD_RESULT")
    calls = []
    with pytest.raises(FileExistsError, match="--force"):
        _run(root, output, _discovery("a", "b"), calls)
    assert not calls
    assert conflict.read_text() == "OLD_RESULT"
    assert not (output / "subprojects/project-0").exists()
    _run(root, output, _discovery("a", "b"), calls, force=True)
    assert len(calls) == 2


@pytest.mark.parametrize("location", ["root", "project", "project_parent"])
def test_collection_requires_dedicated_output_directory(tmp_path, location):
    root = tmp_path / "system"
    _file(root, "services/app/main.py")
    output = {"root": root, "project": root / "services/app", "project_parent": root / "services"}[
        location
    ]
    calls = []
    with pytest.raises(OSError, match="dedicated collection output"):
        _run(root, output, _discovery("services/app"), calls)
    assert not calls


@pytest.mark.parametrize("path", ["../outside", "/absolute", "a//b", ".", "a\\b", "C:escape"])
def test_unsafe_collection_boundaries_are_rejected_without_writes(tmp_path, path):
    root, output = tmp_path / "system", tmp_path / "reports"
    root.mkdir()
    with pytest.raises(OSError, match="unsafe"):
        _run(root, output, _discovery(path), [])
    assert not output.exists()


def test_entirely_excluded_project_is_not_reported_and_excludes_are_remapped(tmp_path):
    root, output = tmp_path / "system", tmp_path / "reports"
    _file(root, "skip/main.py")
    _file(root, "keep/main.py")
    _file(root, "keep/omit.py")
    _file(root, "keep/deep/omit.py")
    _file(root, "keep/bin/generated.py")
    calls = []
    payload = _run(
        root, output, _discovery("skip", "keep"), calls, excludes=("skip", "keep/omit.py", "bin")
    )
    assert len(calls) == 1
    assert calls[0][0] == root / "keep"
    assert payload["reports"][0]["files"] == 2
    assert payload["reports"][0]["scope_reconciliation"] == "completed"
    child = json.loads((output / payload["reports"][0]["results_path"]).read_text())
    assert [item["path"] for item in child["files"]] == ["deep/omit.py", "main.py"]


@pytest.mark.parametrize(
    "pattern", ["keep/*.sql", "**/*.sql", "keep/**/x.sql", "*.sql", "keep/deep/*.sql", "keep"]
)
def test_sql_glob_remapping_retains_parent_file_match_semantics(tmp_path, pattern):
    root = tmp_path / "system"
    for name in [
        "keep/x.sql",
        "keep/root.sql",
        "keep/deep/x.sql",
        "keep/deep/more/root.sql",
        "keep/folder.sql/inside.sql",
    ]:
        _file(root, name)
    project = Subproject("project", "keep", "keep", "manifest", False)
    plan = _Plan(project, root / "keep", tmp_path / "reports", [])
    mapped = _mapped_globs(pattern, plan, sql=True)
    for relative in [
        "x.sql",
        "root.sql",
        "deep/x.sql",
        "deep/more/root.sql",
        "folder.sql/inside.sql",
    ]:
        assert is_excluded_path("keep/" + relative, (pattern,)) == is_excluded_path(
            relative, mapped
        )


def test_sql_override_order_and_non_sql_scan_settings_are_preserved(tmp_path):
    root, output = tmp_path / "system", tmp_path / "reports"
    _file(root, "keep/x.sql")
    _file(root, "keep/deep/x.sql")
    _file(root, "other/x.sql")
    calls = []
    _run(
        root,
        output,
        _discovery("keep", "other"),
        calls,
        sql_dialect="postgres",
        sql_dialect_overrides=(("keep/**/*.sql", "tsql"), ("keep/x.sql", "mysql")),
        git_since="2026-01-01",
        git_until="2026-12-31",
        identity_seed="PRIVATE_SEED",
        osv_scanner="chosen-scanner",
    )
    keep = next(call[2] for call in calls if call[0].name == "keep")
    for relative, expected in [("x.sql", "mysql"), ("deep/x.sql", "tsql")]:
        selected = keep["sql_dialect"]
        for pattern, dialect in keep["sql_dialect_overrides"]:
            if is_excluded_path(relative, (pattern,)):
                selected = dialect
        assert selected == expected
    assert keep["identity_seed"] == "PRIVATE_SEED"
    assert keep["osv_scanner"] == "chosen-scanner"
    assert keep["git_since"] == "2026-01-01"


def test_inventory_drift_and_unknown_metrics_remain_visible(tmp_path):
    root, output = tmp_path / "system", tmp_path / "reports"
    _file(root, "app/main.py")
    calls = []
    payload = _run(
        root,
        output,
        _discovery("app"),
        calls,
        scan=_recording_scan(calls, drift=True, unknown=True),
    )
    record = payload["reports"][0]
    assert record["status"] == "completed"
    assert record["scope_reconciliation"] == "partial"
    assert record["analysis_coverage"] == "partial"
    assert record["priority_counts"]["ungraded"] == 1
    assert "Synthetic check" in (output / "collection.json").read_text()
    assert "metric(s) need more evidence" in (output / "report.html").read_text()


def test_index_escapes_project_controlled_names(tmp_path):
    root, output = tmp_path / "system", tmp_path / "reports"
    _file(root, "app/main.py")
    discovery = _discovery("app")
    hostile = "<img src=x onerror=alert(1)>\x85"
    discovery = replace(discovery, projects=[replace(discovery.projects[0], name=hostile)])
    _run(root, output, discovery, [])
    html = (output / "report.html").read_text()
    assert "<img" not in html
    assert "&lt;img" in html
    assert "\x85" not in html


def test_empty_root_still_gets_a_root_report(tmp_path):
    root, output = tmp_path / "empty", tmp_path / "reports"
    root.mkdir()
    calls = []
    payload = _run(root, output, _discovery(), calls)
    assert len(calls) == 1
    assert payload["composition"]["loc"] == 0
    assert payload["composition"]["files"] == 0


def test_large_child_json_summary_is_explicitly_partial(tmp_path, monkeypatch):
    root, output = tmp_path / "system", tmp_path / "reports"
    _file(root, "app/main.py")
    monkeypatch.setattr("codespyglass.scan_collection.MAX_INDEX_RESULT_BYTES", 1)
    payload = _run(root, output, _discovery("app"), [])
    assert payload["reports"][0]["status"] == "completed"
    assert payload["reports"][0]["analysis_coverage"] == "partial"
    assert "summary limit" in payload["reports"][0]["message"]


def test_collection_project_limit_fails_before_writes(tmp_path):
    root, output = tmp_path / "system", tmp_path / "reports"
    root.mkdir()
    with pytest.raises(OSError, match="100"):
        _run(root, output, _discovery(*(str(i) for i in range(101))), [])
    assert not output.exists()


@pytest.mark.parametrize("layout", ["subprojects", "both"])
def test_real_minimal_collection_produces_complete_child_artifacts(tmp_path, layout):
    from codespyglass.scan import write_scan

    root, output = tmp_path / "system", tmp_path / "reports"
    _file(root, "README.md", "Collection fixture\n")
    _file(root, "app/main.py", "def useful(value):\n    return value\n")
    _file(root, "worker/main.ts", "function useful(value: number) { return value; }\n")
    write_scan(
        root,
        output,
        vulnerability_mode=None,
        include_package_licenses=False,
        analysis_profile="minimal",
        report_layout=layout,
        activity_view="aggregate",
        subproject_discovery=_discovery("app", "worker"),
    )
    collection = json.loads((output / "collection.json").read_text())
    assert collection["failed_projects"] == []
    assert collection["composition"]["files"] == 3
    assert len(collection["reports"]) == 3
    for record in collection["reports"]:
        assert record["status"] == "completed"
        assert record["scope_reconciliation"] == "completed"
        child = json.loads((output / record["results_path"]).read_text())
        assert child["scope"]["report_layout"] == "overall"
        assert child["scope"]["activity_view"] == "aggregate"
        assert (output / record["report_path"]).is_file()
        assert (output / record["report_path"]).with_name("evidence.html").is_file()
    if layout == "both":
        overall = json.loads((output / "results.json").read_text())
        assert overall["scope"]["report_layout"] == "both"
        assert len(overall["project_structure"]["subproject_reports"]) == 3


@pytest.mark.parametrize("layout", ["subprojects", "both"])
def test_collection_inventories_each_projects_manifests_once_and_skips_hidden_copies(
    tmp_path, layout
):
    from codespyglass.scan import write_scan

    root, output = tmp_path / "system", tmp_path / "reports"
    _file(root, "app/main.py", "def useful(value):\n    return value\n")
    _file(root, "worker/main.ts", "function useful(value: number) { return value; }\n")
    _file(root, "app/requirements.txt", "alpha==1.0.0\n")
    _file(root, "worker/requirements.txt", "beta==2.0.0\n")
    _file(root, "app/.worktrees/copy/requirements.txt", "alpha==1.0.0\n")
    _file(root, ".claude/worktrees/x/requirements.txt", "gamma==3.0.0\n")
    write_scan(
        root,
        output,
        vulnerability_mode=None,
        report_layout=layout,
        activity_view="aggregate",
        subproject_discovery=_discovery("app", "worker"),
    )
    collection = json.loads((output / "collection.json").read_text())
    seen: list[str] = []
    for record in collection["reports"]:
        child = json.loads((output / record["results_path"]).read_text())
        if record.get("path") not in ("app", "worker") and layout == "both":
            continue
        seen.extend(f"{d['name']}@{p}" for d in child["dependencies"] for p in d["source_paths"])
    assert seen.count("alpha@requirements.txt") == 1  # the hidden copy is not a second source
    assert seen.count("beta@requirements.txt") == 1
    names = {entry.split("@")[0] for entry in seen}
    assert "gamma" not in names
    assert not any(".worktrees" in entry for entry in seen)
