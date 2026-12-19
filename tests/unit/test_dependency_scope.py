"""Every dependency reader uses the scan's one scope definition."""

import json
from pathlib import Path

import pytest

from codespyglass.analyzers.dependencies import discover_dependencies
from codespyglass.analyzers.lock_graph import build_lock_graph
from codespyglass.analyzers.package_licenses import discover_declared_package_licenses
from codespyglass.insights.path_roles import is_tooling_config
from codespyglass.scan import osv_scope_paths, write_scan
from codespyglass.scope import in_scope_paths

LOCK = "demo-package==1.2.3\n"
PKG = json.dumps({"name": "app", "license": "MIT"})
IN_SCOPE = "app/requirements.txt"
HIDDEN = (".worktrees/copy/requirements.txt", ".claude/worktrees/x/requirements.txt")
EXCLUDED = "legacy/requirements.txt"
IGNORED = (
    "node_modules/pkg/requirements.txt",
    "vendor/requirements.txt",
    "target/requirements.txt",
)
GENERATED = "bin/Release/net8.0/requirements.txt"
OWN_OUTPUT = "report/requirements.txt"
NUGET_OBJ = "svc/obj/packages.lock.json"
NUGET = json.dumps(
    {"version": 1, "dependencies": {"net8.0": {"Newtonsoft.Json": {"resolved": "13.0.1"}}}}
)


def _project(root: Path) -> Path:
    for relative in (IN_SCOPE, *HIDDEN, EXCLUDED, *IGNORED, GENERATED, OWN_OUTPUT):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(LOCK, encoding="utf-8")
    for relative in (NUGET_OBJ,):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(NUGET, encoding="utf-8")
    for relative in ("app/package.json", ".worktrees/copy/package.json", "legacy/package.json"):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(PKG, encoding="utf-8")
    return root


def _kwargs(root: Path) -> dict:
    return {"excludes": ("legacy",), "exclude_paths": (root / "report",)}


def _sources(root: Path, **extra) -> set[str]:
    dependencies = discover_dependencies(root, **_kwargs(root), **extra)
    return {path for dep in dependencies for path in dep.source_paths}


def test_inventory_honours_every_scope_rule(tmp_path):
    root = _project(tmp_path)
    # Generated build output is labelled, not left out; excludes, ignored, hidden and the
    # scan's own output still apply.
    assert _sources(root) == {IN_SCOPE, NUGET_OBJ, GENERATED}


def test_include_hidden_brings_hidden_folders_in_for_every_reader(tmp_path):
    root = _project(tmp_path)
    expected = {IN_SCOPE, NUGET_OBJ, GENERATED, *HIDDEN}
    assert _sources(root, include_hidden=True) == expected
    scope = in_scope_paths(root, include_hidden=True, **_kwargs(root))
    assert {p for p in scope if p.endswith(("requirements.txt", "packages.lock.json"))} == expected
    licenses, _ = discover_declared_package_licenses(root, include_hidden=True, **_kwargs(root))
    assert {r.source_path for r in licenses} == {"app/package.json", ".worktrees/copy/package.json"}


def test_all_readers_agree_on_one_scope_set(tmp_path):
    root = _project(tmp_path)
    scope = in_scope_paths(root, **_kwargs(root))
    assert scope == osv_scope_paths(root, **_kwargs(root))
    assert _sources(root) <= scope
    assert _sources(root) == _sources(root, scope_paths=scope)
    licenses, _ = discover_declared_package_licenses(root, scope_paths=scope)
    assert {r.source_path for r in licenses} == {"app/package.json"}
    # the lockfile graph only sees manifests the scope allows
    inventory = sorted(scope)
    graph = build_lock_graph(root, IN_SCOPE, inventory)
    assert graph is not None


def test_explicit_scope_wins_over_walking(tmp_path):
    root = _project(tmp_path)
    assert _sources(root, scope_paths=frozenset({HIDDEN[0]})) == {HIDDEN[0]}


def test_scan_root_that_is_itself_hidden_still_works(tmp_path):
    root = _project(tmp_path / ".hidden-root")
    assert IN_SCOPE in _sources(root)


@pytest.mark.parametrize("hidden", [False, True])
def test_analyzer_message_counts_scope_without_paths(tmp_path, hidden):
    root = _project(tmp_path / "proj")
    output = tmp_path / "out"
    write_scan(
        root,
        output,
        excludes=("legacy",),
        include_hidden=hidden,
        vulnerability_mode=None,
        report_sections=("dependencies",),
    )
    data = json.loads((output / "results.json").read_text())
    status = next(a for a in data["analyzers"] if a["name"] == "dependency_inventory")
    message = status["message"]
    assert "manifest(s) in scope" in message
    # Only hidden folders are out of scope here; generated output is in scope.
    assert ("skipped as out of scope" in message) is not hidden
    assert ".worktrees" not in message and "legacy" not in message
    paths = {p for d in data["dependencies"] for p in d["source_paths"]}
    assert (HIDDEN[0] in paths) is hidden
    assert EXCLUDED not in paths and GENERATED in paths
    if hidden:
        assert "hidden folders" not in message
    else:
        assert "--include-hidden" in message


def test_only_lockfile_in_hidden_folder_is_reported_not_silently_empty(tmp_path):
    root = tmp_path / "proj"
    (root / ".worktrees" / "c").mkdir(parents=True)
    (root / ".worktrees" / "c" / "requirements.txt").write_text(LOCK)
    (root / "main.py").write_text("print(1)\n")
    write_scan(root, tmp_path / "out", vulnerability_mode=None, report_sections=("dependencies",))
    data = json.loads((tmp_path / "out" / "results.json").read_text())
    status = next(a for a in data["analyzers"] if a["name"] == "dependency_inventory")
    assert status["status"] == "skipped"
    assert "No supported dependency manifest detected" in status["message"]
    assert "hidden folders" in status["message"] and "--include-hidden" in status["message"]
    assert data["dependencies"] == []


def test_no_manifest_anywhere_keeps_original_message(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "main.py").write_text("print(1)\n")
    write_scan(root, tmp_path / "out", vulnerability_mode=None, report_sections=("dependencies",))
    data = json.loads((tmp_path / "out" / "results.json").read_text())
    status = next(a for a in data["analyzers"] if a["name"] == "dependency_inventory")
    assert status["message"] == "No supported dependency manifest detected."


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("vitest.config.ts", True),
        ("web/jest.config.js", True),
        ("playwright.config.ts", True),
        ("cypress.config.mjs", True),
        ("karma.conf.js", True),
        ("webpack.config.prod.js", True),
        ("vite.config.ts", True),
        (".eslintrc.json", True),
        (".eslintrc", True),
        ("eslint.config.mjs", True),
        ("tsup.config.ts", True),
        ("pkg/conftest.py", True),
        ("noxfile.py", True),
        ("setup.py", True),
        ("crate/build.rs", True),
        ("Gruntfile.js", True),
        ("gulpfile.babel.js", True),
        ("src/app.ts", False),
        ("src/setup.py.bak", False),
        ("src/mysetup.py", False),
    ],
)
def test_tooling_config_classification(path, expected):
    assert is_tooling_config(path) is expected
