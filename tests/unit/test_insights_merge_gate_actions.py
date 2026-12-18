"""Findings that all ask for one merge gate collapse into one action; signals stay separate."""

from codespyglass.insights.brief import Signal, _merge_duplicate_actions, build_brief
from codespyglass.renderers.brief import render_brief

GATE_TITLES = {
    "Require an approving review before merge",
    "Require passing checks before merge",
    "Require a passing build and a reviewer to merge",
    "Require passing checks and an approving review before merge",
}


def _hosted(provider="github", reviewed=0.01, build=False, reviewers=False, passed=30, merged=89):
    evidence = {
        "project": "repo", "status": "completed", "has_content": True,
        "merge_gates": {"build": build, "reviewers": reviewers, "minimum_approvers": 1},
    }  # fmt: skip
    if provider == "github" and passed is not None:
        evidence["pr_checks"] = {
            "into_default": 66, "passed": passed, "failing": 0, "no_checks": 66 - passed,
            "not_completed_at_merge": 0,
            "unchecked_share": round((66 - passed) / 66, 4), "window_days": 90,
        }  # fmt: skip
    row = {
        "path": ".", "provider": provider, "status": "completed",
        "local": {"source_files": 3, "ci_configuration": True},
        "pipeline_evidence": evidence,
        "pull_requests": {
            "total": merged, "cycle_time_hours": {"count": merged},
            "independent_review_share": reviewed,
            "self_merged_without_review_share": 0.81, "self_merged_measured": merged,
        },
    }  # fmt: skip
    section = "github" if provider == "github" else "azure_devops"
    key = "repositories" if provider == "github" else "projects"
    return {"repositories": [row], section: {key: [{"label": "repo", "groups": {}}]}}


def _brief(**kwargs):
    return build_brief([], hosted=_hosted(**kwargs))


def _gate_actions(brief):
    return [a for a in brief["actions"] if a["title"] in GATE_TITLES]


def test_all_three_findings_become_one_action_with_all_evidence():
    brief = _brief()
    (action,) = _gate_actions(brief)

    assert action["title"] == "Require passing checks and an approving review before merge"
    assert action["level"] == 2 and action["basis"] == "measured" and action["effort"] == "S"
    assert action["anchor"] == "shop-profile"
    for fact in ("1% of 89 merged pull requests", "0 of 1 scanned GitHub", "55% without passing"):
        assert fact in action["why"]
    assert "branch ruleset" in action["how"] and "approving review" in action["how"]
    assert "status checks" in action["how"] and "Azure" not in action["how"]
    assert [a["rank"] for a in brief["actions"]] == list(range(1, len(brief["actions"]) + 1))


def test_signals_stay_separate_for_grading_but_risks_show_one_combined_line():
    brief = _brief()
    delivery = next(a for a in brief["areas"] if a["id"] == "delivery")

    assert delivery["signals"] >= 3
    assert len([r for r in brief["risks"] if "merge without" in r["title"].lower()]) <= 1
    assert any(r["title"].startswith("Changes can merge without") for r in brief["risks"])
    steps = str(delivery["to_reach_a"])
    assert "Changes can merge without passing checks" not in steps


def test_single_finding_keeps_its_own_wording():
    brief = _brief(reviewed=0.9, build=True, reviewers=True, passed=66)
    assert _gate_actions(brief) == []

    brief = _brief(reviewed=0.01, build=True, reviewers=True, passed=66)
    (action,) = _gate_actions(brief)
    assert action["title"] == "Require an approving review before merge"
    assert "required approval" in action["how"] and "status checks" not in action["how"]


def test_reviews_enforced_but_checks_missing_asks_only_for_checks():
    brief = _brief(reviewed=0.95, build=False, reviewers=True)
    (action,) = _gate_actions(brief)

    assert action["title"] == "Require passing checks before merge"
    assert "status checks" in action["how"] and "approving review" not in action["how"]
    assert "0 of 1" in action["why"] and "55% without passing" in action["why"]


def test_checks_enforced_but_reviews_missing_asks_only_for_review():
    brief = _brief(reviewed=0.01, build=True, reviewers=False, passed=66)
    (action,) = _gate_actions(brief)

    assert action["title"] == "Require an approving review before merge"
    assert "status checks" not in action["how"] and "approving review" in action["how"]


def test_azure_devops_uses_branch_policy_wording():
    brief = _brief(provider="azure-devops")
    (action,) = _gate_actions(brief)

    assert action["title"] == "Require passing checks and an approving review before merge"
    assert "Build validation" in action["how"] and "Minimum number of reviewers" in action["how"]
    assert "ruleset" not in action["how"]


def test_mixed_providers_get_both_recipes():
    github = Signal("delivery", 2, "a", "x", action="A", how="h", remedy="merge-gate",
                    gaps=("review",), provider="github")  # fmt: skip
    azure = Signal("delivery", 3, "b", "y", action="B", how="h2", remedy="merge-gate",
                   gaps=("checks",), provider="azure-devops")  # fmt: skip
    (merged,) = _merge_duplicate_actions([github, azure])

    assert merged.level == 2 and merged.detail == "x y"
    assert merged.how and "GitHub:" in merged.how and "Azure DevOps:" in merged.how


def test_mixed_measured_and_heuristic_members_are_labelled_inferred():
    measured = Signal("delivery", 3, "a", "x", action="A", remedy="merge-gate", gaps=("checks",))
    heuristic = Signal("delivery", 3, "b", "y", basis="heuristic", action="B",
                       remedy="merge-gate", gaps=("review",), effort="M")  # fmt: skip
    (merged,) = _merge_duplicate_actions([measured, heuristic])

    assert merged.basis == "heuristic" and merged.effort == "M"
    assert merged.action == "Require passing checks and an approving review before merge"


def test_unrelated_actions_and_other_areas_are_untouched():
    gate = Signal("delivery", 2, "a", "x", action="A", remedy="merge-gate", gaps=("review",))
    other = Signal("delivery", 3, "Ship smaller", "z", action="Ship smaller pull requests", how="s")
    elsewhere = Signal("code", 3, "c", "w", action="C", remedy="merge-gate", gaps=("review",))
    merged = _merge_duplicate_actions([gate, other, elsewhere])

    assert [s.action for s in merged] == ["A", "Ship smaller pull requests", "C"]


def test_rendered_action_is_single_and_escaped():
    brief = _brief()
    for action in brief["actions"]:
        if action["title"] in GATE_TITLES:
            action["why"] += " <script>alert(1)</script>"
            action["title"] = action["title"] + " <b>x</b>"
    rendered = render_brief({"brief": brief})

    assert "<script>alert" not in rendered and "<b>x</b>" not in rendered
    assert rendered.count("before merge") >= 1
    assert rendered.count("Require passing checks and an approving review before merge") == 1


def test_heuristic_review_flow_signal_keeps_its_wording_when_alone():
    delivery = {
        "aggregate": {
            "commits": 500,
            "integration": {"style": "direct", "detail": "d", "merge_share": 0.0},
        }
    }
    brief = build_brief([], delivery=delivery)
    (action,) = [a for a in brief["actions"] if "pull requests" in a["title"]]

    assert action["title"] == "Introduce pull requests with a required review"
    assert action["basis"] == "heuristic"
