"""Rule-based work mix: commit types, purpose roll-up, filters and the report section."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import pytest

from codespyglass.cli import build_parser
from codespyglass.insights import work_estimate as we
from codespyglass.insights.delivery import collect_delivery_insights
from codespyglass.insights.work_estimate import (
    LOCKFILE_TYPE,
    OTHER_TYPES,
    PURPOSES,
    TOOL_GENERATED_TYPES,
    VENDORED_TYPE,
    FileChange,
    build_work_estimate,
    classify_commit,
    classify_rows,
    compute,
    default_included,
    file_purpose,
)
from codespyglass.renderers.brief import render_brief
from codespyglass.renderers.work_estimate import (
    ESTIMATE_JS,
    basis_line,
    chart,
    headline,
    key_rows,
    render_work_estimate,
    script_data,
    status,
    work_estimate_markdown,
)

NOW = datetime(2026, 6, 1, tzinfo=UTC)
DAY = 86400


@dataclass
class Commit:
    sha: str
    subject: str
    numstat: list[tuple[str, int | None, int | None]]
    created: set[str] = field(default_factory=set)
    parents: tuple[str, ...] = ("p",)
    committed: int = 1_700_000_000


@dataclass
class Repo:
    path: str
    commits: list[Commit]
    reviewed: dict[str, str] = field(default_factory=dict)
    reviewed_status: str = "none"


def _type(subject: str, *paths: str, created: bool = False) -> tuple[str, str]:
    changes = [FileChange(path, 3, 1, created) for path in paths]
    classes = [we._file_info(path, {})[0] for path in paths]
    return classify_commit(subject, changes, classes)


@pytest.mark.parametrize(
    ("subject", "paths", "created", "expected"),
    [
        ('Revert "feat: add billing"', ["app/billing.py"], False, ("revert", "convention")),
        ("feat(api): add search", ["README.md"], False, ("feature", "convention")),
        ("fix: handle empty input", ["tests/test_x.py"], False, ("fix", "convention")),
        ("ci: cache uv", ["app/x.py"], False, ("chore", "convention")),
        ("perf: faster load", ["app/x.py"], False, ("refactor", "convention")),
        ("Polish things", ["tests/test_x.py", "src/foo.spec.ts"], False, ("test", "files")),
        ("Polish things", ["README.md", "docs/guide/a.png"], False, ("docs", "files")),
        ("Polish things", ["docs/specs/design.md"], False, ("docs", "files")),
        ("Polish things", ["uv.lock", "pyproject.toml"], False, ("chore", "files")),
        ("Polish things", [".github/workflows/ci.yml", "Makefile"], False, ("chore", "files")),
        ("Polish things", ["deploy-pipeline.yml"], False, ("chore", "files")),
        ("Polish things", ["vendor/lib/a.c", "node_modules/x/i.js"], False, ("chore", "files")),
        ("Fixing GUIDs", ["app/settings.json"], True, ("fix", "keyword")),
        ("Remove unused tests", ["app/x.py", "tests/t.py"], False, ("refactor", "keyword")),
        ("TASK-12: rename the router", ["app/x.py"], False, ("refactor", "keyword")),
        ("cache: Add a TTL", ["app/x.py"], False, ("feature", "keyword")),
        ("Update X to fix a crash", ["app/x.py"], False, ("fix", "keyword")),
        ("Updated libraries as per the docs", ["app/x.py"], False, ("chore", "keyword")),
        ("Updated income statement rows", ["app/x.py"], False, ("feature", "keyword")),
        ("Portfolio cube on ETFs", ["app/new.py", "app/b.py"], True, ("feature", "files")),
        ("Portfolio cube on ETFs", ["app/x.py"], False, ("other", "unclassified")),
    ],
)
def test_commit_type_precedence(subject, paths, created, expected):
    assert _type(subject, *paths, created=created) == expected


def test_file_classes_and_types():
    cache: dict[str, tuple[str, str]] = {}
    assert we._file_info("vendor/aws/x.rs", cache) == ("generated", VENDORED_TYPE)
    assert we._file_info("web/package-lock.json", cache) == ("dependency", LOCKFILE_TYPE)
    assert we._file_info("tests/test_app.py", cache) == ("test", "Python")
    assert we._file_info("docs/a.md", cache) == ("docs", "Markdown")
    assert we._file_info("src/app.py", cache) == ("product", "Python")
    assert we._file_info("src\\Win.cs", cache)[0] == "product"


@pytest.mark.parametrize(
    ("file_class", "kind", "change", "reviewed", "basis", "expected"),
    [
        ("test", "feature", FileChange("t", 5, 0), None, "convention", "tests"),
        ("docs", "fix", FileChange("d", 5, 0), None, "convention", "docs"),
        ("build", "feature", FileChange("b", 5, 0), None, "convention", "chores"),
        ("product", "fix", FileChange("a", 5, 0), None, "convention", "ktlo"),
        ("product", "revert", FileChange("a", 0, 5), None, "convention", "ktlo"),
        ("product", "refactor", FileChange("a", 5, 0), None, "convention", "maintenance"),
        ("product", "feature", FileChange("a", 9, 1), None, "convention", "innovation"),
        ("product", "feature", FileChange("a", 4, 4), None, "convention", "maintenance"),
        ("product", "feature", FileChange("a", 4, 4, True), None, "convention", "innovation"),
        ("product", "feature", FileChange("a", None, None), None, "convention", "innovation"),
        ("product", "other", FileChange("a", 9, 0, True), None, "unclassified", "innovation"),
        ("product", "other", FileChange("a", 1, 9), None, "unclassified", "maintenance"),
        ("product", "other", FileChange("a", 9, 1), None, "unclassified", "unclassified"),
        ("product", "docs", FileChange("a", 9, 1), None, "convention", "docs"),
        ("product", "docs", FileChange("a", 9, 1), None, "keyword", "unclassified"),
        ("product", "fix", FileChange("a", 9, 1), "innovation", "convention", "innovation"),
        ("test", "fix", FileChange("t", 9, 1), "innovation", "convention", "tests"),
    ],
)
def test_purpose_rules(file_class, kind, change, reviewed, basis, expected):
    assert file_purpose(file_class, kind, change, reviewed, basis) == expected


def _repo_commits() -> list[Commit]:
    base = 1_700_000_000
    return [
        Commit(
            "a1",
            "feat: add api",
            [("src/api.py", 100, 0), ("tests/test_api.py", 40, 0)],
            {"src/api.py"},
            committed=base,
        ),
        Commit("a2", "fix: bad input", [("src/api.py", 3, 2)], committed=base + DAY),
        Commit("a3", "Polish", [("README.md", 10, 2)], committed=base + 2 * DAY),
        Commit("a4", "Merge branch", [], parents=("p", "q"), committed=base + 3 * DAY),
        Commit("a5", "Empty", [], committed=base + 4 * DAY),
        Commit("a6", "Rewrite the parser", [("src/parse.py", 20, 80)], committed=base + 5 * DAY),
        Commit(
            "a7",
            "chore: bump",
            [("uv.lock", 300, 280), ("web/site.html", 5, 0)],
            committed=base + 6 * DAY,
        ),
    ]


def test_rows_exclude_merges_and_empty_and_record_basis():
    rows, merges, empty = classify_rows(_repo_commits(), {}, {})
    assert merges == {"a4"} and empty == {"a5"}
    assert [(row.kind, row.basis, row.purpose) for row in rows] == [
        ("feature", "convention", "innovation"),
        ("fix", "convention", "ktlo"),
        ("docs", "files", "docs"),
        ("other", "unclassified", "maintenance"),
        ("chore", "convention", "chores"),
    ]


def test_matrix_totals_reconcile_with_key_and_commit_rule():
    block = build_work_estimate([Repo(".", _repo_commits())])
    entry = block["aggregate"]
    assert entry["commits_analysed"] == 5
    assert entry["merge_commits_excluded"] == 1 and entry["empty_commits_excluded"] == 1
    every = set(range(len(entry["file_types"])))
    now = compute(entry, every)
    assert now["total_lines"] == sum(item["lines"] for item in entry["file_types"]) == 842
    assert now["lines"]["innovation"] == 100 and now["lines"]["tests"] == 40
    assert now["lines"]["ktlo"] == 5 and now["lines"]["maintenance"] == 100
    assert now["lines"]["chores"] == 585 and now["lines"]["docs"] == 12
    assert now["total_commits"] == 5 == sum(now["basis"].values())
    assert now["basis"] == {"convention": 3, "files": 1, "keyword": 0, "unclassified": 1}
    # A commit counts while at least one of its file types is included.
    names = [item["name"] for item in entry["file_types"]]
    no_lock = every - {names.index(LOCKFILE_TYPE)}
    filtered = compute(entry, no_lock)
    assert filtered["lines"]["chores"] == 5 and filtered["types"]["chore"] == 1
    only_lock = {names.index(LOCKFILE_TYPE)}
    assert compute(entry, only_lock)["total_commits"] == 1
    assert compute(entry, set())["total_commits"] == 0


def test_recent_window_quarters_and_default_exclusion():
    commits = [
        Commit(f"c{i}", "fix: x", [("src/a.py", 1, 1)], committed=1_600_000_000 + i * DAY)
        for i in range(260)
    ]
    block = build_work_estimate([Repo(".", commits)], ["tool-generated", "Python"])
    entry = block["aggregate"]
    assert entry["windows"]["recent"]["commits"] == 200
    assert entry["windows"]["recent"]["label"] == "Most recent 200 commits"
    assert sum(row["commits"] for row in entry["quarters"]) == 260
    assert entry["default_excluded"] == ["Python"]
    assert default_included(entry) == set()
    assert "HTML" in block["requested_exclusions"] and VENDORED_TYPE in TOOL_GENERATED_TYPES


def test_rare_types_fold_into_other_but_preset_types_keep_a_slot():
    suffixes = [
        "py",
        "js",
        "ts",
        "java",
        "cs",
        "go",
        "php",
        "rb",
        "c",
        "cc",
        "rs",
        "kt",
        "scala",
        "swift",
        "sql",
        "lua",
        "pl",
        "dart",
        "jl",
        "hs",
    ]
    numstat = [(f"f{i}.{ext}", 100 - i, 0) for i, ext in enumerate(suffixes)]
    numstat.append(("a.html", 1, 0))
    entry = build_work_estimate([Repo(".", [Commit("x", "feat: y", numstat)])])["aggregate"]
    names = [item["name"] for item in entry["file_types"]]
    assert names[-1] == OTHER_TYPES and "HTML" in names and len(names) == 18
    other = entry["file_types"][-1]
    assert len(other["members"]) >= 2
    assert (
        compute(entry, set(range(len(names))))["total_lines"] == sum(100 - i for i in range(20)) + 1
    )


def test_shared_history_counts_once_in_the_aggregate():
    one = Repo("a", _repo_commits())
    two = Repo("b", _repo_commits())
    block = build_work_estimate([one, two])
    assert block["aggregate"]["commits_analysed"] == 5
    assert [row["commits_analysed"] for row in block["repositories"]] == [5, 5]


def test_reviewed_labels_take_precedence_for_product_files():
    repo = Repo(
        ".", _repo_commits(), reviewed={"a2": "Innovation", "a3": "Unknown"}, reviewed_status="used"
    )
    rows, _, _ = classify_rows(repo.commits, repo.reviewed, {})
    by_sha = {row.sha: row for row in rows}
    assert by_sha["a2"].purpose == "innovation" and by_sha["a2"].reviewed
    assert not by_sha["a3"].reviewed
    block = build_work_estimate([repo])
    assert block["reviewed_labels"] == "used"
    assert block["aggregate"]["reviewed_commits"] == 1


def test_reviewed_overlay_reader_keeps_only_categories(monkeypatch, tmp_path):
    events = (
        SimpleNamespace(
            repository_id="r",
            object_format="sha1",
            commit_oid="a" * 40,
            category="KTLO",
            reviewer="Private Reviewer",
            rationale="secret",
        ),
        SimpleNamespace(
            repository_id="r",
            object_format="sha1",
            commit_oid="b" * 40,
            category="Unknown",
            reviewer="x",
            rationale="y",
        ),
    )
    monkeypatch.setattr("codespyglass.delivery_git._repository_identity", lambda *a: ("r", "sha1"))
    monkeypatch.setattr(
        "codespyglass.delivery_work.load_classification_overlay", lambda *a, **k: events
    )
    labels, state = we.reviewed_labels(tmp_path)
    assert labels == {"a" * 40: "KTLO"} and state == "used"

    def broken(*args, **kwargs):
        raise OSError("private path /home/someone")

    monkeypatch.setattr("codespyglass.delivery_work.load_classification_overlay", broken)
    assert we.reviewed_labels(tmp_path) == ({}, "unavailable")


# --- Git integration -----------------------------------------------------------------------


def _git(repo: Path, *args: str, date: str = "2026-05-01T10:00:00+00:00") -> None:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Private Person",
        "GIT_AUTHOR_EMAIL": "private.person@example.com",
        "GIT_COMMITTER_NAME": "Private Person",
        "GIT_COMMITTER_EMAIL": "private.person@example.com",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_AUTHOR_DATE": date,
        "GIT_COMMITTER_DATE": date,
    }
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


def _write(repo: Path, name: str, text: str) -> None:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    _git(root, "init", "-b", "main")
    _write(root, "secret_module/payroll_engine.py", "a = 1\nb = 2\nc = 3\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "Introduce the confidential payroll engine")
    _git(root, "checkout", "-b", "feature/secret-branch")
    _write(root, "tests/test_payroll.py", "def test(): pass\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "Polish", date="2026-05-02T10:00:00+00:00")
    _git(root, "checkout", "main")
    _git(
        root,
        "merge",
        "--no-ff",
        "feature/secret-branch",
        "-m",
        "Merge secret branch",
        date="2026-05-03T10:00:00+00:00",
    )
    _write(root, "secret_module/payroll_engine.py", "a = 1\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "Tidy", date="2026-05-04T10:00:00+00:00")
    return root


def test_git_history_feeds_created_files_and_deletion_balance(repo):
    collection = collect_delivery_insights(repo, ["."], [], now=NOW)
    block = collection.report["work_mix_estimate"]
    entry = block["aggregate"]
    assert block["version"] == "1.0" and block["issue_linkage"]["status"] == "unavailable"
    assert entry["commits_analysed"] == 3 and entry["merge_commits_excluded"] == 1
    now = compute(entry, default_included(entry))
    assert now["types"]["feature"] == 1 and now["types"]["test"] == 1
    assert now["lines"]["innovation"] == 3  # created file
    assert now["lines"]["maintenance"] == 2  # deletion-only change to an existing file
    assert now["basis"]["files"] == 1 and now["basis"]["keyword"] == 2
    # The subject-based fields other code reads are unchanged.
    assert "work_mix" in collection.report["aggregate"]


def test_artifacts_hold_no_subjects_paths_or_identities(repo):
    collection = collect_delivery_insights(repo, ["."], [], now=NOW)
    block = collection.report["work_mix_estimate"]
    text = json.dumps(block) + render_work_estimate(block) + "".join(work_estimate_markdown(block))
    for secret in (
        "payroll",
        "confidential",
        "secret",
        "Private Person",
        "private.person",
        "Polish",
        "Tidy",
        "tests/",
    ):
        assert secret not in text


def test_history_without_usable_commits_is_not_available(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    _git(root, "init", "-b", "main")
    _git(root, "commit", "--allow-empty", "-m", "start")
    block = collect_delivery_insights(root, ["."], [], now=NOW).report["work_mix_estimate"]
    assert block["aggregate"]["status"] == "unavailable"
    html = render_work_estimate(block)
    assert "Not available" in html and "<svg" not in html
    assert "Not available" in "".join(work_estimate_markdown(block))
    none = collect_delivery_insights(tmp_path / "missing", ["."], [], now=NOW).report
    assert none["work_mix_estimate"]["aggregate"]["status"] == "unavailable"


def test_cli_option_reaches_insight_options():
    args = build_parser().parse_args(
        ["scan", ".", "--work-mix-exclude", "HTML,CSS", "--work-mix-exclude", "tool-generated"]
    )
    assert args.work_mix_exclude == ["HTML,CSS", "tool-generated"]
    assert {"HTML", "CSS", VENDORED_TYPE} <= we._requested(args.work_mix_exclude)


# --- Rendering ------------------------------------------------------------------------------


class _Audit(HTMLParser):
    VOID: ClassVar[set[str]] = {"br", "meta", "input", "path", "circle", "i"}
    OPTIONAL: ClassVar[set[str]] = {"td", "th", "tr", "p", "li"}

    def __init__(self):
        super().__init__()
        self.stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID | self.OPTIONAL:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.OPTIONAL or tag in self.VOID:
            return
        assert self.stack and self.stack[-1] == tag, (self.stack[-3:], tag)
        self.stack.pop()


def _audit(html: str) -> None:
    audit = _Audit()
    audit.feed(html)
    assert audit.stack == []


def _block(**exclude):
    commits = _repo_commits() + [
        Commit(
            f"r{i}",
            "feat: more",
            [("src/m.py", 5, 1), ("web/a.css", 2, 0)],
            committed=1_710_000_000 + i,
        )
        for i in range(210)
    ]
    return build_work_estimate([Repo(".", commits)], exclude.get("exclude", ()))


def test_section_parses_and_marks_the_estimate_as_inferred():
    html = render_work_estimate(_block())
    _audit(html)
    assert 'id="work-mix"' in html and "tag-heuristic" in html and "Inferred" in html
    assert 'class="wm-filter" hidden' in html and 'aria-live="polite"' in html
    assert "<fieldset><legend>" in html and html.count('type="checkbox"') == 5
    assert "How this is decided" in html and "Recent 200" in html
    assert "type-chart" in html and "How each commit type was decided" in html


def test_embedded_json_is_inert():
    block = _block()
    block["aggregate"]["file_types"][0]["name"] = "</script><img src=x onerror=1>&"
    html = render_work_estimate(block)
    payload = html.split('id="codespyglass-work-mix-data">')[1].split("</script>")[0]
    assert "<" not in payload and ">" not in payload and "&" not in payload
    assert "&lt;/script&gt;&lt;img" in html


def test_ai_mix_replaces_only_the_type_chart():
    block = _block()
    insights = {
        "brief": {
            "status": "ok",
            "shop_profile": [
                {
                    "id": "work-mix",
                    "title": "Fixes versus new work",
                    "value": "10% fixes",
                    "detail": "d",
                    "tone": "neutral",
                    "basis": "heuristic",
                }
            ],
        },
        "delivery": {"work_mix_estimate": block},
        "llm": {
            "status": "completed",
            "provider": "p",
            "model": "m",
            "work_mix": {"commits_classified": 5, "counts": {"fix": 5}, "themes": ["Billing"]},
        },
    }
    with_ai = render_brief(insights)
    assert "Recent work, classified" in with_ai and "Recent themes" in with_ai
    assert 'data-wm="type-chart"' not in with_ai and 'data-wm="purpose-chart"' in with_ai
    assert "Commit types for recent work are in the AI review above" in with_ai
    assert '<a href="#work-mix">Estimated work mix</a>' in with_ai
    insights["llm"] = {"status": "not_requested"}
    without = render_brief(insights)
    assert 'data-wm="type-chart"' in without and "Recent work, classified" not in without
    _audit(with_ai)


def test_scan_time_exclusion_drives_static_view_and_markdown():
    block = _block(exclude=["CSS"])
    entry = block["aggregate"]
    assert entry["default_excluded"] == ["CSS"]
    html = render_work_estimate(block)
    assert "Excluded when the scan ran" in html and "Counting 4 of 5 file types" in html
    md = "\n".join(work_estimate_markdown(block))
    assert "| Innovation |" in md and "File types excluded at scan time: CSS." in md
    full = compute(entry, set(range(5)))
    shown = compute(entry, default_included(entry))
    assert shown["total_lines"] == full["total_lines"] - 420


def test_empty_selection_shows_an_explicit_state():
    entry = _block()["aggregate"]
    empty = compute(entry, set())
    assert "No file types are included" in chart("purpose", empty["lines"], 0)
    assert "<svg" not in chart("type", empty["types"], 0)


def _node_views(data: dict, selections: list[list[int]]) -> list[dict]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to run the report script")
    script = (
        ESTIMATE_JS
        + "\nconst fs=require('fs'); const input=JSON.parse(fs.readFileSync(0,'utf8'));"
        + "const out=input.selections.map(function(sel){var inc={}; sel.forEach(function(s){inc[s]=true;});"
        + "return CodespyglassWorkMix.view(input.data,inc);});"
        + "process.stdout.write(JSON.stringify(out));"
    )
    done = subprocess.run(
        [node, "-e", script],
        input=json.dumps({"data": data, "selections": selections}),
        text=True,
        capture_output=True,
        check=True,
        timeout=20,
    )
    return json.loads(done.stdout)


def test_script_redraw_matches_the_server_rendered_view():
    entry = build_work_estimate(
        [
            Repo(
                ".",
                _repo_commits()
                + [
                    Commit(
                        f"r{i}",
                        ["feat: a", "fix: b", "docs: c", "Tidy"][i % 4],
                        [
                            ("src/m.py", 5 + i, i % 7),
                            ("web/a.css", i % 3, 0),
                            ("docs/x.md", i % 2, 1),
                        ],
                        committed=1_710_000_000 + i,
                    )
                    for i in range(230)
                ],
            )
        ]
    )["aggregate"]
    slots = len(entry["file_types"])
    selections = [list(range(slots)), list(range(1, slots)), [0], []]
    data = script_data(entry, True, True)
    views = _node_views(json.loads(json.dumps(data)), selections)
    full = compute(entry, set(range(slots)))
    for selection, view in zip(selections, views, strict=True):
        included = set(selection)
        now = compute(entry, included)
        recent = compute(entry, included, "recent")
        assert view["purposeChart"] == chart("purpose", now["lines"], len(included))
        assert view["typeChart"] == chart("type", now["types"], len(included))
        assert view["purposeKey"] == key_rows("purpose", now, recent)
        assert view["typeKey"] == key_rows("type", now, recent)
        assert view["status"] == status(now, full, len(included), slots)
        assert view["headline"] == headline(now, len(included))
        assert view["basis"] == basis_line(now)
    # The default all-types view is exactly what the page shows without JavaScript.
    html = render_work_estimate(build_work_estimate([Repo(".", _repo_commits())]))
    assert "wm-seg" in html


@pytest.mark.parametrize(
    "values",
    [
        {"innovation": 1},
        {"innovation": 999, "ktlo": 1},
        {"innovation": 3, "ktlo": 3, "docs": 3},
        {"innovation": 12_250, "tests": 999_499},
        {"chores": 20_085_322, "innovation": 97_744, "unclassified": 7},
    ],
)
def test_script_geometry_matches_python_for_edge_shapes(values):
    lines = {key: values.get(key, 0) for key in PURPOSES}
    entry = {
        "file_types": [{"name": "Python", "lines": sum(lines.values()), "files": 1}],
        "windows": {
            "all": {
                "matrix": [[PURPOSES.index(k), 0, v, 1] for k, v in lines.items() if v],
                "commit_groups": [[0, 0, 0, [0], 1]],
            }
        },
    }
    view = _node_views(script_data(entry, True, False), [[0]])[0]
    now = compute(entry, {0})
    assert view["purposeChart"] == chart("purpose", now["lines"], 1)
    assert re.search(r"<text[^>]*>[\d.,kM]+</text>", view["purposeChart"])


def test_palettes_follow_the_category_order_with_neutral_unclassified():
    from codespyglass.renderers.work_estimate import PURPOSE_COLORS, TYPE_COLORS
    from codespyglass.renderers.work_mix import WORK_COLORS

    assert list(TYPE_COLORS) == list(we.TYPES) and list(PURPOSE_COLORS) == list(PURPOSES)
    assert len(set(TYPE_COLORS.values())) == len(TYPE_COLORS)
    assert TYPE_COLORS["other"] == PURPOSE_COLORS["unclassified"] == WORK_COLORS["other"]
    for kind in ("feature", "fix", "refactor", "test", "docs", "chore"):
        assert TYPE_COLORS[kind] == WORK_COLORS[kind]


def test_estimate_donut_slices_carry_their_category_names():
    html = render_work_estimate(build_work_estimate([Repo(".", _repo_commits())]))
    assert 'data-label="' in html and 'data-share="' in html
    assert re.search(r"<title>[^<]+: [\d,]+ (changed lines|commits) \(\d+\.\d%\)</title>", html)
