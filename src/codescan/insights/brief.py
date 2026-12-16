"""Executive brief: what is good, what is risky, and what to fix first.

The brief is a roll-up of evidence that already exists elsewhere in the scan.
Every statement carries a basis (`measured`, `heuristic` or `model`) so a
reader can tell a count from an inference. Thresholds are review prompts
chosen for readability, not industry benchmarks.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

CONTRACT_VERSION = "1.0"
GRADES = {1: "E", 2: "D", 3: "C", 4: "B", 5: "A"}
GRADE_LABELS = {
    "A": "Healthy",
    "B": "Good, with minor gaps",
    "C": "Workable; needs targeted fixes",
    "D": "Significant risks to address",
    "E": "Critical issues come first",
}
AREAS: tuple[tuple[str, str], ...] = (
    ("security", "Security"),
    ("testing", "Testing"),
    ("code", "Code health"),
    ("architecture", "Architecture"),
    ("delivery", "Delivery process"),
    ("team", "Team & knowledge"),
    ("dependencies", "Dependencies"),
    ("docs", "Documentation"),
)
_AREA_ORDER = {area: index for index, (area, _) in enumerate(AREAS)}
_METRIC_AREAS = {
    "maintainability.": "code",
    "code.complexity.": "code",
    "security.": "security",
    "code.security.": "security",
    "infrastructure.": "security",
    "dependencies.": "dependencies",
    "testing.": "testing",
    "documentation.": "docs",
    "delivery.": "delivery",
    "data.": "architecture",
    "frontend.": "code",
    "accessibility.": "code",
}
_ACTION_TITLES = {
    "maintainability.branching": "Break up the most complex functions",
    "maintainability.function_length": "Split the longest functions",
    "maintainability.nesting": "Flatten deeply nested logic",
    "data.type_review": "Confirm numeric precision for flagged data fields",
    "delivery.ci_evidence": "Make build and test automation complete and required",
    "frontend.accessibility": "Fix accessibility barriers in the flagged pages",
    "security.secret_files": "Review secret-like files and rotate anything exposed",
    "security.source_patterns": "Review risky source patterns",
    "testing.coverage_evidence": "Measure test coverage and publish the result",
    "documentation.entry_points": "Fill the documentation entry-point gaps",
    "dependencies.known_advisories": "Fix known-vulnerable dependencies",
    "dependencies.license_visibility": "Resolve unidentified dependency licenses",
    "infrastructure.configuration": "Fix flagged infrastructure settings",
}
_EFFORT = {
    "maintainability.": "L",
    "security.secret_files": "S",
    "documentation.": "S",
    "dependencies.": "M",
}


@dataclass
class Signal:
    """One graded observation that can become a strength, a risk or an action."""

    area: str
    level: int  # 1 worst .. 5 best, the same scale as metric priorities
    title: str
    detail: str
    basis: str = "measured"
    action: str | None = None
    how: str | None = None
    effort: str = "M"
    anchor: str | None = None
    examples: list[dict[str, Any]] = field(default_factory=list)


def _pct(value: object) -> str:
    return f"{round(float(value) * 100)}%" if isinstance(value, (int, float)) else "unknown"


def _days(value: object) -> str:
    if not isinstance(value, (int, float)):
        return "unknown"
    if value < 1:
        return f"{round(value * 24)} h" if value * 24 >= 1 else "under an hour"
    return f"{value:.1f} days" if value < 10 else f"{round(value)} days"


def _hours(value: object) -> str:
    return _days(value / 24) if isinstance(value, (int, float)) else "unknown"


def _area_for(metric_id: str) -> str | None:
    for prefix, area in _METRIC_AREAS.items():
        if metric_id.startswith(prefix):
            return area
    return None


def primary_hosted(hosted: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    """The hosted repository with the most pull requests, when any was collected."""
    rows = [
        row
        for row in (hosted or {}).get("repositories", [])
        if isinstance(row.get("pull_requests"), dict)
    ]
    return max(rows, key=lambda row: row["pull_requests"].get("total", 0), default=None)


def delivery_signals(
    delivery: Mapping[str, Any] | None, hosted: Mapping[str, Any] | None
) -> list[Signal]:
    signals: list[Signal] = []
    aggregate = (delivery or {}).get("aggregate") or {}
    host = primary_hosted(hosted)
    pulls = (host or {}).get("pull_requests") or {}
    issues = (host or {}).get("issues") or {}
    anchor = "shop-profile"

    merged = (pulls.get("cycle_time_hours") or {}).get("count") or 0
    if merged >= 5:
        reviewed = pulls.get("independent_review_share") or 0.0
        self_merged = pulls.get("self_merged_without_review_share") or 0.0
        detail = (
            f"{_pct(reviewed)} of {merged} merged pull requests had a review from someone other "
            f"than the author; {_pct(self_merged)} were merged by their author with no review."
        )
        if reviewed < 0.2:
            signals.append(
                Signal(
                    "delivery",
                    2,
                    "Changes merge without independent review",
                    detail,
                    action="Require an approving review before merge",
                    how="Turn on branch protection for the main branch with at least one required "
                    "approval, and route high-risk areas to a named reviewer.",
                    effort="S",
                    anchor=anchor,
                )
            )
        elif reviewed < 0.6:
            signals.append(
                Signal(
                    "delivery",
                    3,
                    "Code review is inconsistent",
                    detail,
                    action="Make review the default for every change",
                    how="Require an approval on the main branch and track the share of unreviewed "
                    "merges until it stays near zero.",
                    effort="S",
                    anchor=anchor,
                )
            )
        else:
            signals.append(
                Signal(
                    "delivery",
                    5 if reviewed >= 0.9 else 4,
                    "Changes are independently reviewed",
                    detail,
                    anchor=anchor,
                )
            )
        large = pulls.get("over_1000_lines_share") or 0.0
        size = (pulls.get("merged_size_lines") or {}).get("median")
        if large > 0.25:
            signals.append(
                Signal(
                    "delivery",
                    3,
                    "Pull requests are often very large",
                    f"{_pct(large)} of merged pull requests change more than 1,000 lines "
                    f"(median {size:,.0f}). Large changes are hard to review and risky to revert.",
                    action="Ship smaller pull requests",
                    how="Agree a soft size limit (for example 400 changed lines), split work "
                    "behind feature flags, and keep generated files out of review diffs.",
                    effort="M",
                    anchor=anchor,
                )
            )
        cycle = (pulls.get("cycle_time_hours") or {}).get("median")
        if isinstance(cycle, (int, float)) and cycle <= 48 and reviewed >= 0.6:
            signals.append(
                Signal(
                    "delivery",
                    5,
                    "Reviewed changes merge quickly",
                    f"Median time from opening a pull request to merge is {_hours(cycle)}.",
                    anchor=anchor,
                )
            )
    if issues.get("total", 0) >= 10:
        stale = issues.get("open_stale_share")
        open_count = issues.get("open", 0)
        resolution = (issues.get("resolution_days") or {}).get("median")
        if open_count >= 20 and isinstance(stale, (int, float)) and stale > 0.5:
            signals.append(
                Signal(
                    "delivery",
                    3,
                    "The issue backlog is going stale",
                    f"{open_count} issues are open and {_pct(stale)} have had no update in 90 "
                    "days.",
                    action="Triage the stale issue backlog",
                    how="Close or re-confirm every issue with no update in 90 days, label bugs "
                    "separately from requests, and review the backlog on a fixed cadence.",
                    effort="S",
                    anchor=anchor,
                )
            )
        elif isinstance(resolution, (int, float)) and resolution <= 14 and open_count <= 20:
            signals.append(
                Signal(
                    "delivery",
                    5,
                    "Issues are tracked and closed promptly",
                    f"{issues.get('closed', 0)} of {issues['total']} issues are closed; median "
                    f"time to close is {_days(resolution)}.",
                    anchor=anchor,
                )
            )
    if not aggregate:
        return signals

    integration = aggregate.get("integration") or {}
    if merged < 5 and integration.get("style") == "direct" and aggregate.get("commits", 0) >= 30:
        signals.append(
            Signal(
                "delivery",
                3,
                "No visible review flow in Git history",
                "Most mainline commits carry no merge or pull-request marker, so changes appear "
                "to land directly on the main branch.",
                basis="heuristic",
                action="Introduce pull requests with a required review",
                how="Protect the main branch, merge through pull requests and require one "
                "approval. Hosted pull-request data would confirm current practice.",
                effort="S",
                anchor=anchor,
            )
        )
    lifetime = aggregate.get("branch_lifetime") or {}
    if (lifetime.get("measured_branches") or 0) >= 10:
        median_days, p90 = lifetime.get("median_days"), lifetime.get("p90_days")
        detail = (
            f"Across {lifetime['measured_branches']} merged branches the median lifetime is "
            f"{_days(median_days)} and 90% merge within {_days(p90)}."
        )
        if isinstance(p90, (int, float)) and p90 > 21:
            signals.append(
                Signal(
                    "delivery",
                    3,
                    "Some branches live for weeks before merging",
                    detail,
                    action="Shorten branch lifetime",
                    how="Merge to the main branch at least every few days, using feature flags "
                    "for unfinished work, so integration problems surface early.",
                    effort="M",
                    anchor=anchor,
                )
            )
        elif isinstance(median_days, (int, float)) and median_days <= 3:
            signals.append(
                Signal(
                    "delivery",
                    5,
                    "Work is integrated in small, short-lived branches",
                    detail,
                    anchor=anchor,
                )
            )
    branches = aggregate.get("open_branches") or {}
    stale_branches = branches.get("unmerged_over_90_days") or 0
    if stale_branches >= 5:
        signals.append(
            Signal(
                "delivery",
                3 if stale_branches >= 15 else 4,
                "Stale unmerged branches are accumulating",
                f"{stale_branches} unmerged branches have had no commit for more than 90 days "
                f"(oldest {_days(branches.get('oldest_unmerged_days'))}).",
                action="Clean up stale branches",
                how="Review each unmerged branch older than 90 days: merge, turn into an issue, "
                "or delete. Enable automatic branch deletion after merge.",
                effort="S",
                anchor=anchor,
            )
        )
    tests = aggregate.get("test_discipline") or {}
    if (tests.get("source_commits") or 0) >= 30:
        share = tests.get("share") or 0.0
        detail = (
            f"{_pct(share)} of {tests['source_commits']} commits that change source code also "
            "change a test file."
        )
        if share < 0.1:
            signals.append(
                Signal(
                    "testing",
                    2,
                    "Code changes rarely come with tests",
                    detail,
                    basis="heuristic",
                    action="Make tests part of every change",
                    how="Add a test for each bug fix first, run the suite in CI on every pull "
                    "request, and ask reviewers to check for tests.",
                    effort="L",
                    anchor=anchor,
                )
            )
        elif share < 0.25:
            signals.append(
                Signal(
                    "testing",
                    3,
                    "Tests accompany only some changes",
                    detail,
                    basis="heuristic",
                    action="Raise the share of changes that include tests",
                    how="Start with the most frequently changed files and require a test with "
                    "each fix there.",
                    effort="M",
                    anchor=anchor,
                )
            )
        elif share >= 0.4:
            signals.append(
                Signal(
                    "testing",
                    5 if share >= 0.6 else 4,
                    "Tests change alongside code",
                    detail,
                    basis="heuristic",
                    anchor=anchor,
                )
            )
    mix = aggregate.get("work_mix") or {}
    if (mix.get("revert_share") or 0) > 0.03:
        signals.append(
            Signal(
                "delivery",
                3,
                "Changes are reverted unusually often",
                f"{_pct(mix['revert_share'])} of commits are reverts, which points to problems "
                "found after merge.",
                basis="heuristic",
                action="Catch failures before merge",
                how="Review what the reverted changes had in common and add the missing check "
                "(test, review or staged rollout) to the merge path.",
                effort="M",
                anchor=anchor,
            )
        )
    people = aggregate.get("people") or {}
    recent = people.get("recent") or {}
    accounts, bus_factor = recent.get("author_accounts"), recent.get("bus_factor")
    if accounts:
        detail = (
            f"In the last year {accounts} author account(s) committed; the top account wrote "
            f"{_pct(recent.get('top_author_share'))} of commits, and "
            f"{people.get('active_last_90_days', 0)} were active in the final 90 days."
        )
        if bus_factor == 1:
            signals.append(
                Signal(
                    "team",
                    2,
                    "One person carries most of the work"
                    if accounts > 1
                    else "A single maintainer carries all of the work",
                    detail,
                    action="Reduce single-person dependency",
                    how="Pair a second engineer on the busiest areas, rotate ownership of "
                    "releases and on-call, and write down the operational knowledge that only "
                    "one person holds.",
                    effort="L",
                    anchor=anchor,
                )
            )
        elif bus_factor == 2:
            signals.append(
                Signal(
                    "team",
                    3,
                    "Knowledge is concentrated in two people",
                    detail,
                    action="Broaden ownership of the code",
                    how="Give a third engineer review duty and a share of changes in the areas "
                    "the top two contributors dominate.",
                    effort="M",
                    anchor=anchor,
                )
            )
        else:
            signals.append(
                Signal(
                    "team",
                    4 if (bus_factor or 0) < 4 else 5,
                    "Work is spread across several contributors",
                    detail,
                    anchor=anchor,
                )
            )
    inactive = people.get("inactive_author_line_share")
    if isinstance(inactive, (int, float)) and inactive >= 0.5:
        signals.append(
            Signal(
                "team",
                2,
                "Most of the code was written by people who are no longer active",
                f"{_pct(inactive)} of changed lines came from accounts with no commit in the last "
                "180 days of history. Aliases are not merged, so a changed e-mail can inflate "
                "this.",
                basis="heuristic",
                action="Recover knowledge of inherited code",
                how="Identify the areas the current team has not touched, schedule walkthroughs "
                "or characterization tests there, and document how they are deployed.",
                effort="L",
                anchor=anchor,
            )
        )
    return signals


def structure_signals(
    graph: Mapping[str, Any] | None,
    hotspots: Sequence[Mapping[str, Any]],
    knowledge: Mapping[str, Any] | None,
    hidden: Sequence[Mapping[str, Any]],
) -> list[Signal]:
    signals: list[Signal] = []
    modules = (graph or {}).get("modules") or []
    edges = (graph or {}).get("edges") or []
    cycles = (graph or {}).get("cycles") or []
    if edges:
        if cycles:
            largest = cycles[0]
            involved = sum(len(cycle) for cycle in cycles)
            signals.append(
                Signal(
                    "architecture",
                    2 if len(largest) >= 6 else 3,
                    "Modules depend on each other in a cycle",
                    f"{involved} of {len(modules)} modules sit in {len(cycles)} dependency "
                    f"cycle(s); the largest links {len(largest)} modules "
                    f"({', '.join(largest[:4])}{'…' if len(largest) > 4 else ''}). Cyclic modules "
                    "cannot be understood, tested or replaced on their own.",
                    action="Break the module dependency cycles",
                    how="Pick the weakest back-reference in the cycle (the edge with the fewest "
                    "imports), move the shared types into a lower-level module, and add a check "
                    "that keeps the dependency one-way.",
                    effort="L",
                    anchor="module-map",
                    examples=[
                        {
                            "path": f"{edge['source']} → {edge['target']}",
                            "detail": f"{edge['imports'] + edge['calls']} reference(s) against "
                            "the main direction"
                            + (
                                f", e.g. {edge['examples'][0]['from']}"
                                if edge.get("examples")
                                else ""
                            ),
                        }
                        for edge in sorted(
                            (e for e in edges if e.get("feedback")),
                            key=lambda e: e["imports"] + e["calls"],
                        )[:4]
                    ],
                )
            )
        else:
            signals.append(
                Signal(
                    "architecture",
                    5,
                    "Module dependencies flow one way",
                    f"{len(edges)} import relationships between {len(modules)} modules contain "
                    "no cycles.",
                    anchor="module-map",
                )
            )
    if hotspots:
        worst = hotspots[0]
        signals.append(
            Signal(
                "code",
                2 if len(hotspots) >= 5 else 3,
                "Complex files are also the most frequently changed",
                f"{len(hotspots)} file(s) combine high complexity with frequent change; "
                f"{worst['path']} changed {worst['recent_commits']} times in the last year with "
                f"a decision score of {worst['max_decision_score']}. This is where defects are "
                "most likely.",
                action="Stabilize the high-churn, high-complexity files first",
                how="Before refactoring, pin current behaviour with tests; then extract the "
                "most-edited branches into small functions. Work down the hotspot list.",
                effort="L",
                anchor="hotspots",
                examples=[
                    {
                        "path": row["path"],
                        "detail": f"{row['recent_commits']} changes; decision score "
                        f"{row['max_decision_score']}",
                    }
                    for row in hotspots[:3]
                ],
            )
        )
    solo = (knowledge or {}).get("single_author_modules") or []
    if solo:
        share = (knowledge or {}).get("single_author_loc_share") or 0.0
        signals.append(
            Signal(
                "team",
                2 if share >= 0.5 else 3,
                "Whole modules have effectively one author",
                f"{len(solo)} module(s) holding {_pct(share)} of source lines have 80% or more of "
                f"their changes from a single account (for example {solo[0]['id']}).",
                action="Add a second maintainer to single-author modules",
                how="For each listed module, assign a reviewer who then makes the next few "
                "changes there.",
                effort="M",
                anchor="module-map",
                examples=[
                    {"path": row["id"], "detail": f"{_pct(row['top_author_share'])} one author"}
                    for row in solo[:3]
                ],
            )
        )
    if len(hidden) >= 3:
        signals.append(
            Signal(
                "architecture",
                3,
                "Files in separate modules always change together",
                f"{len(hidden)} file pairs in different modules change together but have no "
                f"import link (for example {hidden[0]['left']} with {hidden[0]['right']}). This "
                "hints at duplicated logic or an implicit contract.",
                basis="heuristic",
                action="Make hidden couplings explicit",
                how="For each pair, check whether logic is duplicated or a shared schema is "
                "being edited by hand in two places; extract it or add a contract test.",
                effort="M",
                anchor="hotspots",
            )
        )
    return signals


def _priority_signals(priorities: Sequence[Mapping[str, Any]]) -> tuple[list[Signal], list[str]]:
    from codescan.renderers.priority_dashboard import priority_anchor

    signals: list[Signal] = []
    unmeasured: list[str] = []
    for item in priorities:
        metric_id = str(item.get("metric_id"))
        area = _area_for(metric_id)
        level = item.get("level")
        if item.get("kind") not in {None, "product"} or area is None:
            continue
        if not isinstance(level, int):
            unmeasured.append(f"{item.get('title')}: {item.get('summary')}")
            continue
        effort = next((e for prefix, e in _EFFORT.items() if metric_id.startswith(prefix)), "M")
        signals.append(
            Signal(
                area,
                level,
                str(item.get("title")),
                str(item.get("summary")),
                action=_ACTION_TITLES.get(metric_id, str(item.get("title"))),
                how=str(item.get("action") or ""),
                effort=effort,
                anchor=priority_anchor(metric_id),
                examples=[
                    {key: example.get(key) for key in ("path", "line", "detail")}
                    for example in (item.get("examples") or [])[:3]
                    if isinstance(example, dict)
                ],
            )
        )
    return signals, unmeasured


def _merge_duplicate_actions(signals: Sequence[Signal]) -> list[Signal]:
    """Metrics that prescribe the identical fix become one action."""
    merged: dict[tuple[str, str], Signal] = {}
    for signal in signals:
        key = (signal.area, signal.how or signal.title)
        if key not in merged:
            merged[key] = Signal(**{**asdict(signal), "examples": list(signal.examples)})
            continue
        kept = merged[key]
        if signal.level < kept.level:
            kept.level, kept.anchor = signal.level, signal.anchor
        kept.detail = f"{kept.detail} {signal.detail}"
        if kept.area == "code" and kept.anchor and kept.anchor.startswith("priority-maintain"):
            kept.title = "Functions are too complex, too long or too deeply nested"
            kept.action = "Simplify the most complex and longest functions"
    return list(merged.values())


def shop_profile(
    delivery: Mapping[str, Any] | None, hosted: Mapping[str, Any] | None
) -> list[dict[str, Any]]:
    """Plain-language tiles describing how the team appears to work."""
    aggregate = (delivery or {}).get("aggregate") or {}
    host = primary_hosted(hosted)
    pulls = (host or {}).get("pull_requests") or {}
    issues = (host or {}).get("issues") or {}
    tiles: list[dict[str, Any]] = []

    def tile(
        identifier: str,
        title: str,
        value: str,
        detail: str,
        tone: str = "neutral",
        basis: str = "measured",
    ) -> None:
        tiles.append(
            {
                "id": identifier,
                "title": title,
                "value": value,
                "detail": detail,
                "tone": tone,
                "basis": basis,
            }
        )

    integration = aggregate.get("integration") or {}
    if integration:
        labels = {
            "merge": "Branch and merge",
            "squash": "Squash-merge pull requests",
            "direct": "Direct to main",
            "mixed": "Mixed",
            "unknown": "Unknown",
        }
        tile(
            "integration",
            "How changes land",
            labels.get(str(integration.get("style")), "Unknown"),
            f"{integration.get('detail')} {_pct(integration.get('merge_share'))} of mainline "
            "commits are merges.",
            "warn" if integration.get("style") == "direct" else "neutral",
            "heuristic",
        )
    lifetime = aggregate.get("branch_lifetime") or {}
    if lifetime.get("measured_branches"):
        median_days, p90 = lifetime.get("median_days"), lifetime.get("p90_days")
        short = isinstance(median_days, (int, float)) and median_days <= 3
        long_tail = isinstance(p90, (int, float)) and p90 > 21
        tile(
            "branch-lifetime",
            "Feature branch lifetime",
            f"{_days(median_days)} median",
            f"90% merge within {_days(p90)}; longest {_days(lifetime.get('longest_days'))}, over "
            f"{lifetime['measured_branches']} merged branches. "
            + (
                "Short branches mean work is integrated continuously in small steps."
                if short and not long_tail
                else "Long-lived branches mean big-batch integration and late surprises."
                if long_tail
                else "Most work integrates within days."
            ),
            "warn" if long_tail else "good" if short else "ok",
        )
    if (pulls.get("cycle_time_hours") or {}).get("count"):
        cycle = pulls["cycle_time_hours"]
        tile(
            "pr-cycle",
            "Pull request cycle time",
            f"{_hours(cycle.get('median'))} median",
            f"From opening to merge across {cycle['count']} merged pull requests; 90% within "
            f"{_hours(cycle.get('p90'))}.",
            "neutral",
        )
        reviewed = pulls.get("independent_review_share")
        tile(
            "pr-review",
            "Independent review",
            f"{_pct(reviewed)} reviewed",
            f"{_pct(pulls.get('self_merged_without_review_share'))} of merged pull requests were "
            "merged by their own author with no review. "
            + (
                "Pull requests are used as a merge mechanism, not a review gate."
                if isinstance(reviewed, (int, float)) and reviewed < 0.2
                else ""
            ),
            "bad"
            if isinstance(reviewed, (int, float)) and reviewed < 0.2
            else "warn"
            if isinstance(reviewed, (int, float)) and reviewed < 0.6
            else "good",
        )
        size = pulls.get("merged_size_lines") or {}
        large = pulls.get("over_1000_lines_share")
        tile(
            "pr-size",
            "Pull request size",
            f"{size.get('median') or 0:,.0f} lines median",
            f"{_pct(large)} of merged pull requests change more than 1,000 lines.",
            "warn" if isinstance(large, (int, float)) and large > 0.25 else "ok",
        )
    if issues.get("total"):
        resolution = issues.get("resolution_days") or {}
        kinds = issues.get("by_kind") or {}
        tile(
            "issues",
            "Issue flow",
            f"{issues.get('open', 0)} open / {issues['total']} total",
            f"Median time to close {_days(resolution.get('median'))}. Labelled bugs: "
            f"{kinds.get('bug', 0)}; features: {kinds.get('feature', 0)}. "
            f"{_pct(issues.get('open_stale_share'))} of open issues are stale."
            if issues.get("open")
            else f"Median time to close {_days(resolution.get('median'))}. Labelled bugs: "
            f"{kinds.get('bug', 0)}; features: {kinds.get('feature', 0)}.",
            "ok",
        )
    cadence = aggregate.get("cadence") or {}
    if cadence:
        weekend, late = cadence.get("weekend_share") or 0.0, cadence.get("after_hours_share") or 0.0
        off_hours = weekend + late
        tile(
            "cadence",
            "Working rhythm",
            f"{_pct(cadence.get('active_week_share'))} of weeks active",
            f"{cadence.get('commits_per_active_week')} commits per active week; longest quiet gap "
            f"{_days(cadence.get('longest_gap_days'))}. {_pct(weekend)} of commits are on weekends "
            f"and {_pct(late)} outside 07:00–20:00. "
            + (
                "That much off-hours work suggests a side project, a distributed team or "
                "sustained crunch."
                if off_hours > 0.4
                else ""
            ),
            "warn" if off_hours > 0.4 else "neutral",
            "heuristic",
        )
    size = aggregate.get("commit_size") or {}
    if size.get("median_lines") is not None:
        tile(
            "commit-size",
            "Commit size",
            f"{size['median_lines']:,.0f} lines median",
            f"{_pct(size.get('over_500_lines_share'))} of commits change more than 500 lines.",
            "warn" if (size.get("over_500_lines_share") or 0) > 0.25 else "ok",
        )
    mix = aggregate.get("work_mix") or {}
    if mix:
        fix = mix.get("fix_share") or 0.0
        tile(
            "work-mix",
            "Fixes versus new work",
            f"{_pct(fix)} fixes",
            f"Share of commits whose subject reads as a fix; {_pct(mix.get('revert_share'))} are "
            f"reverts. {_pct(mix.get('conventional_subject_share'))} of subjects follow a "
            f"structured convention and {_pct(mix.get('issue_reference_share'))} reference an "
            "issue or pull request.",
            "warn" if fix > 0.4 else "neutral",
            "heuristic",
        )
    tests = aggregate.get("test_discipline") or {}
    if tests.get("source_commits"):
        share = tests.get("share") or 0.0
        tile(
            "tests",
            "Tests change with code",
            _pct(share),
            f"Of {tests['source_commits']} commits that change source code, this share also "
            "changes a test file.",
            "bad" if share < 0.1 else "warn" if share < 0.25 else "good" if share >= 0.4 else "ok",
            "heuristic",
        )
    ai = aggregate.get("ai_assistance") or {}
    if ai.get("ai_coauthored_commits"):
        tile(
            "ai",
            "AI-assisted commits",
            _pct(ai.get("share")),
            f"{ai['ai_coauthored_commits']} commits name an AI assistant as co-author. Review "
            "and test discipline matter more as this share grows.",
            "neutral",
        )
    people = aggregate.get("people") or {}
    recent = people.get("recent") or {}
    if recent.get("author_accounts"):
        bus = recent.get("bus_factor")
        tile(
            "people",
            "Who does the work",
            f"{bus} account(s) make half of commits" if bus else "Unknown",
            f"{recent['author_accounts']} author accounts in the last year; "
            f"{people.get('active_last_90_days', 0)} active in the final 90 days. Top account: "
            f"{_pct(recent.get('top_author_share'))} of commits.",
            "bad" if bus == 1 else "warn" if bus == 2 else "good",
        )
    releases = aggregate.get("releases") or {}
    if releases:
        tags = releases.get("tags") or 0
        tile(
            "releases",
            "Release cadence",
            f"{tags} tagged release(s)" if tags else "No release tags",
            (
                f"Median {_days(releases.get('median_days_between_tags'))} between tags; last tag "
                f"{_days(releases.get('days_since_last_tag'))} ago."
                if tags > 1
                else "Releases are not marked with Git tags, so cadence is not visible "
                "from history."
            ),
            "neutral",
            "measured",
        )
    branches = aggregate.get("open_branches") or {}
    if branches.get("total_branches") is not None:
        stale = branches.get("unmerged_over_90_days") or 0
        tile(
            "branches",
            "Unmerged branches",
            f"{branches.get('unmerged', 0)} unmerged",
            f"{stale} have had no commit in over 90 days. Based on refs present in this clone.",
            "warn" if stale >= 5 else "ok",
        )
    return tiles


def build_brief(
    priorities: Sequence[Mapping[str, Any]],
    *,
    delivery: Mapping[str, Any] | None = None,
    hosted: Mapping[str, Any] | None = None,
    module_graph: Mapping[str, Any] | None = None,
    hotspots: Sequence[Mapping[str, Any]] = (),
    knowledge: Mapping[str, Any] | None = None,
    hidden_coupling: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Roll graded evidence up into areas, strengths, risks and ordered actions."""
    metric_signals, unmeasured = _priority_signals(priorities)
    signals = [
        *metric_signals,
        *delivery_signals(delivery, hosted),
        *structure_signals(module_graph, hotspots, knowledge, hidden_coupling),
    ]
    areas = []
    levels: list[int] = []
    for area, title in AREAS:
        mine = sorted((s for s in signals if s.area == area), key=lambda s: s.level)
        if not mine:
            areas.append(
                {
                    "id": area,
                    "title": title,
                    "grade": None,
                    "level": None,
                    "headline": "Not measured in this scan",
                    "signals": 0,
                }
            )
            continue
        # The worst signal sets the grade; one more level of credit if most others are healthy.
        level = mine[0].level
        if len(mine) >= 3 and sum(s.level >= 4 for s in mine) / len(mine) >= 0.6:
            level = min(5, level + 1)
        levels.append(level)
        areas.append(
            {
                "id": area,
                "title": title,
                "grade": GRADES[level],
                "level": level,
                "headline": mine[0].title if mine[0].level <= 3 else mine[-1].title,
                "signals": len(mine),
            }
        )
    overall = None
    if levels:
        overall_level = max(1, min(round(sum(levels) / len(levels)), min(levels) + 2))
        overall = GRADES[overall_level]

    def order(signal: Signal) -> tuple[int, int, str]:
        return signal.level, _AREA_ORDER[signal.area], signal.title

    def public(signal: Signal) -> dict[str, Any]:
        return {
            "area": signal.area,
            "title": signal.title,
            "detail": signal.detail,
            "level": signal.level,
            "basis": signal.basis,
            "anchor": signal.anchor,
        }

    merged = _merge_duplicate_actions(signals)
    risks = sorted((s for s in merged if s.level <= 2), key=order)
    if len(risks) < 3:
        risks += sorted((s for s in merged if s.level == 3), key=order)[: 3 - len(risks)]
    strengths = sorted((s for s in signals if s.level >= 5), key=lambda s: _AREA_ORDER[s.area])
    if len(strengths) < 3:
        strengths += [s for s in signals if s.level == 4 and s.basis != "heuristic"][
            : 3 - len(strengths)
        ]
    actions = sorted((s for s in merged if s.level <= 3 and s.action), key=order)
    return {
        "version": CONTRACT_VERSION,
        "overall": {
            "grade": overall,
            "label": GRADE_LABELS.get(overall or "", "Not enough evidence to grade"),
            "areas_graded": len(levels),
            "areas_total": len(AREAS),
            "basis": "Heuristic roll-up: each area takes its worst graded signal, and the overall "
            "grade is the average of graded areas, held to within two steps of the weakest. "
            "Unmeasured areas are excluded, not assumed healthy.",
        },
        "areas": areas,
        "strengths": [public(s) for s in strengths[:6]],
        "risks": [public(s) for s in risks[:6]],
        "actions": [
            {
                "rank": rank,
                "title": signal.action,
                "why": signal.detail,
                "how": signal.how,
                "effort": signal.effort,
                "level": signal.level,
                "area": signal.area,
                "basis": signal.basis,
                "anchor": signal.anchor,
                "examples": signal.examples,
            }
            for rank, signal in enumerate(actions, 1)
        ],
        "shop_profile": shop_profile(delivery, hosted),
        "unmeasured": unmeasured,
    }
