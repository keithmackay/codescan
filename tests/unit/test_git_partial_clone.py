"""Partial clones keep commits, authors and paths measurable; line counts stay unavailable.

The fixtures are real repositories: an origin with several commits and a blobless
clone of it over ``file://``. Nothing here touches the network.
"""

import json
import os
import subprocess
from html import escape
from pathlib import Path
from types import SimpleNamespace

import pytest

from codespyglass import repository_activity
from codespyglass.analyzers.git_history import analyze_git_history
from codespyglass.developer_report import collect_developer_report
from codespyglass.git_partial_clone import (
    PARTIAL_CLONE_REASON,
    RAW_CHANGE_ARGS,
    UNREADABLE_HISTORY_REASON,
    failure_category,
    is_partial_clone,
    parse_raw_line,
    raw_change_status,
    raw_fallback_args,
    unreadable_reason,
)
from codespyglass.insights.delivery import collect_delivery_insights
from codespyglass.renderers.developer_activity import render_developer_activity
from codespyglass.repository_activity import _git, _GitResult, collect_repository_activity

OID_A = "a" * 40
OID_B = "b" * 40


def _run(
    repo: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def _commit(repo: Path, files: dict[str, str], *, author: str, date: str, remove=()) -> None:
    for path in remove:
        assert _run(repo, "rm", "-q", "--", path).returncode == 0
    for path, content in files.items():
        destination = repo / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content)
        assert _run(repo, "add", "--", path).returncode == 0
    environment = os.environ | {
        "GIT_AUTHOR_NAME": author,
        "GIT_AUTHOR_EMAIL": f"{author.lower()}@example.invalid",
        "GIT_COMMITTER_NAME": author,
        "GIT_COMMITTER_EMAIL": f"{author.lower()}@example.invalid",
        "GIT_AUTHOR_DATE": date,
        "GIT_COMMITTER_DATE": date,
    }
    assert _run(repo, "commit", "-qm", "feat: change", env=environment).returncode == 0


@pytest.fixture(scope="module")
def clones(tmp_path_factory) -> SimpleNamespace:
    base = tmp_path_factory.mktemp("partial-clone")
    origin = base / "origin"
    origin.mkdir()
    assert _run(origin, "init", "-q").returncode == 0
    assert _run(origin, "config", "uploadpack.allowFilter", "true").returncode == 0
    _commit(
        origin,
        {"src/app.py": "a\n", "docs/readme.md": "hello\n"},
        author="Alice",
        date="2025-01-02T12:00:00+00:00",
    )
    _commit(origin, {"src/app.py": "a\nb\n"}, author="Bob", date="2025-02-03T12:00:00+00:00")
    _commit(
        origin,
        {"src/app.py": "a\nb\nc\n", "docs/guide.md": "hello\n"},
        remove=("docs/readme.md",),
        author="Alice",
        date="2025-03-04T12:00:00+00:00",
    )
    _commit(origin, {"tests/test_app.py": "ok\n"}, author="Bob", date="2025-04-05T12:00:00+00:00")
    partial = base / "partial"
    cloned = subprocess.run(
        [
            "git",
            "clone",
            "-q",
            "--filter=blob:none",
            "--no-local",
            origin.resolve().as_uri(),
            str(partial),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert cloned.returncode == 0, cloned.stderr
    # The fixture is only meaningful if numstat really needs absent blobs.
    numstat = _run(partial, "log", "--numstat", env=os.environ | {"GIT_NO_LAZY_FETCH": "1"})
    assert numstat.returncode != 0
    return SimpleNamespace(origin=origin.resolve(), partial=partial.resolve())


# Raw records per commit with --no-renames: 2 + 1 + 3 (delete, add, modify) + 1.
RAW_FILE_ENTRIES = 7


def test_raw_record_parsing_accepts_only_well_formed_tree_changes():
    meta = f":100644 100644 {OID_A} {OID_B} M"
    assert raw_change_status(meta) == "M"
    assert raw_change_status(f":000000 100644 {'0' * 64} {'c' * 64} A") == "A"
    assert parse_raw_line(meta + "\tsrc/app.py") == ("M", "src/app.py")
    assert parse_raw_line(meta + "\t") is None
    assert parse_raw_line(meta) is None
    assert parse_raw_line("3\t1\tsrc/app.py") is None
    # Rename/copy records carry a score and two paths; --no-renames never emits them.
    assert raw_change_status(f":100644 100644 {OID_A} {OID_B} R100") is None
    assert raw_change_status(f":100644 100644 {OID_A[:7]} {OID_B[:7]} M") is None


def test_raw_fallback_args_replace_content_diff_options_and_keep_the_window():
    args = (
        "-c",
        "log.mailmap=false",
        "log",
        "--since=2025-01-01T00:00:00Z",
        "--max-count=10",
        "--format=%H",
        "--numstat",
        "-z",
        "--find-renames",
        "-l1000",
        "--diff-merges=off",
    )
    assert raw_fallback_args(args) == [
        "-c",
        "log.mailmap=false",
        "log",
        "--since=2025-01-01T00:00:00Z",
        "--max-count=10",
        "--format=%H",
        *RAW_CHANGE_ARGS,
        "-z",
        "--diff-merges=off",
    ]
    assert raw_fallback_args(["log", "--no-renames", "--numstat", "--summary", "-n", "5"]) == [
        "log",
        *RAW_CHANGE_ARGS,
        "-n",
        "5",
    ]


def test_partial_clone_detection_reads_only_local_configuration():
    def runner(responses):
        calls = []

        def run(*args):
            calls.append(args)
            return responses.get(args[-1], _GitResult(1))

        return run, calls

    run, calls = runner({"extensions.partialClone": _GitResult(0, "origin\n")})
    assert is_partial_clone(run)
    assert all(call[0] == "config" for call in calls)
    run, _ = runner(
        {
            r"^remote\..*\.promisor$": _GitResult(
                0, "remote.mirror.promisor false\nremote.origin.promisor true\n"
            )
        }
    )
    assert is_partial_clone(run)
    run, _ = runner({r"^remote\..*\.promisor$": _GitResult(0, "remote.origin.promisor false\n")})
    assert not is_partial_clone(run)
    run, _ = runner({})
    assert not is_partial_clone(run)


def test_real_partial_and_full_clones_are_distinguished(clones):
    def runner(root):
        return lambda *args: _git(root, *args, timeout=20, max_output_bytes=1 << 20)

    assert is_partial_clone(runner(clones.partial))
    assert not is_partial_clone(runner(clones.origin))


def test_failure_categories_are_fixed_text_without_paths():
    secret_path = "/home/private-user/client-repo"
    missing = f"fatal: could not fetch {OID_A} from promisor remote at {secret_path}"
    assert failure_category(missing, 128) == "Git reported missing or unreadable objects"
    ownership = f"fatal: detected dubious ownership in repository at '{secret_path}'"
    assert failure_category(ownership, 128) == "Git refused the repository's ownership"
    assert failure_category("something new", 3) == "Git exited with status 3"
    assert failure_category(missing, 0) is None
    assert failure_category(missing, None) is None
    for stderr in (missing, ownership):
        assert secret_path not in unreadable_reason(failure_category(stderr, 128))
    assert unreadable_reason(None) == UNREADABLE_HISTORY_REASON
    assert unreadable_reason("Git exited with status 3") == (
        "The selected local Git history could not be read (Git exited with status 3)."
    )


def test_git_wrapper_reports_a_sanitized_category_for_real_failures(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    plain = tmp_path / "plain"
    plain.mkdir()
    result = _git(plain, "log", timeout=20, max_output_bytes=1 << 20)
    assert result.returncode not in (0, None)
    assert result.category == "Git did not recognize the repository"
    assert str(tmp_path) not in result.category


def test_repository_activity_measures_commits_and_paths_on_a_partial_clone(clones):
    report = collect_repository_activity(clones.partial, ["."])
    (record,) = report.repositories
    assert record.status == "partial"
    assert record.reason is not None and PARTIAL_CLONE_REASON in record.reason
    assert record.commits == 4
    assert record.author_accounts == 2
    assert record.file_change_entries == RAW_FILE_ENTRIES
    assert [row.year for row in record.years] == [2025]
    full = collect_repository_activity(clones.origin, ["."]).repositories[0]
    assert full.status == "completed" and full.commits == 4


def test_non_partial_numstat_failure_keeps_a_categorized_unreadable_reason(clones, monkeypatch):
    real = repository_activity._git

    def failing(root, *args, **kwargs):
        if "--numstat" in args:
            return _GitResult(128, category="Git reported corrupt objects")
        if args[:1] == ("config",):
            return _GitResult(1)
        return real(root, *args, **kwargs)

    monkeypatch.setattr(repository_activity, "_git", failing)
    (record,) = collect_repository_activity(clones.origin, ["."]).repositories
    assert record.commits is None
    assert record.reason == (
        "The selected local Git history could not be read (Git reported corrupt objects)."
    )


def test_developer_report_keeps_authors_and_marks_line_counts_unavailable(clones):
    collected = collect_developer_report(clones.partial, ["."], seed="fixture-seed")
    report = collected.report
    (record,) = report["repositories"]
    assert record["status"] == "partial" and report["status"] == "partial"
    assert record["reason"].startswith(PARTIAL_CLONE_REASON)
    assert record["commits"] == 4
    assert record["file_change_entries"] == RAW_FILE_ENTRIES
    assert record["additions"] is None and record["deletions"] is None
    assert record["line_unmeasured_file_entries"] == RAW_FILE_ENTRIES
    totals = report["totals"]
    assert totals["commits"] == 4 and totals["developers"] == 2
    assert totals["additions"] is None and totals["deletions"] is None
    assert totals["binary_file_entries"] == 0
    rows = [
        *report["developers"],
        *report["repository_developers"],
        *report["areas"],
        *report["language_activity"],
        *(month for row in report["language_activity"] for month in row["monthly_changes"]),
    ]
    assert rows and all(row["additions"] is None and row["deletions"] is None for row in rows)
    assert sorted(row["commits"] for row in report["developers"]) == [2, 2]
    coverage = report["language_activity_coverage"]
    assert coverage["line_unmeasured_file_entries"] == RAW_FILE_ENTRIES
    assert coverage["omitted_additions"] == 0  # nothing omitted by the row limit
    # Private outputs never turn unavailable line counts into zero either.
    assert all("additions" not in row for row in collected.identity_map.values())
    assert all(
        "line counts unavailable" in item.detail
        for finding in collected.findings
        for item in finding.evidence
    )
    json.dumps(report)


def test_full_clone_developer_report_shape_is_unchanged(clones):
    report = collect_developer_report(clones.origin, ["."]).report
    assert report["status"] == "completed"
    assert report["totals"]["additions"] == 5
    assert "line_unmeasured_file_entries" not in report["totals"]
    assert "line_unmeasured_file_entries" not in report["repositories"][0]
    assert "line_unmeasured_file_entries" not in report["language_activity_coverage"]


def test_developer_report_renders_unavailable_lines_as_not_measured(clones):
    report = collect_developer_report(clones.partial, ["."]).report
    rendered = render_developer_activity(report, escape=lambda value: escape(str(value)))
    roster = rendered.split("<caption>Contributor roster</caption>", 1)[1].split("</table>", 1)[0]
    rows = roster.split("<tbody>", 1)[1].split("</tr>")[:-1]
    assert len(rows) == 2
    for row in rows:
        # Observed commits, repositories and file touches stay measured; lines do not.
        assert "<td>Not measured</td>\n<td>Not measured</td>" in row
        assert "<td>0k</td>" not in row
    assert escape("Run `git fetch --refetch`") in rendered


def test_delivery_insights_use_paths_but_never_zero_line_measures(clones):
    collection = collect_delivery_insights(
        clones.partial, ["."], ["src/app.py", "tests/test_app.py"]
    )
    report = collection.report
    (repository,) = report["repositories"]
    assert repository["status"] == "partial" and report["status"] == "partial"
    assert repository["reason"].startswith(PARTIAL_CLONE_REASON)
    aggregate = report["aggregate"]
    assert aggregate["commits"] == 4
    assert aggregate["people"]["all_time"]["author_accounts"] == 2
    assert aggregate["people"]["inactive_author_line_share"] is None
    assert aggregate["test_discipline"]["source_commits"] == 3
    size = aggregate["commit_size"]
    assert size["median_files"] is not None
    assert size["median_lines"] is None and size["p90_lines"] is None
    assert size["over_500_lines_share"] is None
    assert size["line_counts"] == "unavailable"
    assert size["commits_without_line_counts"] == 4
    work_mix = report["work_mix_estimate"]["aggregate"]
    assert work_mix["status"] == "unavailable"
    assert work_mix["reason"] == PARTIAL_CLONE_REASON
    assert work_mix["commits_without_line_counts"] == 4
    assert collection.file_stats["src/app.py"].commits == 3


def test_full_clone_delivery_insights_keep_line_measures(clones):
    report = collect_delivery_insights(clones.origin, ["."], ["src/app.py"]).report
    assert report["status"] == "completed"
    size = report["aggregate"]["commit_size"]
    assert size["median_lines"] is not None and "line_counts" not in size
    assert report["work_mix_estimate"]["aggregate"]["status"] == "completed"


def test_git_history_analyzer_reads_partial_clone_without_fetching(clones):
    findings, status = analyze_git_history(clones.partial)
    assert status == "partial"
    (concentration,) = [item for item in findings if item.id == "GIT-CONCENTRATION-001"]
    assert PARTIAL_CLONE_REASON in concentration.limitations
    years = [item.detail for item in concentration.evidence if item.kind == "git_activity_by_year"]
    expected = (
        f"2025: 4 commit(s), {RAW_FILE_ENTRIES} raw file-change entry/entries, "
        "2 author account(s), top account share 50%"
    )
    assert years == [expected]
