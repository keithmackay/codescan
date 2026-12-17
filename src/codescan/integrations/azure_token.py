"""Shared lookup of the Azure DevOps personal access token."""

from __future__ import annotations

from dataclasses import dataclass

from codescan.env_file import credential

TOKEN_ENV = "ADO_TOKEN"


def azure_devops_token() -> str | None:
    """Return `ADO_TOKEN` from the environment or the saved credentials file, else None."""
    return credential(TOKEN_ENV)


@dataclass(frozen=True)
class PatScope:
    """One Azure DevOps personal access token scope CodeScan may ask for (read-only)."""

    label: str  # as shown in the PAT scope picker
    identifier: str  # OAuth scope name from Microsoft's REST reference
    required: bool
    learns: str  # what CodeScan learns with it
    collected: bool  # whether CodeScan reads that data today


# The one list behind the guided-flow PAT instructions and the documentation table.
ADO_PAT_SCOPES: tuple[PatScope, ...] = (
    PatScope(
        "Code: Read",
        "vso.code",
        True,
        "pull requests, their comment threads and repository metadata (also used to check the "
        "token)",
        True,
    ),
    PatScope(
        "Work Items: Read",
        "vso.work",
        True,
        "work-item types, dates and comment counts through a WIQL query and batch read",
        True,
    ),
)


def _not_collected(scope: PatScope) -> str:
    return "" if scope.collected else " CodeScan does not use it yet."


def pat_scope_lines(indent: str = "") -> tuple[str, ...]:
    """Plain-text "Required" and, when any exist, "Optional" scope groups."""
    lines: list[str] = []
    for title, required in (("Required", True), ("Optional", False)):
        group = [scope for scope in ADO_PAT_SCOPES if scope.required is required]
        if group:
            lines.append(f"{indent}{title}:")
            lines.extend(
                f"{indent}  - {scope.label} ({scope.identifier}): {scope.learns}.{_not_collected(scope)}"
                for scope in group
            )
    return tuple(lines)


def pat_scope_table() -> str:
    """The Markdown table embedded in docs/EXECUTIVE_BRIEF.md (a test keeps it in sync)."""
    rows = [
        "| Scope | Identifier | Required | What CodeScan learns | Collected today |",
        "|---|---|---|---|---|",
    ]
    rows.extend(
        f"| **{scope.label}** | `{scope.identifier}` | {'yes' if scope.required else 'optional'} "
        f"| {scope.learns} | {'yes' if scope.collected else 'no; CodeScan does not use it yet'} |"
        for scope in sorted(ADO_PAT_SCOPES, key=lambda item: not item.required)
    )
    return "\n".join(rows)
