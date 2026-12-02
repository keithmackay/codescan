"""Exercise the real Git protocol as well as incomplete-coverage boundaries."""

import json
import os
import subprocess
from pathlib import Path

import pytest

import codescan.developer_report as activity
from codescan.developer_report import collect_developer_report
from codescan.identity_crypto import developer_id
from codescan.repository_activity import _GitResult


def _git(repo: Path, *args: str, env=None) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout.strip()


def _repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q")
    _git(path, "config", "user.name", "Private Author")
    _git(path, "config", "user.email", "private@example.invalid")
    return path


def _commit(
    repo: Path,
    path: str | None,
    content: str | bytes = "fixture\n",
    *,
    name="Private Author",
    email="private@example.invalid",
    date="2025-01-02T12:00:00+00:00",
) -> str:
    if path is not None:
        destination = repo / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            destination.write_bytes(content)
        else:
            destination.write_text(content)
        _git(repo, "add", "--", path)
    environment = os.environ | {
        "GIT_AUTHOR_NAME": name,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": name,
        "GIT_COMMITTER_EMAIL": email,
        "GIT_AUTHOR_DATE": date,
        "GIT_COMMITTER_DATE": date,
    }
    _git(repo, "commit", "-qm", "Private commit message", "--allow-empty", env=environment)
    return _git(repo, "rev-parse", "HEAD")


def _identifier(collection, email):
    return next(record["id"] for record in collection.decoder_records if record["email"] == email)


def test_nested_shared_author_global_aliases_reconcile_without_public_identity(tmp_path):
    first, second = _repo(tmp_path / "product-a"), _repo(tmp_path / "nested/product-b")
    sha = _commit(first, "src/api/main.py", "private source text\n")
    _commit(first, "src/api/other.py", name="Second Author", email="second@example.invalid")
    _commit(second, "lib/core.js")
    collected = collect_developer_report(
        tmp_path, ["nested/product-b", "product-a"], project_paths=["product-a", "nested/product-b"]
    )
    report = collected.report
    shared = _identifier(collected, "private@example.invalid")
    assert report["status"] == "completed"
    assert report["identity_mode"] == "scan_local"
    assert report["totals"] == {
        "commits": 3,
        "developers": 2,
        "repositories": 2,
        "file_change_entries": 3,
        "additions": 3,
        "deletions": 0,
        "binary_file_entries": 0,
    }
    assert [row["id"] for row in report["developers"]] == ["dev01", "dev02"]
    assert next(row for row in report["developers"] if row["id"] == shared)["repository_count"] == 2
    assert {
        row["repository"]
        for row in report["repository_developers"]
        if row["developer_id"] == shared
    } == {"product-a", "nested/product-b"}
    assert sum(row["commits"] for row in report["timeline"]) == 3
    assert sum(row["commits"] for row in report["repository_developers"]) == 3
    public = json.dumps(report)
    for secret in [
        "Private Author",
        "Second Author",
        "private@example.invalid",
        "second@example.invalid",
        "Private commit message",
        "private source text",
        sha,
        str(tmp_path),
    ]:
        assert secret not in public
        assert secret not in repr(collected)
    assert collected.identity_map == {} and collected.findings == []
    private = next(record for record in collected.decoder_records if record["id"] == shared)
    assert private["repositories"] == ["nested/product-b", "product-a"]
    assert all(
        {"repository", "sha", "author_name", "author_email"} <= record.keys()
        for record in private["sample_commits"]
    )


def test_utc_months_and_inclusive_requested_dates(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, "before.py", date="2025-01-01T00:30:00+01:00")
    _commit(repo, "january.py", date="2025-01-31T23:59:59+00:00")
    _commit(repo, "february.py", date="2025-02-01T00:00:00+00:00")
    report = collect_developer_report(
        tmp_path, ["."], since="2025-01-01", until="2025-01-31"
    ).report
    assert report["totals"]["commits"] == 1
    assert report["timeline"][0]["month"] == "2025-01"
    assert report["first_commit_at"] == report["last_commit_at"] == "2025-01-31T23:59:59Z"
    assert report["since"] == "2025-01-01" and report["until"] == "2025-01-31"


def test_date_window_traverses_backdated_ancestors(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, "oldest.py", date="2025-01-15T12:00:00Z")
    _commit(repo, "backdated.py", date="2025-01-01T12:00:00Z")
    _commit(repo, "latest.py", date="2025-01-20T12:00:00Z")
    report = collect_developer_report(tmp_path, ["."], since="2025-01-10").report
    assert report["status"] == "completed"
    assert report["totals"]["commits"] == 2
    assert report["first_commit_at"] == "2025-01-15T12:00:00Z"


def test_exact_alias_mapping_only_and_seeded_legacy_identity_contract(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, "first.py", name="Alias One", email="one@example.invalid")
    _commit(
        repo,
        "second.py",
        name="Alias Two",
        email="two@example.invalid",
        date="2026-02-01T00:00:00Z",
    )
    _commit(repo, "third.py", name="Same Email Different Name", email="one@example.invalid")
    mapping = {
        ("alias one", "one@example.invalid"): ("Canonical Private", "canonical@example.invalid"),
        ("alias two", "two@example.invalid"): ("Canonical Private", "canonical@example.invalid"),
    }
    collection = collect_developer_report(
        tmp_path, ["."], seed="private test seed", identity_mapping=mapping
    )
    assert collection.report["identity_mode"] == "seeded"
    assert collection.report["totals"]["developers"] == 2
    stable = developer_id("Canonical Private", "canonical@example.invalid", "private test seed")
    private = collection.identity_map[stable]
    assert private["commits"] == private["files_changed"] == 2
    assert json.loads(private["activity_by_year"]) == {
        "2025": {"commits": 1, "files_changed": 1},
        "2026": {"commits": 1, "files_changed": 1},
    }
    assert len(json.loads(private["aliases"])) == 2
    public = json.dumps(collection.report)
    assert "Canonical Private" not in public and "one@example.invalid" not in public
    assert stable not in public
    assert (
        stable in collection.findings[0].evidence[0].detail
        or stable in collection.findings[0].evidence[1].detail
    )
    assert all("by year" in row.detail for row in collection.findings[0].evidence)
    repeated = collect_developer_report(
        tmp_path, ["."], seed="private test seed", identity_mapping=mapping
    )
    # Measurement ordering and seeded identities are reproducible. Collection
    # timestamps are separate run metadata and deliberately change on each run.
    assert {key: value for key, value in repeated.report.items() if key != "collected_at"} == {
        key: value for key, value in collection.report.items() if key != "collected_at"
    }
    assert repeated.report["collected_at"].endswith("Z")
    assert collection.report["collected_at"].endswith("Z")


def test_rename_binary_and_root_area_counts(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, "old/name.py", "one\ntwo\n")
    (repo / "new/location").mkdir(parents=True)
    _git(repo, "mv", "old/name.py", "new/location/name.py")
    _commit(repo, None)
    _commit(repo, "image.bin", b"\x00\x01\x02")
    report = collect_developer_report(tmp_path, ["."]).report
    assert report["status"] == "completed"
    assert report["totals"]["commits"] == report["totals"]["file_change_entries"] == 3
    assert report["totals"]["additions"] == 2
    assert report["totals"]["binary_file_entries"] == 1
    areas = {row["area"]: row for row in report["areas"]}
    assert areas["new/location"]["commits"] == 1
    assert areas["new/location"]["file_change_entries"] == 1
    assert areas["(root files)"]["binary_file_entries"] == 1


@pytest.mark.skipif(os.name == "nt", reason="Windows forbids control characters in file names")
def test_control_characters_in_nul_rename_do_not_break_later_commit_or_leak_paths(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, "old.py")
    hostile = "new\tname\n.py"
    _git(repo, "mv", "old.py", hostile)
    _commit(repo, None)
    _commit(repo, "normal/next.py")
    report = collect_developer_report(tmp_path, ["."]).report
    assert report["status"] == "partial"
    assert report["totals"]["commits"] == report["totals"]["file_change_entries"] == 3
    assert hostile not in json.dumps(report)
    assert len(report["timeline"]) == 1 and report["timeline"][0]["commits"] == 3
    assert {row["area"] for row in report["areas"]} == {"(root files)", "normal"}


def test_nul_rename_protocol_with_control_characters_is_safe_on_every_platform(
    tmp_path, monkeypatch
):
    repo = _repo(tmp_path)
    _commit(repo, "real.py")
    original_git = activity._git
    timestamp = "2025-01-02T12:00:00Z"
    hostile = "new\tname\n.py"

    def header(digit):
        return f"\0{digit * 40}\0Private Author\0private@example.invalid\0{timestamp}\0\0\n"

    output = (
        header("a")
        + "1\t0\told.py\0"
        + header("b")
        + f"0\t0\t\0old.py\0{hostile}\0"
        + header("c")
        + "1\t0\tnormal/next.py\0"
    )

    def run(root, *args, **kwargs):
        return _GitResult(0, output) if "log" in args else original_git(root, *args, **kwargs)

    monkeypatch.setattr(activity, "_git", run)
    report = collect_developer_report(tmp_path, ["."]).report
    assert report["status"] == "partial"
    assert report["totals"]["commits"] == report["totals"]["file_change_entries"] == 3
    assert report["totals"]["additions"] == 2
    assert hostile not in json.dumps(report)
    assert "private@example.invalid" not in json.dumps(report)
    assert report["timeline"][0]["commits"] == 3
    assert {row["area"] for row in report["areas"]} == {"(root files)", "normal"}


def test_merge_counts_once_but_never_credits_merged_file_diffs_again(tmp_path):
    repo = _repo(tmp_path)
    _commit(repo, "base.py")
    main = _git(repo, "branch", "--show-current")
    _git(repo, "checkout", "-qb", "feature")
    _commit(repo, "feature/work.py", name="Feature Private", email="feature@example.invalid")
    _git(repo, "checkout", "-q", main)
    _commit(repo, "main/work.py")
    environment = os.environ | {
        "GIT_AUTHOR_DATE": "2025-02-01T00:00:00Z",
        "GIT_COMMITTER_DATE": "2025-02-01T00:00:00Z",
    }
    _git(repo, "merge", "--no-ff", "-qm", "merge", "feature", env=environment)
    report = collect_developer_report(tmp_path, ["."]).report
    assert report["totals"]["commits"] == 4
    assert report["totals"]["file_change_entries"] == 3
    assert sum(row["commits"] for row in report["areas"]) == 3


def test_deepest_project_areas_and_excludes_do_not_remove_commits(tmp_path):
    repo = _repo(tmp_path / "product")
    _commit(repo, "frontend/src/api/deep/one.ts")
    _commit(repo, "frontend/src/api/deep/two.ts")
    _commit(repo, "frontend/package.json")
    _commit(repo, "excluded/secret.py")
    _commit(repo, "private/config.yaml")
    report = collect_developer_report(
        tmp_path,
        ["product"],
        project_paths=["product", "product/frontend"],
        excludes=["**/excluded/**"],
        exclude_paths=[repo / "private"],
    ).report
    assert report["totals"]["commits"] == 5
    assert report["totals"]["file_change_entries"] == 3
    assert {row["area"] for row in report["areas"]} == {
        "product/frontend/src/api",
        "product/frontend/(root files)",
    }
    assert next(row for row in report["areas"] if row["area"].endswith("src/api"))["commits"] == 2
    assert "secret.py" not in json.dumps(report)


def test_one_commit_touching_two_files_in_area_counts_once_and_areas_overlap(tmp_path):
    repo = _repo(tmp_path)
    for name in ["first/a.py", "first/b.py", "second/c.py"]:
        path = repo / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("x\n")
    _git(repo, "add", ".")
    _commit(repo, None)
    report = collect_developer_report(tmp_path, ["."]).report
    assert report["totals"]["commits"] == 1
    assert report["totals"]["file_change_entries"] == 3
    assert [row["commits"] for row in report["areas"]] == [1, 1]
    assert sum(row["file_change_entries"] for row in report["areas"]) == 3


def test_empty_missing_and_duplicate_exact_repositories_are_honest(tmp_path):
    _repo(tmp_path / "empty")
    (tmp_path / "empty/subfolder").mkdir()
    measured = collect_developer_report(tmp_path, ["empty", "empty", "empty/subfolder"])
    assert measured.report["status"] == "partial"
    assert measured.report["totals"]["commits"] == 0
    assert len(measured.report["repositories"]) == 2
    assert measured.report["repositories"][0]["status"] == "completed"
    assert measured.report["repositories"][1]["status"] == "skipped"
    absent = collect_developer_report(tmp_path, [])
    assert absent.report["status"] == "skipped" and absent.report["totals"]["commits"] is None
    outside = collect_developer_report(tmp_path, ["../outside", "/private/absolute"])
    assert outside.report["status"] == "skipped"
    assert "/private/absolute" not in json.dumps(outside.report)


def test_shallow_history_and_commit_cap_are_explicitly_partial(tmp_path, monkeypatch):
    origin = _repo(tmp_path / "origin")
    _commit(origin, "one.py")
    _commit(origin, "two.py")
    subprocess.run(
        ["git", "clone", "-q", "--depth=1", origin.as_uri(), str(tmp_path / "shallow")], check=True
    )
    shallow = collect_developer_report(tmp_path, ["shallow"]).report
    assert shallow["status"] == "partial"
    assert shallow["repositories"][0]["shallow"] is True
    monkeypatch.setattr(activity, "HISTORY_COMMIT_LIMIT", 1)
    capped = collect_developer_report(tmp_path, ["origin"]).report
    assert capped["status"] == "partial" and capped["totals"]["commits"] == 1
    assert capped["repositories"][0]["commit_limit_reached"] is True


def test_failed_bounded_git_has_no_identity_or_stderr_leak(tmp_path, monkeypatch):
    _repo(tmp_path)
    monkeypatch.setattr(
        activity,
        "_git",
        lambda *args, **kwargs: _GitResult(None, reason="Git history collection timed out."),
    )
    result = collect_developer_report(tmp_path, ["."])
    assert result.report["status"] == "partial"
    assert result.report["totals"]["commits"] is None
    assert result.report["developers"] == [] and result.decoder_records == []
    assert result.report["repositories"][0]["reason"] == "Git history collection timed out."


def test_area_growth_cap_preserves_totals_and_marks_partial(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _commit(repo, "one/a.py")
    _commit(repo, "two/b.py")
    monkeypatch.setattr(activity, "MAX_AREA_RECORDS", 1)
    report = collect_developer_report(tmp_path, ["."]).report
    assert report["status"] == "partial"
    assert report["totals"]["commits"] == report["totals"]["file_change_entries"] == 2
    assert len(report["areas"]) == 1
    assert "area-breakdown" in report["repositories"][0]["reason"]


def test_other_breakdown_caps_remain_partial_with_explicit_reasons(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _commit(repo, "one.py")
    _commit(
        repo,
        "two.py",
        name="Second Private",
        email="second@example.invalid",
        date="2025-02-02T00:00:00Z",
    )
    monkeypatch.setattr(activity, "MAX_TIMELINE_RECORDS", 1)
    monkeypatch.setattr(activity, "MAX_REPOSITORY_DEVELOPER_RECORDS", 1)
    report = collect_developer_report(tmp_path, ["."]).report
    assert report["totals"]["commits"] == 2
    assert report["status"] == "partial"
    assert len(report["timeline"]) == len(report["repository_developers"]) == 1
    assert "monthly timeline limit" in report["repositories"][0]["reason"]
    assert "repository/developer detail limit" in report["repositories"][0]["reason"]
    monkeypatch.setattr(activity, "MAX_DEVELOPERS", 1)
    limited = collect_developer_report(tmp_path, ["."]).report
    assert limited["totals"]["commits"] == limited["totals"]["developers"] == 1
    assert "developer-account collection limit" in limited["repositories"][0]["reason"]


def test_malformed_history_resynchronizes_without_false_author_attribution(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _commit(repo, "real.py")
    actual = activity._git

    def header(sha, name, email, timestamp):
        return f"\0{sha}\0{name}\0{email}\0{timestamp}\0\0\n"

    output = "".join(
        [
            header("a" * 40, "Private A", "a@example.invalid", "2025-01-01T00:00:00Z"),
            "1\t0\tfirst/a.py\0",
            header("not-a-commit-sha", "Private B", "b@example.invalid", "2025-01-01T00:00:00Z"),
            "9\t0\twrong/b.py\0",
            header("b" * 40, "Private C", "c@example.invalid", "not-a-date"),
            "9\t0\twrong/c.py\0",
            header("c" * 40, "Private D", "d@example.invalid", "2025-02-01T00:00:00Z"),
            "2\t0\tlast/d.py\0",
        ]
    )

    def run(root, *args, **kwargs):
        return _GitResult(0, output) if "log" in args else actual(root, *args, **kwargs)

    monkeypatch.setattr(activity, "_git", run)
    report = collect_developer_report(tmp_path, ["."]).report
    assert report["status"] == "partial"
    assert report["totals"]["commits"] == 2
    assert report["totals"]["file_change_entries"] == 2
    assert report["totals"]["additions"] == 3
    assert {row["area"] for row in report["areas"]} == {"first", "last"}
    assert "example.invalid" not in json.dumps(report)


def test_collection_deadline_and_repository_limit_do_not_report_zero_activity(
    tmp_path, monkeypatch
):
    first = _repo(tmp_path / "first")
    second = _repo(tmp_path / "second")
    _commit(first, "a.py")
    _commit(second, "b.py")
    monkeypatch.setattr(activity, "MAX_REPOSITORIES", 1)
    capped = collect_developer_report(tmp_path, ["first", "second"]).report
    assert capped["status"] == "partial" and capped["totals"]["commits"] == 1
    assert capped["repositories"][1]["commits"] is None
    monkeypatch.setattr(activity, "TOTAL_TIMEOUT_SECONDS", 0)
    timed = collect_developer_report(tmp_path, ["first"]).report
    assert timed["status"] == "partial" and timed["totals"]["commits"] is None


def test_nested_repository_root_files_remain_root_group_below_parent_project(tmp_path):
    repo = _repo(tmp_path / "parent/nested-repository")
    _commit(repo, "root.py")
    report = collect_developer_report(
        tmp_path, ["parent/nested-repository"], project_paths=[".", "parent"]
    ).report
    assert report["areas"][0]["area"] == "parent/nested-repository/(root files)"


def test_identity_detail_limits_cannot_grow_private_decoder_without_bound(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _commit(repo, "one.py", name="Private Alias One", email="one@example.invalid")
    _commit(repo, "two.py", name="Private Alias Two", email="two@example.invalid")
    mapping = {
        ("private alias one", "one@example.invalid"): ("Canonical", "canonical@example.invalid"),
        ("private alias two", "two@example.invalid"): ("Canonical", "canonical@example.invalid"),
    }
    monkeypatch.setattr(activity, "MAX_AUTHOR_ALIASES", 1)
    limited = collect_developer_report(tmp_path, ["."], identity_mapping=mapping)
    assert limited.report["totals"]["commits"] == 2
    assert limited.report["status"] == "partial"
    assert len(limited.decoder_records[0]["aliases"]) == 1
    assert "private author-alias detail limit" in limited.report["repositories"][0]["reason"]
    monkeypatch.setattr(activity, "MAX_IDENTITY_FIELD_LENGTH", 5)
    omitted = collect_developer_report(tmp_path, ["."])
    assert omitted.report["status"] == "partial" and omitted.report["totals"]["commits"] == 0
    assert omitted.decoder_records == []
    assert "identity-field size limit" in omitted.report["repositories"][0]["reason"]


@pytest.mark.parametrize(
    "since,until", [("2025-02-30", None), ("yesterday", None), ("2026-01-01", "2025-12-31")]
)
def test_invalid_windows_rejected_before_git(tmp_path, since, until):
    with pytest.raises(ValueError):
        collect_developer_report(tmp_path, ["."], since=since, until=until)
