"""Executive-brief signals and tiles from Azure DevOps pipeline and policy evidence.

Reads `hosted["azure_devops"]` (project-level aggregates from
`codescan.insights.ado_pipelines`) and each repository's `pipeline_evidence`. A
group that was not collected produces no signal and no tile, only a line under
"What this scan did not measure"; it is never treated as healthy or as zero.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import Any

from codescan.insights.brief import Signal, _days, _num, _pct, _share
from codescan.insights.thresholds import Thresholds, default_thresholds

ANCHOR = "shop-profile"
CI_EVIDENCE = "delivery.ci_evidence"
_GROUP_NAMES = {
    "branch-policies": "Default-branch merge gates",
    "pipelines": "Pipeline liveness and default-branch health",
    "tests": "Published test results",
    "approvals": "Approval gate waits",
    "deploys": "Deploy cadence estimate",
    "advanced-security": "Advanced Security enablement and alerts",
}


def _section(hosted: Mapping[str, Any] | None) -> Mapping[str, Any]:
    section = (hosted or {}).get("azure_devops")
    return section if isinstance(section, dict) else {}


def _groups(hosted: Mapping[str, Any] | None, group: str) -> list[tuple[str, Mapping[str, Any]]]:
    """(project label, group result) for every project where the group returned data."""
    found: list[tuple[str, Mapping[str, Any]]] = []
    for project in _section(hosted).get("projects") or []:
        result = (project.get("groups") or {}).get(group)
        if isinstance(result, dict) and result.get("status") in {"completed", "partial"}:
            found.append((str(project.get("label")), result))
    return found


def code_repositories(hosted: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    """Scanned Azure DevOps repositories that contain code.

    The local scan decides (`local.source_files`, added by the insight builder); without it,
    the repository's Azure DevOps size floor does.
    """
    rows = []
    for row in (hosted or {}).get("repositories") or []:
        evidence = row.get("pipeline_evidence")
        if row.get("provider") != "azure-devops" or not isinstance(evidence, dict):
            continue
        if evidence.get("status") != "completed":
            continue
        local = row.get("local")
        has_code = (
            (local.get("source_files") or 0) > 0
            if isinstance(local, dict)
            else bool(evidence.get("has_content"))
        )
        if has_code:
            rows.append(row)
    return rows


def _prefix(label: str, many: bool) -> str:
    return f"In {label}: " if many else ""


def _worst(signals: Sequence[Signal]) -> list[Signal]:
    """One signal per title across projects: the worst level wins."""
    kept: dict[str, Signal] = {}
    for signal in signals:
        if signal.title not in kept or signal.level < kept[signal.title].level:
            kept[signal.title] = signal
    return list(kept.values())


def _merge_gate_signal(hosted: Mapping[str, Any] | None, t: Thresholds) -> list[Signal]:
    rows = [
        (row, row["pipeline_evidence"].get("merge_gates"))
        for row in code_repositories(hosted)
        if isinstance(row["pipeline_evidence"].get("merge_gates"), dict)
    ]
    if not rows:
        return []
    total = len(rows)
    build = sum(bool(gates["build"]) for _, gates in rows)
    reviewers = sum(bool(gates["reviewers"]) for _, gates in rows)
    either = sum(bool(gates["build"] or gates["reviewers"]) for _, gates in rows)
    both = sum(bool(gates["build"] and gates["reviewers"]) for _, gates in rows)
    low, best = t.number("ado_policies.gated_share_low"), t.number("ado_policies.gated_share_best")
    detail = (
        f"Merging to the default branch requires a passing build in {build} of {total} scanned "
        f"Azure DevOps repositories with code and a reviewer in {reviewers}. These are branch "
        "policy settings; they show what Azure DevOps enforces, not how people behave."
    )
    target = (
        f"At least {_share(best)} of repositories with code require both a passing build and "
        "at least one reviewer to merge to the default branch."
    )
    if both / total >= best:
        return [Signal("delivery", 5, "Every default branch requires a build and a reviewer",
                       detail, anchor=ANCHOR, target=target)]  # fmt: skip
    if either / total >= low and both / total >= low:
        return [Signal("delivery", 4, "Most default branches require a build and a reviewer",
                       detail, anchor=ANCHOR, target=target)]  # fmt: skip
    ungated = either / total < low
    return [
        Signal(
            "delivery",
            2 if ungated else 3,
            "Default branches can be changed without a required build or review"
            if ungated
            else "Merge gates on default branches are incomplete",
            detail,
            action="Require a passing build and a reviewer to merge",
            how="On each repository's default branch, add a required Build validation policy "
            "for its main pipeline and a Minimum number of reviewers policy (at least 1, without "
            "letting authors approve their own changes); a project-level default-branch policy "
            "covers all repositories at once.",
            effort="S",
            anchor=ANCHOR,
            target=target,
            examples=[
                {
                    "path": row["path"],
                    "detail": "no required build or reviewer on the default branch",
                }
                for row, gates in rows
                if not (gates["build"] or gates["reviewers"])
            ][:4],
        )
    ]


def _coverage_signal(hosted: Mapping[str, Any] | None, t: Thresholds) -> list[Signal]:
    rows = [
        (row, row["pipeline_evidence"].get("pipelines"))
        for row in code_repositories(hosted)
        if isinstance(row["pipeline_evidence"].get("pipelines"), dict)
    ]
    if not rows:
        return []
    days = t.integer("ado_pipelines.silent_days")
    total = len(rows)
    active = [row for row, facts in rows if facts["ran_recently"] > 0]
    undefined = [row for row, facts in rows if facts["definitions"] == 0]
    configured = [row for row in undefined if (row.get("local") or {}).get("ci_configuration")]
    quiet = [row for row, facts in rows if facts["definitions"] and not facts["ran_recently"]]
    share = len(active) / total
    detail = (
        f"{len(active)} of {total} scanned Azure DevOps repositories with code have a pipeline "
        f"that ran in the last {days} days. {len(undefined)} have no pipeline definition"
        + (f" (CI configuration files exist in {len(configured)} of them)" if configured else "")
        + f", and {len(quiet)} have only pipelines that are disabled or have not run. A CI file "
        "in the repository proves nothing about runs; this is what Azure DevOps ran."
    )
    low = t.number("ado_pipelines.repo_active_share_low")
    best = t.number("ado_pipelines.repo_active_share_best")
    target = (
        f"At least {_share(best)} of repositories with code have a pipeline that ran in the last "
        f"{days} days."
    )
    if share >= best:
        return [Signal("delivery", 5, "Pipelines run for every repository with code", detail,
                       anchor=ANCHOR, target=target)]  # fmt: skip
    examples = [
        {"path": row["path"], "detail": "CI configuration files but no pipeline definition"}
        for row in configured
    ] + [
        {"path": row["path"], "detail": f"pipeline defined but no run in {days} days"}
        for row in quiet
    ]
    return [
        Signal(
            "delivery",
            2 if share < low else 3,
            "Pipelines do not run for every repository with code",
            detail,
            action="Run CI for every repository with code",
            how="Create or re-enable an Azure Pipelines definition for each listed repository, "
            "trigger it on pushes and pull requests to the default branch, and make it the "
            "required build in branch policy. Archive repositories that are no longer used.",
            effort="M",
            anchor=ANCHOR,
            examples=(
                examples
                + [
                    {"path": r["path"], "detail": "no pipeline definition"}
                    for r in undefined
                    if r not in configured
                ]
            )[:4],
            target=target,
        )
    ]


def _liveness_signals(hosted: Mapping[str, Any] | None, t: Thresholds) -> list[Signal]:
    found = _groups(hosted, "pipelines")
    many = len(found) > 1
    signals = []
    for label, result in found:
        live = result.get("liveness") or {}
        enabled, silent = live.get("enabled") or 0, live.get("silent") or 0
        if not enabled:
            continue
        days = live.get("silent_days")
        detail = _prefix(label, many) + (
            f"{silent} of {enabled} enabled pipelines have not run in {days} days "
            f"({live.get('never_ran', 0)} never ran). Disabled pipelines ({live.get('disabled', 0)}) "
            "are not counted."
        )
        target = f"Every enabled pipeline has run in the last {days} days."
        if not silent:
            signals.append(Signal("delivery", 5, "Every enabled pipeline has run recently",
                                  detail, anchor=ANCHOR, target=target))  # fmt: skip
            continue
        signals.append(
            Signal(
                "delivery",
                3 if silent / enabled >= t.number("ado_pipelines.silent_share_warn") else 4,
                "Some enabled pipelines no longer run",
                detail,
                basis="heuristic",
                action="Retire or revive silent pipelines",
                how="For each enabled pipeline with no recent run, either disable it or fix its "
                "trigger (branch filters after a master-to-main rename, path filters, a moved "
                "YAML file) so it guards its repository again.",
                effort="S",
                anchor=ANCHOR,
                target=target,
            )
        )
    return _worst(signals)


def _health_signals(hosted: Mapping[str, Any] | None, t: Thresholds) -> list[Signal]:
    found = [
        (label, result)
        for label, result in _groups(hosted, "pipelines")
        if result.get("source") == "analytics"
    ]
    many = len(found) > 1
    signals = []
    warn, high = (
        t.number("ado_pipelines.failed_share_warn"),
        t.number("ado_pipelines.failed_share_high"),
    )
    recovery_warn = t.number("ado_pipelines.recovery_days_warn")
    for label, result in found:
        health = result.get("default_branch") or {}
        runs = health.get("runs") or 0
        if runs < t.integer("ado_pipelines.min_runs"):
            continue
        failed = health.get("failed_share") or 0.0
        since = (result.get("window") or {}).get("from")
        detail = _prefix(label, many) + (
            f"{runs} runs on default branches across {health.get('pipelines')} pipelines since "
            f"{since}: {health.get('failed')} failed ({_pct(failed)}) and "
            f"{health.get('canceled')} were canceled. From Analytics, so failures deleted from "
            "the Build API are still counted."
        )
        target = f"No more than {_share(warn)} of default-branch runs fail."
        if failed > warn:
            signals.append(
                Signal(
                    "delivery",
                    2 if failed > high else 3,
                    "The default branch often fails its pipeline",
                    detail,
                    action="Keep the default branch green",
                    how="Require the pipeline to pass before merge, run the same checks on pull "
                    "requests, and fix or revert a red default branch before other work.",
                    effort="M",
                    anchor=ANCHOR,
                    target=target,
                )
            )
        else:
            signals.append(Signal("delivery", 5, "The default branch stays green", detail,
                                  anchor=ANCHOR, target=target))  # fmt: skip
        recovery = (health.get("recovery_days") or {}).get("median")
        stale = _days_since(
            health.get("oldest_unrecovered"), (result.get("window") or {}).get("to")
        )
        slow = isinstance(recovery, (int, float)) and recovery > recovery_warn
        if slow or (stale is not None and stale > recovery_warn):
            signals.append(
                Signal(
                    "delivery",
                    3,
                    "Broken default-branch builds stay broken",
                    _prefix(label, many)
                    + f"After a failed default-branch run, the median time to the pipeline's next "
                    f"success is {_days(recovery)}; {health.get('unrecovered_failures', 0)} "
                    "pipeline(s) are still failing"
                    + (f" (oldest since {health.get('oldest_unrecovered')})." if stale else "."),
                    action="Fix a red default branch the same day",
                    how="Alert the committer when the default branch fails, and fix or revert "
                    "within a working day instead of letting failures accumulate.",
                    effort="S",
                    anchor=ANCHOR,
                    target=f"A failed default-branch run is followed by a success within "
                    f"{_num(recovery_warn)} days.",
                )
            )
    return _worst(signals)


def _days_since(start: object, end: object) -> int | None:
    if not isinstance(start, str) or not isinstance(end, str):
        return None
    try:
        return (date.fromisoformat(end) - date.fromisoformat(start)).days
    except ValueError:
        return None


def _test_signals(hosted: Mapping[str, Any] | None, t: Thresholds) -> list[Signal]:
    found = _groups(hosted, "tests")
    many = len(found) > 1
    warn, high = (
        t.number("ado_tests.green_fail_share_warn"),
        t.number("ado_tests.green_fail_share_high"),
    )
    signals = []
    for label, result in found:
        rows = result.get("green_run_pipelines")
        if not isinstance(rows, list) or not rows:
            continue
        bad = [row for row in rows if (row.get("not_passed_share") or 0) > warn]
        target = (
            f"No pipeline's successful runs carry more than {_share(warn)} of tests that did not "
            "pass."
        )
        if not bad:
            signals.append(
                Signal(
                    "testing",
                    4,
                    "Published tests pass in successful pipeline runs",
                    _prefix(label, many)
                    + f"{len(rows)} pipelines publish enough test results to judge, and none "
                    f"ran green with more than {_share(warn)} of tests not passing.",
                    anchor=ANCHOR,
                    target=target,
                )
            )
            continue
        worst = bad[0]
        signals.append(
            Signal(
                "testing",
                2 if (worst.get("not_passed_share") or 0) > high else 3,
                "Failing tests do not fail the pipeline",
                _prefix(label, many) + f"{len(bad)} of {len(rows)} pipelines with at least "
                f"{t.integer('ado_tests.min_results')} test results in successful runs reported "
                f"success while more than {_share(warn)} of their tests did not pass (worst: "
                f"{_pct(worst.get('not_passed_share'))} of {worst.get('results'):,} results). "
                "Those tests are not enforced.",
                action="Make failing tests fail the pipeline",
                how="Set failTaskOnFailedTests on PublishTestResults (or remove continueOnError "
                "from the test step), fix or quarantine the failing tests, and require the "
                "pipeline in branch policy.",
                effort="M",
                anchor=ANCHOR,
                target=target,
            )
        )
    return _worst(signals)


def _approval_signals(hosted: Mapping[str, Any] | None, t: Thresholds) -> list[Signal]:
    found = _groups(hosted, "approvals")
    many = len(found) > 1
    pending_warn = t.number("ado_approvals.pending_days_warn")
    wait_warn = t.number("ado_approvals.wait_hours_warn")
    signals = []
    for label, result in found:
        oldest = (result.get("pending_age_days") or {}).get("max")
        wait = (result.get("gate_wait_hours") or {}).get("median")
        old = isinstance(oldest, (int, float)) and oldest > pending_warn
        slow = isinstance(wait, (int, float)) and wait > wait_warn
        if not (old or slow):
            continue
        signals.append(
            Signal(
                "delivery",
                3,
                "Deployment approvals hold releases for days",
                _prefix(label, many)
                + f"{result.get('pending', 0)} approvals are pending (oldest {_days(oldest)}); "
                f"in {result.get('runs_with_approval', 0)} of {result.get('sampled_runs', 0)} "
                f"sampled runs an approval gate waited a median {_days((wait or 0) / 24)}. Run "
                "durations include these waits, so they are not build speed.",
                action="Shorten approval waits",
                how="Name a backup approver for each environment, set an approval timeout, and "
                "replace approvals on low-risk environments with automated checks.",
                effort="S",
                anchor=ANCHOR,
                target=f"No approval stays pending more than {_num(pending_warn)} days and the "
                f"median gate wait is {_num(wait_warn)} hours or less.",
            )
        )
    return _worst(signals)


def _security_signals(hosted: Mapping[str, Any] | None) -> list[Signal]:
    enabled = [
        (row, evidence)
        for row in code_repositories(hosted)
        if isinstance(evidence := row["pipeline_evidence"].get("advanced_security"), dict)
        and evidence.get("state") == "enabled"
        and isinstance(evidence.get("alerts"), dict)
        and evidence["alerts"].get("status") in {"completed", "partial"}
    ]
    if not enabled:
        return []
    severity: dict[str, int] = {}
    for _, evidence in enabled:
        for name, count in (evidence["alerts"].get("open_by_severity") or {}).items():
            severity[name] = severity.get(name, 0) + int(count)
    critical, high = severity.get("critical", 0), severity.get("high", 0)
    detail = (
        f"Advanced Security is enabled on {len(enabled)} scanned repositories with code; they "
        f"have {critical} open critical and {high} open high-severity alerts "
        f"({sum(severity.values())} open in all)."
    )
    target = "No open critical or high-severity Advanced Security alerts."
    if not (critical or high):
        return [Signal("security", 4, "No open high-severity Advanced Security alerts", detail,
                       anchor=ANCHOR, target=target)]  # fmt: skip
    return [
        Signal(
            "security",
            2 if critical else 3,
            "Advanced Security reports open high-severity alerts",
            detail,
            action="Resolve open Advanced Security alerts",
            how="Triage critical and high alerts first: rotate exposed secrets, upgrade "
            "vulnerable dependencies and fix flagged code, then dismiss false positives with a "
            "reason.",
            effort="M",
            anchor=ANCHOR,
            target=target,
        )
    ]


def pipeline_signals(
    hosted: Mapping[str, Any] | None, thresholds: Thresholds | None = None
) -> list[Signal]:
    """Graded signals from the Azure DevOps groups that returned data."""
    if not _section(hosted):
        return []
    t = thresholds or default_thresholds()
    builders: tuple[Callable[[], list[Signal]], ...] = (
        lambda: _merge_gate_signal(hosted, t),
        lambda: _coverage_signal(hosted, t),
        lambda: _liveness_signals(hosted, t),
        lambda: _health_signals(hosted, t),
        lambda: _test_signals(hosted, t),
        lambda: _approval_signals(hosted, t),
        lambda: _security_signals(hosted),
    )
    return [signal for build in builders for signal in build()]


def annotate_ci_evidence(
    signals: Sequence[Signal], hosted: Mapping[str, Any] | None, thresholds: Thresholds | None
) -> None:
    """Put the hosted run evidence next to the static CI-configuration finding."""
    from codescan.renderers.priority_dashboard import priority_anchor

    rows = [
        row["pipeline_evidence"]["pipelines"]
        for row in code_repositories(hosted)
        if isinstance(row["pipeline_evidence"].get("pipelines"), dict)
    ]
    if not rows:
        return
    days = (thresholds or default_thresholds()).integer("ado_pipelines.silent_days")
    active = sum(facts["ran_recently"] > 0 for facts in rows)
    note = (
        f" Azure DevOps shows pipelines that ran in the last {days} days for {active} of "
        f"{len(rows)} scanned repositories with code; see the pipeline evidence under How the "
        "team works."
    )
    anchor = priority_anchor(CI_EVIDENCE)
    for signal in signals:
        if signal.anchor == anchor and note not in signal.detail:
            signal.detail += note


def unmeasured_notes(hosted: Mapping[str, Any] | None) -> list[str]:
    """Pipeline and policy groups that were not collected, with the scope that would enable them."""
    notes: dict[str, None] = {}
    for project in _section(hosted).get("projects") or []:
        for group, result in (project.get("groups") or {}).items():
            if not isinstance(result, dict):
                continue
            title = _GROUP_NAMES.get(group, group)
            if result.get("status") == "unavailable":
                scope = result.get("missing_scope")
                notes[
                    f"{title} (Azure DevOps): {result.get('reason')}"
                    + (f" Grant {scope} to collect it." if scope else "")
                ] = None
            elif result.get("status") == "partial" and result.get("reason"):
                notes[f"{title} (Azure DevOps) is partial: {result['reason']}"] = None
    if any(
        isinstance(row.get("pipeline_evidence"), dict)
        and row["pipeline_evidence"].get("status") == "not_collected"
        for row in (hosted or {}).get("repositories") or []
    ):
        notes[
            "Pipeline runs, merge gates, test results and security alerts (GitHub): not collected; "
            "CodeScan reads them for Azure DevOps only so far."
        ] = None
    return list(notes)


def pipeline_tiles(
    hosted: Mapping[str, Any] | None, thresholds: Thresholds | None = None
) -> list[dict[str, Any]]:
    """Informational tiles for How the team works; one project's numbers per tile."""
    t = thresholds or default_thresholds()
    tiles: list[dict[str, Any]] = []

    def tile(identifier: str, title: str, value: str, detail: str, tone: str, basis: str) -> None:
        tiles.append({"id": identifier, "title": title, "value": value, "detail": detail,
                      "tone": tone, "basis": basis})  # fmt: skip

    many = len(_section(hosted).get("projects") or []) > 1
    for label, result in _groups(hosted, "branch-policies"):
        gates = [
            row["pipeline_evidence"]["merge_gates"]
            for row in code_repositories(hosted)
            if row["pipeline_evidence"].get("project") == label
            and isinstance(row["pipeline_evidence"].get("merge_gates"), dict)
        ]
        build = sum(bool(g["build"]) for g in gates)
        approvers = [g["minimum_approvers"] for g in gates if g.get("minimum_approvers")]
        tile(
            "ado-merge-gates",
            "Merge gates",
            f"{build} of {len(gates)} require a build",
            _prefix(label, many)
            + f"{sum(bool(g['reviewers']) for g in gates)} of {len(gates)} scanned repositories "
            "with code require a reviewer"
            + (f" (at least {min(approvers)} approver(s))" if approvers else "")
            + f". Project-wide, builds are required on {result.get('build_required_any_size')} of "
            f"{result.get('repositories_with_default_branch')} default branches and on "
            f"{result.get('build_required')} of {result.get('repositories_with_content')} "
            f"repositories with content; reviewers on {result.get('reviewers_required_any_size')}.",
            "good" if gates and build == len(gates) else "warn" if build else "bad",
            "measured",
        )
    for label, result in _groups(hosted, "pipelines"):
        live = result.get("liveness") or {}
        kinds = result.get("process_types") or {}
        kind_text = (
            f" ({kinds.get('yaml', 0)} YAML, {kinds.get('classic', 0)} classic)" if kinds else ""
        )
        tile(
            "ado-ci-liveness",
            "CI pipelines",
            f"{live.get('ran_within_90_days', 0)} of {live.get('enabled', 0)} ran in 90 days",
            _prefix(label, many)
            + f"{live.get('definitions', 0)} pipeline definitions{kind_text} on "
            f"{result.get('repositories_with_pipelines', 0)} repositories; "
            f"{live.get('ran_within_30_days', 0)} enabled pipelines ran in the last 30 days and "
            f"{live.get('never_ran', 0)} never ran; disabled: {live.get('disabled', 0)}. "
            f"{result.get('pull_request_runs', 0)} of {result.get('runs', 0)} runs in the window "
            "were pull-request validation runs.",
            "good" if not live.get("silent") else "warn",
            "measured",
        )
        tiles.append(_health_tile(label, result, many, t))
    for label, result in _groups(hosted, "tests"):
        rows = result.get("green_run_pipelines")
        warn = t.number("ado_tests.green_fail_share_warn")
        bad = (
            sum((row.get("not_passed_share") or 0) > warn for row in rows)
            if isinstance(rows, list)
            else None
        )
        tile(
            "ado-tests",
            "Published test results",
            f"{result.get('pipelines_publishing', 0)} pipelines publish tests",
            _prefix(label, many) + f"{result.get('results', 0):,} results in the last year, "
            f"{_pct(result.get('pass_share'))} passed; last published "
            f"{result.get('last_publish') or 'never'}. "
            + (
                f"{bad} pipeline(s) ran green with more than {_share(warn)} of tests not passing."
                if bad is not None
                else "Whether failing tests ran in green runs needs Test Management (Read)."
            ),
            "bad" if bad else "neutral" if bad is None else "good",
            "measured",
        )
    for label, result in _groups(hosted, "approvals"):
        wait = result.get("gate_wait_hours") or {}
        runs = next((r for lab, r in _groups(hosted, "pipelines") if lab == label), {})
        tile(
            "ado-approvals",
            "Deployment approvals",
            f"{result.get('pending', 0)} pending",
            _prefix(label, many)
            + f"Oldest pending {_days((result.get('pending_age_days') or {}).get('max'))}. "
            f"Approval gates appeared in {result.get('runs_with_approval', 0)} of "
            f"{result.get('sampled_runs', 0)} sampled runs and waited a median "
            f"{_days((wait.get('median') or 0) / 24) if wait.get('count') else 'unknown'}. "
            + (
                f"{runs.get('runs_over_24_hours', 0)} of {runs.get('runs', 0)} runs took over 24 "
                "hours including these waits, so run duration is not build speed."
                if runs
                else "Run durations include these waits and are not build speed."
            ),
            "warn"
            if (wait.get("median") or 0) > t.number("ado_approvals.wait_hours_warn")
            else "neutral",
            "measured",
        )
    for label, result in _groups(hosted, "deploys"):
        windows = result.get("windows") or {}
        ninety = windows.get("last_90_days") or {}
        tile(
            "ado-deploys",
            "Deploy cadence (estimate)",
            f"about {result.get('deploy_days_per_week_90_days', 0)} deploy days a week",
            _prefix(label, many)
            + f"{ninety.get('runs', 0)} runs with a succeeded deploy task on {ninety.get('days', 0)} "
            f"days in the last 90 days; {(windows.get('last_365_days') or {}).get('runs', 0)} in "
            "a year. Based on Microsoft deploy task names; script deploys are missed and the "
            "target environment is unknown.",
            "neutral",
            "heuristic",
        )
    for label, result in _groups(hosted, "advanced-security"):
        enabled = result.get("enabled") or 0
        tile(
            "ado-advanced-security",
            "Advanced Security",
            f"Enabled on {enabled} of {result.get('repositories_known', 0)}"
            if enabled
            else "Not enabled",
            _prefix(label, many)
            + (
                "Secret, dependency and code-scanning alerts are counted for enabled "
                "repositories only."
                if enabled
                else "GitHub Advanced Security for Azure DevOps is off for every repository in "
                "the project, so it reports no alerts. That is not the same as zero findings."
            ),
            "neutral",
            "measured",
        )
    return tiles


def _health_tile(
    label: str, result: Mapping[str, Any], many: bool, t: Thresholds
) -> dict[str, Any]:
    health = result.get("default_branch") or {}
    runs = health.get("runs") or 0
    failed = health.get("failed_share")
    counts = f"{health.get('failed', 0)} failed, {health.get('canceled', 0)} canceled"
    if result.get("source") != "analytics":
        # The Build API deletes most runs after 10 to 30 days but keeps a few per branch for
        # longer, so neither a window start nor a share would mean anything.
        return {
            "id": "ado-default-branch",
            "title": "Default branch health",
            "value": f"{runs} retained runs" if runs else "No retained default-branch runs",
            "detail": _prefix(label, many)
            + f"Analytics was not available, so only the default-branch runs the Build API still "
            f"keeps were read ({counts}). It deletes most runs after 10 to 30 days, failures "
            "included, so this is not a pass rate.",
            "tone": "neutral",
            "basis": "measured",
        }
    window = result.get("window") or {}
    months = health.get("months") or []
    per_month = round(runs / len(months)) if months else 0
    recovery = (health.get("recovery_days") or {}).get("median")
    return {
        "id": "ado-default-branch",
        "title": "Default branch health",
        "value": f"{_pct(failed)} of runs failed" if runs else "No default-branch runs",
        "detail": _prefix(label, many)
        + f"{runs} runs on default branches since {window.get('from') or 'the window start'} "
        f"(about {per_month} a month in active months): {counts}"
        + (
            f"; median time from a failure to the next success {_days(recovery)}"
            if recovery is not None
            else ""
        )
        + ". From Analytics, which keeps runs the Build API deletes.",
        "tone": "neutral"
        if not runs
        else "warn"
        if (failed or 0) > t.number("ado_pipelines.failed_share_warn")
        else "good",
        "basis": "measured",
    }
