"""Seed-protected developer activity grouped by pseudonymous IDs."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from codespyglass.identity_crypto import developer_id
from codespyglass.identity_mapping import IdentityMapping
from codespyglass.models import Evidence, Finding


def analyze_developer_activity(
    root: Path,
    seed: str,
    since: str | None = None,
    until: str | None = None,
    identity_mapping: IdentityMapping | None = None,
) -> tuple[
    list[Finding], dict[str, dict[str, str | int]], Literal["completed", "partial", "skipped"]
]:
    try:
        window_args = [f"--since={since}T00:00:00Z"] if since else []
        if until:
            window_args.append(f"--until={until}T23:59:59Z")
        result = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "log",
                *window_args,
                "--format=%an%x1f%ae%x1f%cI",
                "--numstat",
            ],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return [], {}, "partial"
    if result.returncode:
        return [], {}, "skipped"

    authors: dict[str, dict[str, Any]] = {}
    current: dict[str, Any] | None = None
    current_year: str | None = None
    for line in result.stdout.splitlines():
        if "\x1f" in line:
            parts = line.split("\x1f", 2)
            if len(parts) == 3:
                name, email, authored_at = parts
                author_pair = (name.strip().casefold(), email.strip().casefold())
                canonical_name, canonical_email = (identity_mapping or {}).get(
                    author_pair, (name, email)
                )
                identifier = developer_id(canonical_name, canonical_email, seed)
                try:
                    parsed_date = datetime.fromisoformat(authored_at)
                except ValueError:
                    current_year = None
                    normalized_date = authored_at
                else:
                    if parsed_date.tzinfo is not None and parsed_date.utcoffset() is not None:
                        parsed_date = parsed_date.astimezone(UTC)
                        normalized_date = parsed_date.isoformat().replace("+00:00", "Z")
                        current_year = str(parsed_date.year)
                    else:
                        normalized_date = authored_at
                        current_year = None
                current = authors.setdefault(
                    identifier,
                    {
                        "name": canonical_name,
                        "email": canonical_email,
                        "aliases": set(),
                        "commits": 0,
                        "additions": 0,
                        "deletions": 0,
                        "files_changed": 0,
                        "first_seen": normalized_date,
                        "last_seen": normalized_date,
                        "activity_by_year": {},
                    },
                )
                current["aliases"].add((name, email))
                current["commits"] += 1
                current["first_seen"] = min(current["first_seen"], normalized_date)
                current["last_seen"] = max(current["last_seen"], normalized_date)
                if current_year is not None:
                    year_activity = current["activity_by_year"].setdefault(
                        current_year, {"commits": 0, "files_changed": 0}
                    )
                    year_activity["commits"] += 1
        elif current is not None and "\t" in line:
            fields = line.split("\t", 2)
            if len(fields) == 3:
                added, removed, _filename = fields
                if added.isdigit():
                    current["additions"] += int(added)
                if removed.isdigit():
                    current["deletions"] += int(removed)
                current["files_changed"] += 1
                if current_year is not None:
                    current["activity_by_year"][current_year]["files_changed"] += 1

    total_commits = sum(int(author["commits"]) for author in authors.values())
    identity_map: dict[str, dict[str, str | int]] = {}
    activity_rows: list[str] = []
    for identifier, author in sorted(authors.items()):
        commits = int(author["commits"])
        share = commits / total_commits if total_commits else 0
        yearly = author["activity_by_year"]
        yearly_summary = "; ".join(
            f"{year}: {values['commits']} commit(s), {values['files_changed']} file change(s)"
            for year, values in sorted(yearly.items())
        )
        activity_rows.append(
            f"{identifier}: {commits} commit(s), {share:.0%} of activity, "
            f"{author['files_changed']} file change(s), +{author['additions']}/-{author['deletions']} lines"
            f"; dates {author['first_seen']} to {author['last_seen']}"
            + (f"; by year {yearly_summary}" if yearly_summary else "")
        )
        identity_map[identifier] = {
            "name": str(author["name"]),
            "email": str(author["email"]),
            "commits": commits,
            "files_changed": int(author["files_changed"]),
            "additions": int(author["additions"]),
            "deletions": int(author["deletions"]),
            "activity_by_year": json.dumps(yearly, sort_keys=True, separators=(",", ":")),
            "aliases": json.dumps(
                sorted(author["aliases"]), ensure_ascii=False, separators=(",", ":")
            ),
        }
    if not authors:
        return [], {}, "completed"

    finding = Finding(
        id="GIT-DEVELOPER-ACTIVITY-001",
        category="developer_activity",
        title="Developer activity by pseudonymous ID",
        summary="Detailed local Git activity is grouped by seed-scoped pseudonymous IDs.",
        evidence=[Evidence(kind="developer_activity", detail=row) for row in activity_rows],
        limitations=[
            "Commit and line-change counts do not measure productivity, code quality, or individual contribution value.",
            "Identity grouping depends on exact author name/email pairs; aliases are not merged automatically.",
            "Only locally available Git history is included; shallow clones may omit activity.",
        ],
    )
    return [finding], identity_map, "completed"
