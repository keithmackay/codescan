import json
import subprocess
from pathlib import Path

from codespyglass.scan import write_scan


def _repo(path: Path, source_name: str, source: str) -> None:
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    (path / source_name).write_text(source)
    subprocess.run(["git", "-C", str(path), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.name=Synthetic contributor",
            "-c",
            "user.email=synthetic@example.invalid",
            "commit",
            "-qm",
            "Synthetic fixture",
        ],
        check=True,
    )


def test_collection_scan_reconciles_scope_languages_and_nested_history(tmp_path):
    root = tmp_path / "system"
    root.mkdir()
    (root / "README.md").write_text("Shared documentation\n")
    _repo(root / "api", "main.py", "def run(value):\n    return value\n")
    _repo(root / "web", "main.ts", "function run(value: number) { return value; }\n")
    output = tmp_path / "report"
    write_scan(
        root,
        output,
        vulnerability_mode=None,
        include_package_licenses=False,
        report_layout="overall",
        activity_view="aggregate",
    )
    data = json.loads((output / "results.json").read_text())
    composition = data["project_structure"]
    assert composition["files"] == len(data["files"]) == 3
    assert composition["loc"] == sum(row["loc"] for row in data["files"])
    assert sum(row["files"] for row in composition["projects"]) == 3
    assert sum(row["loc"] for row in composition["projects"]) == composition["loc"]
    assert {row["path"] for row in composition["projects"]} == {".", "api", "web"}
    assert {row["language"] for row in composition["language_metrics"]} == {"python", "typescript"}
    for language in composition["language_metrics"]:
        assert language["priority_assessments"]
        assert all(
            not row["metric_id"].startswith("dependencies.")
            for row in language["priority_assessments"]
        )
    activity = data["repository_activity"]
    assert activity["display_mode"] == "aggregate"
    assert activity["status"] == "completed"
    assert activity["aggregate"]["commit_records"] == 2
    assert activity["aggregate"]["unique_author_accounts"] is None
    assert {row["path"] for row in activity["repositories"]} == {"api", "web"}
    assert not any(row["metric_id"] == "context.activity" for row in data["priority_assessments"])
    html = (output / "report.html").read_text()
    assert (
        html.index("1. Composition") < html.index("2. Analysis") < html.index("3. What is missing")
    )
    assert "synthetic@example.invalid" not in html
    assert "Synthetic contributor" not in html


def test_manifest_scope_does_not_inherit_parent_git_history_or_identities(tmp_path):
    parent = tmp_path / "repository"
    _repo(parent, "README.md", "Parent history\n")
    child = parent / "app"
    child.mkdir()
    (child / "main.py").write_text("value = 1\n")
    output = tmp_path / "child-report"
    write_scan(
        child,
        output,
        vulnerability_mode=None,
        include_package_licenses=False,
        identity_seed="synthetic seed for the isolated fixture",
    )
    payload = json.loads((output / "results.json").read_text())
    assert payload["repository_activity"]["repositories"] == []
    states = {row["name"]: row["status"] for row in payload["analyzers"]}
    assert states["git_history"] == states["developer_activity"] == "skipped"
    assert not (output / "developer-identities.enc.json").exists()
    assert "synthetic@example.invalid" not in json.dumps(payload)
