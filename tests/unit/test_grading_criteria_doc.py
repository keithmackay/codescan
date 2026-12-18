"""The committed grading reference must match the code it describes."""

from __future__ import annotations

from pathlib import Path

from codespyglass.insights.brief import delivery_signals, structure_signals
from codespyglass.insights.grading_doc import render_grading_criteria
from codespyglass.insights.thresholds import default_thresholds, merge_overrides
from codespyglass.languages.registry import PACK_IDS
from codespyglass.priorities import RUBRICS

DOC = Path(__file__).resolve().parents[2] / "docs" / "GRADING_CRITERIA.md"
T = default_thresholds()


def test_committed_document_matches_generator() -> None:
    assert DOC.read_text(encoding="utf-8") == render_grading_criteria(), (
        "docs/GRADING_CRITERIA.md is stale; regenerate with "
        "`uv run python -m codespyglass.insights.grading_doc > docs/GRADING_CRITERIA.md`"
    )


def test_every_metric_and_language_is_present() -> None:
    text = render_grading_criteria()
    for metric_id in RUBRICS:
        assert f"`{metric_id}`" in text
    for language_id in PACK_IDS:
        assert f"(`{language_id}`)" in text


def test_every_rubric_table_has_five_rows_a_b_c_d_f() -> None:
    lines = render_grading_criteria().splitlines()
    tables = 0
    for index, line in enumerate(lines):
        if not line.startswith("| Grade | ") or line.startswith("| Grade | Level"):
            continue
        rows = []
        for row in lines[index + 2 :]:
            if not row.startswith("|"):
                break
            rows.append(row.split("|")[1].strip())
        if "Criterion" in line or "(`" in line:
            tables += 1
            assert rows == ["A", "B", "C", "D", "F"], line
    assert tables >= len(RUBRICS)


def test_language_without_callable_grading_says_why() -> None:
    text = render_grading_criteria()
    sql = text.split("### SQL (`sql`)")[1].split("\n### ")[0]
    assert "not graded for this language" in sql
    assert "maintainability.branching" not in sql


def test_derived_numbers_come_from_thresholds() -> None:
    changed = merge_overrides({"review.independent_share_best": 0.95, "team.bus_factor_best": 7})
    default_text = render_grading_criteria()
    text = render_grading_criteria(changed)
    assert text != default_text
    assert "at least 95%" in text
    assert "At least 7 accounts" in text
    assert "at least 95%" not in default_text


def _hosted(share: float) -> dict[str, object]:
    pulls = {
        "total": 10,
        "cycle_time_hours": {"count": 10, "median": 100},
        "independent_review_share": share,
        "self_merged_without_review_share": 0.0,
        "over_1000_lines_share": 0.0,
        "merged_size_lines": {"median": 10},
    }
    return {"repositories": [{"pull_requests": pulls, "issues": {}}]}


def _level(signals: list, title: str) -> int | None:  # type: ignore[type-arg]
    return next((s.level for s in signals if s.title == title), None)


def test_review_share_boundaries_match_document() -> None:
    low = T.number("review.independent_share_low")
    ok = T.number("review.independent_share_consistent")
    best = T.number("review.independent_share_best")
    cases = [(low - 0.01, 2), (low, 3), (ok - 0.01, 3), (ok, 4), (best - 0.01, 4), (best, 5)]
    for share, level in cases:
        signals = delivery_signals(None, _hosted(share), T)
        titles = [s for s in signals if s.area == "delivery" and "review" in s.title.lower()]
        assert [s.level for s in titles] == [level], share


def test_test_share_boundaries_match_document() -> None:
    def level(share: float) -> int | None:
        delivery = {"aggregate": {"test_discipline": {"source_commits": 100, "share": share}}}
        signals = delivery_signals(delivery, None, T)
        return next((s.level for s in signals if s.area == "testing"), None)

    rare, some = T.number("tests.share_rare"), T.number("tests.share_some")
    good, best = T.number("tests.share_good"), T.number("tests.share_best")
    assert [level(v) for v in (rare - 0.01, rare, some - 0.01, some, good - 0.01, good, best)] == [
        2,
        3,
        3,
        None,
        None,
        4,
        5,
    ]


def test_bus_factor_and_stale_branch_boundaries_match_document() -> None:
    def team(bus_factor: int) -> int | None:
        recent = {"author_accounts": 9, "bus_factor": bus_factor}
        delivery = {"aggregate": {"people": {"recent": recent}}}
        return next(
            (s.level for s in delivery_signals(delivery, None, T) if s.area == "team"), None
        )

    best = T.integer("team.bus_factor_best")
    assert [team(n) for n in (1, 2, 3, best)] == [2, 3, 4 if best > 3 else 5, 5]

    def stale(count: int) -> int | None:
        delivery = {"aggregate": {"open_branches": {"unmerged_over_90_days": count}}}
        return _level(
            delivery_signals(delivery, None, T), "Stale unmerged branches are accumulating"
        )

    warn, high = T.integer("branches.stale_count_warn"), T.integer("branches.stale_count_high")
    assert [stale(n) for n in (warn - 1, warn, high - 1, high)] == [None, 4, 4, 3]


def test_cycle_and_hotspot_boundaries_match_document() -> None:
    def cycle(size: int) -> int | None:
        names = [f"m{i}" for i in range(size)]
        graph = {"modules": names, "edges": [{"source": "a", "target": "b"}], "cycles": [names]}
        return _level(
            structure_signals(graph, [], None, [], T), "Modules depend on each other in a cycle"
        )

    big = T.integer("architecture.large_cycle_modules")
    assert [cycle(big - 1), cycle(big)] == [3, 2]

    def hotspots(count: int) -> int | None:
        rows = [
            {"path": f"f{i}", "recent_commits": 9, "max_decision_score": 30} for i in range(count)
        ]
        return _level(
            structure_signals(None, rows, None, [], T),
            "Complex files are also the most frequently changed",
        )

    many = T.integer("hotspots.many_files")
    assert [hotspots(many - 1), hotspots(many)] == [3, 2]
