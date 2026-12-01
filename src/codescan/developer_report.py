"""Bounded, pseudonymous author activity across exact local Git worktrees.

The public report never contains author names, email addresses, or commit IDs.
Decoder records are returned separately for an explicitly requested private export.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from codescan.discovery import is_excluded_path
from codescan.identity_crypto import developer_id
from codescan.identity_mapping import AuthorPair, IdentityMapping
from codescan.models import Evidence, Finding
from codescan.repository_activity import (
    GIT_TIMEOUT_SECONDS,
    HISTORY_COMMIT_LIMIT,
    MAX_GIT_OUTPUT_BYTES,
    MAX_REPOSITORIES,
    TOTAL_TIMEOUT_SECONDS,
    _git,
    _GitResult,
    _repository_path,
    _requested_date,
)

MAX_DEVELOPERS = 10_000
MAX_AREA_RECORDS = 100_000
MAX_TIMELINE_RECORDS = 100_000
MAX_REPOSITORY_DEVELOPER_RECORDS = 100_000
MAX_IDENTITY_FIELD_LENGTH = 1_024
MAX_AUTHOR_ALIASES = 20_000
MAX_PATH_LENGTH = 4_096
_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
_COUNTERS = ("commits", "file_change_entries", "additions", "deletions", "binary_file_entries")


@dataclass(frozen=True)
class DeveloperCollection:
    report: dict[str, Any]
    decoder_records: list[dict[str, Any]] = field(default_factory=list, repr=False)
    identity_map: dict[str, dict[str, str | int]] = field(default_factory=dict, repr=False)
    findings: list[Finding] = field(default_factory=list)


def _counts() -> dict[str, int]:
    return dict.fromkeys(_COUNTERS, 0)


def _safe_path(value: str, *, allow_root: bool = False) -> str | None:
    """Keep only portable relative paths; never publish control-bearing Git paths."""
    if value == "." and allow_root:
        return value
    if (
        not value
        or len(value) > MAX_PATH_LENGTH
        or "\\" in value
        or any(unicodedata.category(character).startswith("C") for character in value)
    ):
        return None
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in value.split("/")):
        return None
    if re.match(r"^[A-Za-z]:", value):
        return None
    return path.as_posix()


def _within(path: str, parent: str) -> bool:
    return parent == "." or path == parent or path.startswith(parent + "/")


def _normal_pair(name: str, email: str) -> AuthorPair:
    return name.strip().casefold(), email.strip().casefold()


def _area(path: str, repository: str, projects: Sequence[str]) -> str:
    owners = [repository, *(project for project in projects if _within(path, project))]
    base = (
        max(owners, key=lambda value: (len(PurePosixPath(value).parts), value))
        if owners
        else repository
    )
    remainder = path if base == "." else path[len(base) + 1 :]
    directories = PurePosixPath(remainder).parts[:-1][:2]
    suffix = "/".join(directories) if directories else "(root files)"
    return suffix if base == "." else base + "/" + suffix


class _Accumulator:
    def __init__(
        self,
        key: bytes,
        mapping: IdentityMapping,
        projects: Sequence[str],
        excludes: tuple[str, ...],
        excluded_paths: Sequence[str],
    ) -> None:
        self.key = key
        self.mapping = mapping
        self.projects = projects
        self.excludes = excludes
        self.excluded_paths = excluded_paths
        self.developers: dict[str, dict[str, Any]] = {}
        self.timeline: dict[tuple[str, str, str], int] = {}
        self.repository_developers: dict[tuple[str, str], dict[str, int]] = {}
        self.areas: dict[tuple[str, str, str], dict[str, int]] = {}
        self.totals = _counts()
        self.alias_count = 0
        self.alias_limit_reached = False

    def excluded(self, path: str) -> bool:
        return is_excluded_path(path, self.excludes) or any(
            _within(path, excluded) for excluded in self.excluded_paths
        )

    def author(
        self, name: str, email: str, repository: str, sha: str, timestamp: str
    ) -> str | None:
        original = (name.strip(), email.strip())
        canonical = self.mapping.get(_normal_pair(*original), original)
        token = hmac.new(
            self.key, "\0".join(_normal_pair(*canonical)).encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if token not in self.developers:
            if len(self.developers) >= MAX_DEVELOPERS:
                return None
            self.developers[token] = {
                **_counts(),
                "name": canonical[0],
                "email": canonical[1],
                "aliases": set(),
                "repositories": set(),
                "sample_commits": [],
                "activity_by_year": {},
                "first_commit_at": timestamp,
                "last_commit_at": timestamp,
            }
        developer = self.developers[token]
        if original not in developer["aliases"]:
            if self.alias_count < MAX_AUTHOR_ALIASES:
                developer["aliases"].add(original)
                self.alias_count += 1
            else:
                self.alias_limit_reached = True
        developer["repositories"].add(repository)
        developer["first_commit_at"] = min(developer["first_commit_at"], timestamp)
        developer["last_commit_at"] = max(developer["last_commit_at"], timestamp)
        if len(developer["sample_commits"]) < 3:
            developer["sample_commits"].append(
                {
                    "repository": repository,
                    "sha": sha,
                    "author_name": original[0],
                    "author_email": original[1],
                }
            )
        return token

    def parse(
        self, output: str, repository: str, since: str | None, until: str | None
    ) -> tuple[dict[str, int], list[str], int]:
        counts = _counts()
        reasons: set[str] = set()
        tokens = output.split("\0")
        index = headers = 0
        current: str | None = None
        touched: set[str] = set()
        current_year: str | None = None
        while index < len(tokens):
            token = tokens[index]
            index += 1
            if not token:
                continue
            if _SHA.fullmatch(token):
                current = None
                current_year = None
                touched = set()
                headers += 1
                if index + 3 > len(tokens):
                    reasons.add("Some commit metadata was malformed or incomplete.")
                    break
                name, email, raw_date = tokens[index : index + 3]
                index += 3
                try:
                    stamp = datetime.fromisoformat(raw_date)
                    if stamp.tzinfo is None or stamp.utcoffset() is None:
                        raise ValueError("missing timezone")
                    stamp = stamp.astimezone(UTC)
                    normalized = stamp.isoformat().replace("+00:00", "Z")
                except (ValueError, OverflowError):
                    reasons.add(
                        "Some commit timestamps were malformed; those commits were omitted."
                    )
                    continue
                if (since and stamp.date().isoformat() < since) or (
                    until and stamp.date().isoformat() > until
                ):
                    continue
                if max(len(name), len(email)) > MAX_IDENTITY_FIELD_LENGTH:
                    reasons.add(
                        "Some author metadata exceeded the identity-field size limit; those commits were omitted."
                    )
                    continue
                current = self.author(name, email, repository, token, normalized)
                if current is None:
                    reasons.add(
                        "The developer-account collection limit was reached; later accounts were omitted."
                    )
                    continue
                if self.alias_limit_reached:
                    reasons.add(
                        "The private author-alias detail limit was reached; some alias details were omitted."
                    )
                counts["commits"] += 1
                self.totals["commits"] += 1
                self.developers[current]["commits"] += 1
                current_year = normalized[:4]
                yearly = self.developers[current]["activity_by_year"].setdefault(
                    current_year, {"commits": 0, "files_changed": 0}
                )
                yearly["commits"] += 1
                repo_key = (repository, current)
                if (
                    repo_key in self.repository_developers
                    or len(self.repository_developers) < MAX_REPOSITORY_DEVELOPER_RECORDS
                ):
                    self.repository_developers.setdefault(repo_key, _counts())["commits"] += 1
                else:
                    reasons.add(
                        "The repository/developer detail limit was reached; some breakdowns were omitted."
                    )
                month_key = (repository, current, normalized[:7])
                if month_key in self.timeline or len(self.timeline) < MAX_TIMELINE_RECORDS:
                    self.timeline[month_key] = self.timeline.get(month_key, 0) + 1
                else:
                    reasons.add(
                        "The monthly timeline limit was reached; some breakdowns were omitted."
                    )
                continue
            # Git adds one formatting newline before the first numstat entry.
            fields = token.removeprefix("\n").split("\t", 2)
            if (
                len(fields) != 3
                or not all(
                    value == "-" or len(value) <= 20 and value.isascii() and value.isdigit()
                    for value in fields[:2]
                )
                or ((fields[0] == "-") != (fields[1] == "-"))
            ):
                reasons.add("Some file-change metadata was malformed or incomplete.")
                # An invalid header must never inherit the preceding author.
                current = None
                current_year = None
                continue
            raw_path = fields[2]
            if not raw_path:
                # With -z a rename is: counts<TAB><NUL>old<NUL>new<NUL>.
                if index + 2 > len(tokens):
                    reasons.add("Some renamed file paths were incomplete.")
                    break
                raw_path = tokens[index + 1]
                index += 2
            if current is None:
                continue
            safe = _safe_path(raw_path)
            full_path = safe if repository == "." else repository + "/" + safe if safe else None
            if full_path is not None and self.excluded(full_path):
                continue
            if full_path is None:
                reasons.add(
                    "Some unsafe or control-bearing file paths were omitted from area breakdowns."
                )
            binary = fields[0] == "-" or fields[1] == "-"
            if current_year is not None:
                self.developers[current]["activity_by_year"][current_year]["files_changed"] += 1
            delta = {
                "file_change_entries": 1,
                "additions": 0 if binary else int(fields[0]),
                "deletions": 0 if binary else int(fields[1]),
                "binary_file_entries": int(binary),
            }
            for target in (
                counts,
                self.totals,
                self.developers[current],
                self.repository_developers.get((repository, current)),
            ):
                if target is not None:
                    for metric, value in delta.items():
                        target[metric] += value
            if full_path is None:
                continue
            area = _area(full_path, repository, self.projects)
            area_key = (repository, current, area)
            if area_key not in self.areas and len(self.areas) >= MAX_AREA_RECORDS:
                reasons.add(
                    "The area-breakdown collection limit was reached; some area rows were omitted."
                )
                continue
            area_row = self.areas.setdefault(area_key, _counts())
            if area not in touched:
                area_row["commits"] += 1
                touched.add(area)
            for metric, value in delta.items():
                area_row[metric] += value
        return counts, sorted(reasons), headers


def collect_developer_report(
    root: Path,
    repositories: Sequence[str],
    *,
    since: str | None = None,
    until: str | None = None,
    seed: str | None = None,
    identity_mapping: IdentityMapping | None = None,
    project_paths: Sequence[str] = (),
    excludes: Sequence[str] = (),
    exclude_paths: Sequence[Path] = (),
) -> DeveloperCollection:
    """Collect local author activity without persisting the private identity namespace."""
    lower, upper = _requested_date(since), _requested_date(until)
    if lower is not None and upper is not None and lower > upper:
        raise ValueError("history since must not follow until")
    if seed == "":
        raise ValueError("developer identity seed must not be empty")
    root = root.resolve()
    key = (
        hmac.new(seed.encode("utf-8"), b"codescan-developer-report-v1", hashlib.sha256).digest()
        if seed is not None
        else secrets.token_bytes(32)
    )
    projects = sorted(
        {safe for value in project_paths if (safe := _safe_path(value, allow_root=True))}
    )
    excluded_paths = []
    for value in exclude_paths:
        try:
            relative = value.resolve(strict=False).relative_to(root).as_posix()
        except (OSError, ValueError, RuntimeError):
            continue
        if safe := _safe_path(relative, allow_root=True):
            excluded_paths.append(safe)
    accumulator = _Accumulator(
        key, identity_mapping or {}, projects, tuple(excludes), excluded_paths
    )
    deadline = time.monotonic() + TOTAL_TIMEOUT_SECONDS
    records: list[dict[str, Any]] = []
    seen: set[tuple[int, int]] = set()
    attempted = 0
    for index, requested in enumerate(sorted(set(repositories)), 1):
        directory, relative = _repository_path(root, requested, index)
        safe_relative = _safe_path(relative, allow_root=True)
        if safe_relative is None:
            directory, relative = None, f"unavailable-{index}"
        record: dict[str, Any] = {
            "path": relative,
            "name": PurePosixPath(relative).name if relative != "." else "Root repository",
            "status": "skipped",
            "reason": None,
            "commits": None,
            "shallow": None,
            "commit_limit_reached": False,
        }
        if directory is None:
            record["reason"] = (
                "The requested repository is unavailable or outside the scan boundary."
            )
            records.append(record)
            continue
        try:
            stat = directory.stat()
        except OSError:
            record.update(status="partial", reason="The repository folder could not be inspected.")
            records.append(record)
            continue
        inode = (stat.st_dev, stat.st_ino)
        if inode in seen:
            continue
        seen.add(inode)
        records.append(record)
        if accumulator.excluded(relative):
            record["reason"] = "The repository was excluded from this scan."
            continue
        if attempted >= MAX_REPOSITORIES or time.monotonic() >= deadline:
            record["status"] = "partial"
            record["reason"] = "The repository-count or total-time collection limit was reached."
            continue
        attempted += 1

        def run(*args: str, _directory: Path = directory) -> _GitResult:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return _GitResult(
                    None, reason="The total developer-activity time budget was exhausted."
                )
            return _git(
                _directory,
                *args,
                timeout=min(GIT_TIMEOUT_SECONDS, remaining),
                max_output_bytes=MAX_GIT_OUTPUT_BYTES,
            )

        marker = directory / ".git"
        if marker.is_symlink() or not (marker.is_dir() or marker.is_file()):
            record["reason"] = "No Git worktree marker exists at this exact folder."
            continue
        check = run("rev-parse", "--show-toplevel")
        try:
            exact = check.returncode == 0 and Path(check.stdout.strip()).resolve() == directory
        except (OSError, ValueError, RuntimeError):
            exact = False
        if not exact:
            record.update(
                status="partial" if check.reason else "skipped",
                reason=check.reason or "This is not an independently readable Git worktree root.",
            )
            continue
        shallow_result = run("rev-parse", "--is-shallow-repository")
        shallow = shallow_result.stdout.strip()
        record["shallow"] = (
            shallow == "true"
            if shallow_result.returncode == 0 and shallow in {"true", "false"}
            else None
        )
        head = run("rev-parse", "--verify", "HEAD")
        if head.reason:
            record.update(status="partial", reason=head.reason)
            continue
        output = ""
        if head.returncode:
            refs = run("for-each-ref", "--count=1", "--format=%(refname)")
            if refs.returncode != 0 or refs.stdout.strip():
                record.update(
                    status="partial",
                    reason=refs.reason or "The selected worktree HEAD could not be read.",
                )
                continue
        else:
            # Unlike --since, this keeps traversing through backdated ancestors.
            window = [f"--since-as-filter={since}T00:00:00Z"] if since else []
            if until:
                window.append(f"--until={until}T23:59:59Z")
            history = run(
                "-c",
                "log.mailmap=false",
                "log",
                *window,
                f"--max-count={HISTORY_COMMIT_LIMIT}",
                "--format=%x00%H%x00%an%x00%ae%x00%cI%x00",
                "--numstat",
                "-z",
                "--find-renames",
                "-l1000",
                "--no-ext-diff",
                "--no-textconv",
                "--no-color",
                "--no-decorate",
                "--no-notes",
                "--diff-merges=off",
            )
            if history.returncode != 0:
                record.update(
                    status="partial",
                    reason=history.reason or "The selected local Git history could not be read.",
                )
                continue
            output = history.stdout
        counts, reasons, headers = accumulator.parse(output, relative, since, until)
        record.update(counts)
        record["commit_limit_reached"] = headers >= HISTORY_COMMIT_LIMIT
        if record["commit_limit_reached"]:
            reasons.append(
                "The commit collection cap was reached; counts cover the observed sample."
            )
        if record["shallow"] is True:
            reasons.append("The local clone is shallow; earlier history is unavailable.")
        elif record["shallow"] is None:
            reasons.append("The shallow-history state could not be established.")
        record.update(
            status="partial" if reasons else "completed", reason=" ".join(reasons) or None
        )

    aliases = {
        token: f"dev{index:02d}" for index, token in enumerate(sorted(accumulator.developers), 1)
    }
    developers = []
    decoder_records = []
    identity_map: dict[str, dict[str, str | int]] = {}
    evidence: list[Evidence] = []
    for token in sorted(accumulator.developers):
        private = accumulator.developers[token]
        identifier = aliases[token]
        label = "dev " + identifier[3:]
        developers.append(
            {
                "id": identifier,
                "label": label,
                **{metric: private[metric] for metric in _COUNTERS},
                "first_commit_at": private["first_commit_at"],
                "last_commit_at": private["last_commit_at"],
                "repository_count": len(private["repositories"]),
            }
        )
        decoder_records.append(
            {
                "id": identifier,
                "label": label,
                "name": private["name"],
                "email": private["email"],
                "aliases": [
                    {"name": name, "email": email} for name, email in sorted(private["aliases"])
                ],
                "repositories": sorted(private["repositories"]),
                "sample_commits": private["sample_commits"],
            }
        )
        if seed is not None:
            stable_identifier = developer_id(private["name"], private["email"], seed)
            yearly = private["activity_by_year"]
            identity_map[stable_identifier] = {
                "name": private["name"],
                "email": private["email"],
                "commits": private["commits"],
                "files_changed": private["file_change_entries"],
                "additions": private["additions"],
                "deletions": private["deletions"],
                "activity_by_year": json.dumps(yearly, sort_keys=True, separators=(",", ":")),
                "aliases": json.dumps(
                    sorted(private["aliases"]), ensure_ascii=False, separators=(",", ":")
                ),
                "display_label": label,
                "report_developer_id": identifier,
            }
            yearly_summary = "; ".join(
                f"{year}: {values['commits']} commit(s), {values['files_changed']} file change(s)"
                for year, values in sorted(yearly.items())
            )
            evidence.append(
                Evidence(
                    kind="developer_activity",
                    detail=(
                        f"{stable_identifier} ({label}): {private['commits']} commit(s), "
                        f"{private['file_change_entries']} file change(s), "
                        f"+{private['additions']}/-{private['deletions']} lines; by year {yearly_summary}"
                    ),
                )
            )
    measured = sum(record["commits"] is not None for record in records)
    status = (
        "skipped"
        if not measured and all(record["status"] == "skipped" for record in records)
        else "completed"
        if records and all(record["status"] == "completed" for record in records)
        else "partial"
    )
    observed_dates = [
        value
        for developer in developers
        for value in (developer["first_commit_at"], developer["last_commit_at"])
    ]
    report: dict[str, Any] = {
        "version": "1.0",
        "collected_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "status": status,
        "identity_mode": "seeded" if seed is not None else "scan_local",
        "since": since,
        "until": until,
        "time_basis": "UTC committer timestamp; attributed to commit author",
        "first_commit_at": min(observed_dates) if observed_dates else None,
        "last_commit_at": max(observed_dates) if observed_dates else None,
        "totals": {
            **accumulator.totals,
            "commits": accumulator.totals["commits"] if measured else None,
            "developers": len(developers),
            "repositories": measured,
        },
        "developers": developers,
        "repositories": records,
        "timeline": [
            {
                "repository": repository,
                "developer_id": aliases[token],
                "month": month,
                "commits": commits,
            }
            for (repository, token, month), commits in sorted(
                accumulator.timeline.items(),
                key=lambda item: (item[0][2], item[0][0], aliases[item[0][1]]),
            )
        ],
        "repository_developers": [
            {"repository": repository, "developer_id": aliases[token], **counts}
            for (repository, token), counts in sorted(
                accumulator.repository_developers.items(),
                key=lambda item: (item[0][0], aliases[item[0][1]]),
            )
        ],
        "areas": [
            {"repository": repository, "developer_id": aliases[token], "area": area, **counts}
            for (repository, token, area), counts in sorted(
                accumulator.areas.items(),
                key=lambda item: (item[0][0], item[0][2], aliases[item[0][1]]),
            )
        ],
        "limitations": [
            "Read-only local HEAD history only; remote branches, reviews, deployments and uncommitted changes are not queried.",
            "Developer aliases represent exact normalized author name/email pairs, with only explicitly supplied aliases merged. They are not verified people or employee headcounts.",
            "Aliases are fixed within this report. Generic dev numbers can change on later scans, including seeded scans when the observed roster changes.",
            "Scan-local identity keys and raw identity mappings are not stored in the public report. Commit patterns can still be identifying; this is pseudonymization, not anonymity.",
            "Commit totals sum repository-commit records; shared history in clones or worktrees can count more than once.",
            "Activity describes recorded contributions, not productivity, quality, expertise, current ownership or employment status.",
            "Areas are directory-path proxies: up to two directory segments below the deepest known project, anchored within each repository. They are not verified business functions.",
            "One commit can touch several areas; area commit counts overlap and must not be summed as distinct commits. Renames are attributed once to their destination area.",
            "File counts are numstat change entries, not unique files. Binary changes have no measured line additions/deletions. Merge commits count, but merge file diffs are omitted.",
            "File/line and area counts exclude requested paths; commit totals still include commits touching only excluded paths. Tracked documentation, generated files and other file types can contribute.",
            f"Collection is bounded to {MAX_REPOSITORIES} repositories, {HISTORY_COMMIT_LIMIT:,} commits per repository, {MAX_GIT_OUTPUT_BYTES:,} bytes per Git command and {TOTAL_TIMEOUT_SECONDS:g} seconds overall; incomplete coverage is marked partial.",
        ],
    }
    findings = (
        [
            Finding(
                id="GIT-DEVELOPER-ACTIVITY-001",
                category="developer_activity",
                title="Developer activity by pseudonymous ID",
                summary="Bounded local Git activity is grouped by seed-scoped pseudonymous IDs.",
                evidence=evidence,
                limitations=report["limitations"],
            )
        ]
        if evidence
        else []
    )
    return DeveloperCollection(report, decoder_records, identity_map, findings)
