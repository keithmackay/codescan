"""Conventional CI configuration in hidden folders is analysed by default (issue 26)."""

import json
from pathlib import Path

import pytest

from codespyglass.discovery import (
    CONVENTIONAL_CI_PATTERNS,
    discover_files,
    is_conventional_ci_path,
)
from codespyglass.optional_tools import _files
from codespyglass.scan import write_scan
from codespyglass.scope import in_scope_paths

WORKFLOW = """\
name: ci
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: make test
"""
GITLAB = "stages: [test]\ntest:\n  script:\n    - make test\n"


def _project(root: Path) -> Path:
    files = {
        ".github/workflows/ci.yml": WORKFLOW,
        ".github/other.txt": "not ci\n",
        ".env": "TOKEN=placeholder\n",
        ".gitlab-ci.yml": GITLAB,
        "main.py": "print(1)\n",
    }
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _paths(root: Path, **kwargs) -> list[str]:
    return [item.relative_path for item in discover_files(root, **kwargs)]


def test_default_discovery_admits_only_conventional_ci_files(tmp_path):
    root = _project(tmp_path)
    assert _paths(root) == [".github/workflows/ci.yml", ".gitlab-ci.yml", "main.py"]


def test_include_hidden_is_unchanged(tmp_path):
    root = _project(tmp_path)
    assert _paths(root, include_hidden=True) == [
        ".env",
        ".github/other.txt",
        ".github/workflows/ci.yml",
        ".gitlab-ci.yml",
        "main.py",
    ]


def test_user_exclude_wins_over_convention(tmp_path):
    root = _project(tmp_path)
    assert _paths(root, excludes=(".github/**",)) == [".gitlab-ci.yml", "main.py"]
    assert _paths(root, excludes=(".github",)) == [".gitlab-ci.yml", "main.py"]


@pytest.mark.parametrize(
    "relative",
    [
        ".github/workflows/ci.yml",
        ".github/workflows/nested/reusable.yaml",
        ".github/actions/setup/action.yml",
        ".github/dependabot.yml",
        ".github/dependabot.yaml",
        ".gitlab-ci.yml",
        ".gitlab/ci/build.yml",
        ".circleci/config.yml",
        ".buildkite/pipeline.yml",
        ".azure-pipelines/build.yml",
        ".drone.yml",
        ".travis.yml",
        ".woodpecker.yml",
        ".woodpecker/build.yml",
        "services/api/.github/workflows/ci.yml",
        "services/api/.gitlab-ci.yml",
    ],
)
def test_conventional_paths_are_admitted_at_root_and_nested_project_roots(tmp_path, relative):
    assert is_conventional_ci_path(relative)
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x: 1\n", encoding="utf-8")
    assert _paths(tmp_path) == [relative]


@pytest.mark.parametrize(
    "relative",
    [
        ".github/secret.txt",
        ".github/ISSUE_TEMPLATE/bug.yml",
        ".github/workflows/.env",
        ".github/workflows/.hidden/ci.yml",
        ".env",
        ".npmrc",
        ".hidden/.github/workflows/ci.yml",
        ".worktrees/copy/.gitlab-ci.yml",
        ".circleci/.secrets",
    ],
)
def test_other_hidden_files_stay_excluded(tmp_path, relative):
    assert not is_conventional_ci_path(relative)
    path = tmp_path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x: 1\n", encoding="utf-8")
    assert _paths(tmp_path) == []


def test_pruning_descends_only_toward_conventional_paths(tmp_path, monkeypatch):
    # A subfolder keeps conftest's isolated home folder out of the walked tree.
    root = _project(tmp_path / "project")
    (root / ".github" / "ISSUE_TEMPLATE").mkdir()
    (root / ".github" / "ISSUE_TEMPLATE" / "bug.yml").write_text("x: 1\n")
    (root / ".cache" / "deep").mkdir(parents=True)
    from codespyglass import discovery

    visited: list[str] = []
    real_walk = discovery.os.walk

    def walk(*args, **kwargs):
        for current, directories, filenames in real_walk(*args, **kwargs):
            visited.append(Path(current).relative_to(root).as_posix())
            yield current, directories, filenames

    monkeypatch.setattr(discovery.os, "walk", walk)
    discover_files(root)
    assert sorted(visited) == [".", ".github", ".github/workflows"]


def test_other_discovery_consumers_see_admitted_ci_files(tmp_path):
    root = _project(tmp_path)
    scope = in_scope_paths(root)
    assert ".github/workflows/ci.yml" in scope and ".env" not in scope
    optional_tool_files = {item.relative_path for item in _files(root, (), ())}
    assert ".gitlab-ci.yml" in optional_tool_files
    assert ".github/other.txt" not in optional_tool_files


def _scan(root: Path, output: Path, **kwargs) -> dict:
    write_scan(
        root, output, vulnerability_mode=None, report_sections=("composition", "security"), **kwargs
    )
    return json.loads((output / "results.json").read_text(encoding="utf-8"))


def _ci_status(data: dict) -> dict:
    return next(row for row in data["analyzers"] if row["name"] == "language.ci")


def test_ci_pack_parses_workflow_by_default_and_scope_records_convention(tmp_path):
    root = _project(tmp_path / "proj")
    data = _scan(root, tmp_path / "out")
    status = _ci_status(data)
    assert status["status"] == "completed"
    assert status["message"].startswith("Parsed 2/2 file(s)")
    scope = data["scope"]
    assert scope["include_hidden"] is False
    assert scope["conventional_ci_paths"] == list(CONVENTIONAL_CI_PATTERNS)
    assert scope["conventional_ci_files_admitted"] == 2
    assert scope["conventional_ci_files_excluded"] == 0
    markdown = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert "Hidden CI configuration admitted by convention: 2 file(s)" in markdown
    assert {row["path"] for row in data["files"]} == {
        ".github/workflows/ci.yml",
        ".gitlab-ci.yml",
        "main.py",
    }


def test_include_hidden_scan_records_no_convention(tmp_path):
    root = _project(tmp_path / "proj")
    data = _scan(root, tmp_path / "out", include_hidden=True)
    assert _ci_status(data)["status"] == "completed"
    assert data["scope"]["conventional_ci_paths"] == []
    assert data["scope"]["conventional_ci_files_admitted"] == 0


def test_user_exclude_of_ci_files_is_named_in_the_ci_pack_reason(tmp_path):
    root = _project(tmp_path / "proj")
    data = _scan(root, tmp_path / "out", excludes=(".github/**", ".gitlab-ci.yml"))
    status = _ci_status(data)
    assert status["status"] == "skipped"
    assert "2 conventional CI configuration file(s)" in status["message"]
    assert "excluded by --exclude" in status["message"]
    assert "nothing to parse" not in status["message"]
    assert data["scope"]["conventional_ci_files_excluded"] == 2


def test_empty_pack_without_ci_files_reads_as_not_applicable(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "main.py").write_text("print(1)\n")
    status = _ci_status(_scan(root, tmp_path / "out"))
    assert status["status"] == "skipped"
    assert status["message"] == (
        "No files for the CI configuration pack were found in the scan scope; nothing to parse."
    )


def test_assessment_buckets_empty_pack_as_not_applicable_but_excluded_ci_as_skipped():
    from codespyglass.assessment_report import _analyzer_bucket

    empty = "No files for the CI configuration pack were found in the scan scope; nothing to parse."
    assert _analyzer_bucket({"name": "language.ci", "status": "skipped", "message": empty}) == (
        "not_applicable"
    )
    excluded = (
        "No files for the CI configuration pack were analysed: 3 conventional CI configuration "
        "file(s) exist but were excluded by --exclude pattern(s); remove the matching pattern "
        "to analyse them."
    )
    assert _analyzer_bucket({"name": "language.ci", "status": "skipped", "message": excluded}) == (
        "skipped"
    )
