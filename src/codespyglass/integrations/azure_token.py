"""Shared lookup of the Azure DevOps personal access token."""

from __future__ import annotations

from dataclasses import dataclass

from codespyglass.env_file import credential

TOKEN_ENV = "ADO_TOKEN"


def azure_devops_token() -> str | None:
    """Return `ADO_TOKEN` from the environment or the saved credentials file, else None."""
    return credential(TOKEN_ENV)


@dataclass(frozen=True)
class PatScope:
    """One Azure DevOps personal access token scope CodeSpyglass may ask for (read-only)."""

    label: str  # as shown in the PAT scope picker
    identifier: str  # OAuth scope name from Microsoft's REST reference
    required: bool
    learns: str  # what CodeSpyglass learns, or could learn, with it
    collected: bool  # whether CodeSpyglass reads that data today
    recommended: bool = False  # optional scopes only: the ones worth ticking first
    needs: str = ""  # licence or role the data depends on
    brief: str = ""  # one-line benefit for the terminal prompt (recommended scopes)

    @property
    def tier(self) -> str:
        if self.required:
            return "Required"
        return "Recommended optional" if self.recommended else "Optional"


# The one list behind the guided-flow PAT instructions and the documentation tables.
# Every optional scope is read-only. Those marked collected feed the Azure DevOps pipeline
# and policy evidence (codespyglass.insights.ado_pipelines); the rest change no report yet.
ADO_PAT_SCOPES: tuple[PatScope, ...] = (
    PatScope(
        "Code (Read)",
        "vso.code",
        True,
        "pull requests, their comment threads, repository metadata and branch policies (whether "
        "each default branch requires a build or a reviewer; also used to check the token)",
        True,
        needs="read access to the repositories",
    ),
    PatScope(
        "Work Items (Read)",
        "vso.work",
        True,
        "work-item types, dates and comment counts through a WIQL query and batch read",
        True,
        needs="project member",
    ),
    PatScope(
        "Build (Read)",
        "vso.build",
        False,
        "which pipelines exist and when each last ran, recent run outcomes when Analytics is not "
        "granted, pending approvals and approval-gate waits from a sample of run timelines "
        "(counts, dates and durations only)",
        True,
        recommended=True,
        needs="build read permission",
        brief="which pipelines really run, and approval waits",
    ),
    PatScope(
        "Analytics (Read)",
        "vso.analytics",
        False,
        "default-branch run outcomes kept after Build retention deletes them (failed share, "
        "time from a failure to the next success), deploy-task runs as a cadence estimate, and "
        "test totals when Test Management is not granted",
        True,
        recommended=True,
        needs="View Analytics permission and Basic access; the pipeline and test data sets are "
        "preview API versions",
        brief="default-branch pass rate and recovery time beyond Build retention, deploy cadence",
    ),
    PatScope(
        "Advanced Security (Read)",
        "vso.advsec",
        False,
        "whether Advanced Security is enabled, and open alert counts by severity, state and type "
        "where it is (not enabled is reported as such, never as zero alerts)",
        True,
        needs="GitHub Advanced Security for Azure DevOps (paid) and permission to view alerts; "
        "Microsoft flags this scope as high privilege",
    ),
    PatScope(
        "Test Management (Read)",
        "vso.test",
        False,
        "pipeline-published test totals and pass share per pipeline, including pipelines whose "
        "successful runs carry failing tests (never test names)",
        True,
        recommended=True,
        needs="Test Plans licence only to author plans and suites; pipeline-published results "
        "were readable without one (seen live on 2026-12-17)",
        brief="whether failing tests actually fail the pipeline",
    ),
    PatScope(
        "Release (Read)",
        "vso.release",
        False,
        "deployment frequency and success rate, only where classic release pipelines are used",
        False,
        needs="classic release pipelines in use",
    ),
    PatScope(
        "Project and Team (Read)",
        "vso.project",
        False,
        "team count and project visibility",
        False,
        needs="project member",
    ),
    PatScope(
        "Packaging (Read)",
        "vso.packaging",
        False,
        "internal package feeds and their upstream sources",
        False,
        needs="feed reader role",
    ),
    PatScope(
        "Wiki (Read)",
        "vso.wiki",
        False,
        "whether a project or code wiki exists",
        False,
        needs="read access to the wiki",
    ),
    PatScope(
        "Agent Pools (Read)",
        "vso.agentpools",
        False,
        "whether builds use Microsoft-hosted or self-hosted agents",
        False,
        needs="agent pool read access",
    ),
)

SKIP_SCOPES_NOTE = (
    "Do not tick Pull Request Threads (vso.threads_full): Code (Read) already reads threads and "
    "that scope adds write access. Do not tick Audit Log (vso.auditlog): admin-only and "
    "identity-heavy, and CodeSpyglass does not use it. CodeSpyglass never needs a Read & write, Manage "
    "or Full access option."
)
NO_EFFECT_NOTE = (
    "Optional scopes marked as used add pipeline, test, approval and security evidence when "
    "they are granted; without them the brief lists that evidence as not collected and grades "
    "nothing from it. The others change nothing in today's reports. Least privilege remains "
    "the recommendation: tick only what you want collected."
)
README_SCOPES_POINTER = (
    'Further optional scopes are listed in the README section "Azure DevOps (ADO) repositories".'
)


def _not_collected(scope: PatScope) -> str:
    return "" if scope.collected else " CodeSpyglass does not use it yet."


def pat_scope_lines(indent: str = "") -> tuple[str, ...]:
    """Short plain-text prompt: required scopes, the recommended optional ones, a pointer."""
    required = [scope for scope in ADO_PAT_SCOPES if scope.required]
    recommended = [scope for scope in ADO_PAT_SCOPES if scope.recommended and not scope.required]
    lines: list[str] = [f"{indent}Required:"]
    lines.extend(
        f"{indent}  - {scope.label} ({scope.identifier}): {scope.learns}." for scope in required
    )
    if recommended:
        lines.append(
            f"{indent}Recommended optional (read-only; each adds pipeline evidence, and a missing "
            "one is reported as not collected):"
        )
        lines.extend(
            f"{indent}  - {scope.label} ({scope.identifier}): {scope.brief or scope.learns}."
            for scope in recommended
        )
    if any(not scope.required and not scope.recommended for scope in ADO_PAT_SCOPES):
        lines.append(f"{indent}{README_SCOPES_POINTER}")
    return tuple(lines)


def pat_scope_table() -> str:
    """The Markdown table embedded in the README and docs/EXECUTIVE_BRIEF.md (tests keep both in sync)."""
    rows = [
        "| Scope | Identifier | Tier | What CodeSpyglass learns, or could learn | Needs | Used by CodeSpyglass today |",
        "|---|---|---|---|---|---|",
    ]
    order = {"Required": 0, "Recommended optional": 1, "Optional": 2}
    rows.extend(
        f"| **{scope.label}** | `{scope.identifier}` | {scope.tier} | {scope.learns} "
        f"| {scope.needs or 'none noted'} "
        f"| {'yes' if scope.collected else 'no; CodeSpyglass does not use it yet'} |"
        for scope in sorted(ADO_PAT_SCOPES, key=lambda item: order[item.tier])
    )
    return "\n".join(rows)
