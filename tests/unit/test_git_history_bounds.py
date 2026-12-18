"""A history read stopped at its output or time limit keeps the commits Git fully wrote.

Real temporary repositories with a lowered output cap; nothing touches the network.
"""

import os
import re
import subprocess
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from codespyglass import developer_report, repository_activity
from codespyglass.developer_report import _COMMIT_HEADER, collect_developer_report
from codespyglass.git_history_bounds import complete_commit_prefix, truncated_window_reason
from codespyglass.git_partial_clone import PARTIAL_CLONE_REASON
from codespyglass.insights import delivery
from codespyglass.insights.delivery import collect_delivery_insights
from codespyglass.repository_activity import _git, _GitResult, collect_repository_activity

COMMITS = 24
START = date(2025, 1, 1)
WINDOW = re.compile(
    r"Only the newest (\d+) commit\(s\) \((\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})\) were read; "
    r"the requested history \(up to [\d,]+ commits\) exceeded the [\d.]+ MiB Git output limit\."
)


def _git_ok(repo: Path, *args: str, env: dict[str, str] | None = None) -> None:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args], check=False, capture_output=True, text=True, env=env
    )
    assert completed.returncode == 0, completed.stderr


def _day(index: int) -> str:
    return (START + timedelta(days=index)).isoformat()


@pytest.fixture(scope="module")
def repos(tmp_path_factory) -> SimpleNamespace:
    base = tmp_path_factory.mktemp("bounded-history")
    origin = base / "origin"
    origin.mkdir()
    _git_ok(origin, "init", "-q")
    _git_ok(origin, "config", "uploadpack.allowFilter", "true")
    for index in range(COMMITS):
        for slot in range(3):
            path = origin / f"src/module_{slot}/long_component_file_name_{slot}.py"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"value = {index}\n" * (index + 1))
        _git_ok(origin, "add", "-A")
        author = "Alice" if index % 2 else "Bob"
        stamp = f"{_day(index)}T12:00:00+00:00"
        environment = os.environ | {
            "GIT_AUTHOR_NAME": author,
            "GIT_AUTHOR_EMAIL": f"{author.lower()}@example.invalid",
            "GIT_COMMITTER_NAME": author,
            "GIT_COMMITTER_EMAIL": f"{author.lower()}@example.invalid",
            "GIT_AUTHOR_DATE": stamp,
            "GIT_COMMITTER_DATE": stamp,
        }
        _git_ok(origin, "commit", "-qm", f"feat: step {index}", env=environment)
    partial = base / "partial"
    subprocess.run(
        [
            "git",
            "clone",
            "-q",
            "--filter=blob:none",
            "--no-local",
            origin.resolve().as_uri(),
            str(partial),
        ],
        check=True,
        capture_output=True,
    )
    return SimpleNamespace(origin=origin.resolve(), partial=partial.resolve())


def _window(reason: str | None) -> tuple[int, str, str]:
    assert reason is not None
    match = WINDOW.search(reason)
    assert match, reason
    return int(match.group(1)), match.group(2), match.group(3)


def test_complete_commit_prefix_drops_only_the_possibly_cut_record():
    header = re.compile(r"^\x00", re.MULTILINE)
    text = "\x00one\nA\n\x00two\nB\n\x00thr"
    assert complete_commit_prefix(text, header) == "\x00one\nA\n\x00two\nB\n"
    assert complete_commit_prefix("\x00only-one-cut", header) == ""
    assert complete_commit_prefix("", header) == ""


def test_developer_header_ignores_object_id_shaped_paths():
    sha, other = "a" * 40, "b" * 40
    meta = f":100644 100644 {'1' * 40} {'2' * 40} M"
    text = (
        f"\x00{sha}\x00n\x00e\x002025-01-01T00:00:00+00:00\x00\x00\n{meta}\x00{other}\x00"
        f"\x00{other}\x00n\x00e\x002025"
    )
    starts = [match.start() for match in _COMMIT_HEADER.finditer(text)]
    assert starts == [0, text.index(f"\x00\x00{other}") + 1]


def test_window_reason_names_commits_dates_and_limit():
    reason = truncated_window_reason(
        "output",
        2500,
        "2026-09-01T10:00:00Z",
        "2026-12-18T09:00:00Z",
        commit_limit=10_000,
        max_output_bytes=16 * 1024 * 1024,
    )
    assert reason == (
        "Only the newest 2,500 commit(s) (2026-09-01 to 2026-12-18) were read; the requested "
        "history (up to 10,000 commits) exceeded the 16 MiB Git output limit."
    )
    assert "time limit" in truncated_window_reason(
        "timeout", 0, None, None, commit_limit=10, max_output_bytes=1
    )


def test_git_wrapper_keeps_a_valid_prefix_when_stopped(repos):
    result = _git(repos.origin, "log", "--numstat", timeout=20, max_output_bytes=2048)
    assert result.returncode is None and result.truncated == "output"
    assert result.reason == "Git output exceeded the collection limit."
    assert 0 < len(result.stdout.encode()) <= 2048


@pytest.mark.parametrize("which", ["origin", "partial"])
def test_repository_activity_keeps_the_newest_whole_commits(repos, which):
    root = getattr(repos, which)
    (record,) = collect_repository_activity(root, ["."], max_output_bytes=3000).repositories
    assert record.status == "partial"
    kept, first, last = _window(record.reason)
    assert 1 <= kept < COMMITS and record.commits == kept
    assert last == _day(COMMITS - 1) and first == _day(COMMITS - kept)
    assert record.last_commit_at.startswith(last) and record.first_commit_at.startswith(first)
    assert record.file_change_entries == 3 * kept
    assert (PARTIAL_CLONE_REASON in record.reason) is (which == "partial")
    # Without the cap the same repository is complete.
    full = collect_repository_activity(root, ["."]).repositories[0]
    assert full.commits == COMMITS


def test_repository_activity_without_one_whole_commit_is_unavailable(repos, monkeypatch):
    real = repository_activity._git

    def cut(root, *args, **kwargs):
        result = real(root, *args, **kwargs)
        if "log" not in args:
            return result
        # The first commit record alone is larger than the output limit.
        return _GitResult(None, result.stdout[:20], reason="too much", truncated="output")

    monkeypatch.setattr(repository_activity, "_git", cut)
    (record,) = collect_repository_activity(repos.origin, ["."]).repositories
    assert record.commits is None
    assert record.reason.startswith("No complete commit could be read;")


def test_timeout_keeps_the_commits_written_before_the_limit(repos, monkeypatch):
    real = repository_activity._git

    def slow(root, *args, **kwargs):
        result = real(root, *args, **kwargs)
        if "log" not in args:
            return result
        # Simulate a time limit midway through the fourth commit record.
        cut = [match.start() for match in re.finditer(r"(?m)^\x00", result.stdout)][3] + 5
        return _GitResult(None, result.stdout[:cut], reason="timed out", truncated="timeout")

    monkeypatch.setattr(repository_activity, "_git", slow)
    (record,) = collect_repository_activity(repos.origin, ["."]).repositories
    assert record.commits == 3 and record.status == "partial"
    assert "exceeded the Git command time limit" in record.reason


@pytest.mark.parametrize("which", ["origin", "partial"])
def test_developer_report_keeps_the_newest_whole_commits(repos, monkeypatch, which):
    monkeypatch.setattr(developer_report, "MAX_GIT_OUTPUT_BYTES", 4000)
    report = collect_developer_report(getattr(repos, which), ["."]).report
    (record,) = report["repositories"]
    kept, first, last = _window(record["reason"])
    assert 1 <= kept < COMMITS
    assert record["commits"] == report["totals"]["commits"] == kept
    assert sum(row["commits"] for row in report["developers"]) == kept
    assert record["file_change_entries"] == 3 * kept
    assert (last, first) == (_day(COMMITS - 1), _day(COMMITS - kept))
    if which == "partial":
        assert record["additions"] is None and PARTIAL_CLONE_REASON in record["reason"]
    else:
        assert isinstance(record["additions"], int)


@pytest.mark.parametrize("which", ["origin", "partial"])
def test_delivery_insights_keep_the_newest_whole_commits(repos, monkeypatch, which):
    monkeypatch.setattr(delivery, "MAX_LOG_BYTES", 4000)
    report = collect_delivery_insights(getattr(repos, which), ["."]).report
    (repository,) = report["repositories"]
    assert repository["status"] == "partial"
    kept, first, last = _window(repository["reason"])
    assert 1 <= kept < COMMITS
    assert report["aggregate"]["commits"] == kept
    assert (last, first) == (_day(COMMITS - 1), _day(COMMITS - kept))
