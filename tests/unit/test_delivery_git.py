"""Read-only, bounded local Git evidence for delivery-work analysis."""

import json
import os
import subprocess
from dataclasses import asdict
from pathlib import Path

import pytest

from codespyglass.delivery_git import collect_delivery_history


def _run(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    return result.stdout.strip()


def _repo(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    _run(root, "config", "user.name", "Private Author")
    _run(root, "config", "user.email", "private@example.invalid")


def _commit(
    root: Path,
    name: str,
    content: str,
    *,
    date: str = "2025-06-01T12:00:00+00:00",
    allow_empty: bool = False,
    message: str = "fixture change",
) -> str:
    if not allow_empty:
        (root / name).write_text(content, encoding="utf-8")
        _run(root, "add", "--", name)
    environment = os.environ | {"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
    args = ["commit", "-q", "-m", message]
    if allow_empty:
        args.insert(1, "--allow-empty")
    _run(root, *args, env=environment)
    return _run(root, "rev-parse", "HEAD")


def test_collects_private_commit_metadata_without_source_identities_or_paths(
    tmp_path: Path,
) -> None:
    root = tmp_path / "app"
    _repo(root)
    first = _commit(root, "first.py", "one\n", date="2024-12-31T23:30:00-01:00")
    second = _commit(root, "second.py", "two\n", date="2025-01-01T00:00:00+00:00")

    report = collect_delivery_history(root)

    assert report.status == "completed"
    assert report.object_format in {"sha1", "sha256"}
    assert report.repository_id != str(root)
    assert len(report.repository_id) == 64
    assert {item.oid for item in report.commits} == {first, second}
    assert {item.committed_at for item in report.commits} == {
        "2025-01-01T00:30:00Z",
        "2025-01-01T00:00:00Z",
    }
    assert all(item.changed_path_count == 1 for item in report.commits)
    encoded = json.dumps(asdict(report))
    for private in (
        str(root),
        "Private Author",
        "private@example.invalid",
        "fixture change",
        "first.py",
    ):
        assert private not in encoded


def test_excludes_merge_and_empty_commits_with_explicit_counts(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _repo(root)
    _commit(root, "base.txt", "base\n")
    main_branch = _run(root, "rev-parse", "--abbrev-ref", "HEAD")
    _run(root, "branch", "feature")
    _run(root, "checkout", "-q", "feature")
    _commit(root, "feature.txt", "feature\n")
    _run(root, "checkout", "-q", main_branch)
    _commit(root, "main.txt", "main\n")
    _run(root, "merge", "--no-ff", "-q", "feature", "-m", "private merge title")
    _commit(root, "", "", allow_empty=True)

    report = collect_delivery_history(root)

    assert report.status == "completed"
    assert report.excluded_merges == 1
    assert report.excluded_empty == 1
    assert len(report.commits) == 3
    assert all(len(item.parents) <= 1 and item.changed_path_count > 0 for item in report.commits)


def test_cap_and_shallow_history_are_partial_and_report_omissions(tmp_path: Path) -> None:
    origin = tmp_path / "origin"
    _repo(origin)
    _commit(origin, "a.txt", "a\n", date="2024-01-01T00:00:00+00:00")
    _commit(origin, "b.txt", "b\n", date="2024-01-02T00:00:00+00:00")
    _commit(origin, "c.txt", "c\n", date="2024-01-03T00:00:00+00:00")

    capped = collect_delivery_history(origin, max_commits=2)
    assert capped.status == "partial"
    assert capped.omitted_commits == 1
    assert any("limit" in item for item in capped.reasons)

    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth=1", origin.as_uri(), str(shallow)], check=True)
    partial = collect_delivery_history(shallow)
    assert partial.status == "partial"
    assert len(partial.commits) == 1
    assert any("shallow" in item for item in partial.reasons)


def test_worktrees_share_nonreversible_common_directory_identity(tmp_path: Path) -> None:
    root = tmp_path / "main"
    _repo(root)
    _commit(root, "one.txt", "one\n")
    subprocess.run(
        ["git", "-C", str(root), "worktree", "add", "-q", "-b", "other", str(tmp_path / "wt")],
        check=True,
    )

    main = collect_delivery_history(root)
    worktree = collect_delivery_history(tmp_path / "wt")

    assert main.repository_id == worktree.repository_id
    assert main.commits[0].oid == worktree.commits[0].oid


def test_unavailable_folder_has_no_private_path_and_options_are_bounded(tmp_path: Path) -> None:
    report = collect_delivery_history(tmp_path / "not a repo")
    assert report.status == "unavailable"
    assert str(tmp_path) not in json.dumps(asdict(report))
    with pytest.raises(ValueError):
        collect_delivery_history(tmp_path, max_commits=0)
    with pytest.raises(ValueError):
        collect_delivery_history(tmp_path, max_commits=10_001)


def test_shell_git_overrides_cannot_redirect_selected_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    selected, unrelated = tmp_path / "selected", tmp_path / "unrelated"
    _repo(selected)
    _repo(unrelated)
    selected_oid = _commit(selected, "selected.txt", "selected\n")
    _commit(unrelated, "other.txt", "other\n")
    monkeypatch.setenv("GIT_DIR", str(unrelated / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(unrelated))

    report = collect_delivery_history(selected)

    assert report.status == "completed"
    assert [item.oid for item in report.commits] == [selected_oid]
