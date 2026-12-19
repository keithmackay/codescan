"""Explicit private developer decoding, with opt-in verified GitHub associations.

Raw Git identities belong only in this user-requested private CSV. No handle is
guessed from a name, email address or remote URL. Network metadata is transient.
"""

from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

from codespyglass.env_file import credential
from codespyglass.network_tls import https_handler
from codespyglass.repository_activity import _git, _repository_path

MAX_GITHUB_LOOKUPS = 100
MAX_GITHUB_SECONDS = 60.0
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_MAPPING_BYTES = 1024 * 1024
MAX_DECODER_RECORDS = 10_000
MAX_CELL_CHARACTERS = 65_536
_IDENTIFIER = re.compile(r"(?:dev[0-9]{2,}|DEV-[A-F0-9]{16})\Z")
_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?(?:\[bot\])?\Z")
_OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\Z")
_REPOSITORY = re.compile(r"[A-Za-z0-9_.-]{1,100}\Z")
_SHA = re.compile(r"(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})\Z")
_CSV_COLUMNS = (
    "generic_label",
    "id",
    "github_handle",
    "resolution_status",
    "handle_source",
    "git_name",
    "git_email",
    "repositories",
)


@dataclass(frozen=True)
class GitHubCommitIdentity:
    """A login associated by GitHub with the requested, matching commit SHA."""

    sha: str
    login: str | None


class CommitIdentityResolver(Protocol):
    def __call__(self, repository: str, sha: str) -> GitHubCommitIdentity | None: ...


@dataclass(frozen=True)
class DecoderExport:
    path: Path
    developer_count: int
    resolved: int
    unresolved: int
    ambiguous: int


def _valid_repository(value: str) -> bool:
    parts = value.split("/")
    return (
        len(parts) == 2
        and _OWNER.fullmatch(parts[0]) is not None
        and _REPOSITORY.fullmatch(parts[1]) is not None
        and parts[1] not in {".", ".."}
    )


def github_repository_from_remote(value: str) -> str | None:
    """Accept exact github.com HTTPS/SSH origins; never retain credentials."""
    if not isinstance(value, str) or any(ord(char) < 33 for char in value):
        return None
    if value.startswith("git@github.com:"):
        path = value.removeprefix("git@github.com:")
    else:
        try:
            parsed = urlsplit(value)
            if (
                parsed.hostname != "github.com"
                or parsed.query
                or parsed.fragment
                or parsed.password is not None
            ):
                return None
            if parsed.scheme == "https":
                if parsed.username is not None or parsed.port not in {None, 443}:
                    return None
            elif parsed.scheme == "ssh":
                if parsed.username != "git" or parsed.port not in {None, 22}:
                    return None
            else:
                return None
        except ValueError:
            return None
        path = parsed.path.removeprefix("/")
    path = path.removesuffix("/").removesuffix(".git")
    return path if _valid_repository(path) else None


def discover_github_repositories(
    root: Path, records: Sequence[Mapping[str, Any]]
) -> dict[str, str]:
    """Read bounded local origin metadata for private decoder samples only."""
    root = root.resolve(strict=True)
    repositories = {
        str(sample["repository"])
        for record in records
        for sample in record.get("sample_commits", [])
        if isinstance(sample, Mapping) and isinstance(sample.get("repository"), str)
    }
    deadline = time.monotonic() + 10.0
    result = {}
    for index, relative in enumerate(sorted(repositories)[:100], 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        directory, normalized = _repository_path(root, relative, index)
        if directory is None or normalized != relative:
            continue
        response = _git(
            directory,
            "remote",
            "get-url",
            "origin",
            timeout=min(2.0, remaining),
            max_output_bytes=8192,
        )
        if response.returncode != 0:
            continue
        slug = github_repository_from_remote(response.stdout.strip())
        if slug is not None:
            result[relative] = slug
    return result


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> None:
        return None


class GitHubCommitResolver:
    """Bounded opt-in GitHub commit API reader; no target code or diff is saved.

    API association reference:
    https://docs.github.com/en/rest/commits/commits#get-a-commit
    """

    def __init__(
        self,
        *,
        token: str | None = None,
        max_lookups: int = MAX_GITHUB_LOOKUPS,
        total_seconds: float = MAX_GITHUB_SECONDS,
        opener: Any = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if type(max_lookups) is not int or not 1 <= max_lookups <= MAX_GITHUB_LOOKUPS:
            raise ValueError("GitHub lookup count must be between 1 and 100")
        if (
            isinstance(total_seconds, bool)
            or not math.isfinite(total_seconds)
            or not 0 < total_seconds <= MAX_GITHUB_SECONDS
        ):
            raise ValueError("GitHub lookup time budget must be at most 60 seconds")
        github_token = token if token is not None else credential("GITHUB_TOKEN")
        github_token = github_token or credential("GH_TOKEN")
        self._token = (
            github_token
            if github_token
            and len(github_token) <= 4096
            and all(33 <= ord(char) <= 126 for char in github_token)
            else None
        )
        self._opener = opener or urllib.request.build_opener(https_handler(), _NoRedirect())
        self._clock = clock
        self._deadline = clock() + total_seconds
        self._maximum = max_lookups
        self._lookups = 0
        self._cache: dict[tuple[str, str], GitHubCommitIdentity | None] = {}

    def __call__(self, repository: str, sha: str) -> GitHubCommitIdentity | None:
        if not _valid_repository(repository) or _SHA.fullmatch(sha) is None:
            return None
        key = (repository.casefold(), sha.lower())
        if key in self._cache:
            return self._cache[key]
        remaining = self._deadline - self._clock()
        if self._lookups >= self._maximum or remaining <= 0:
            return None
        self._lookups += 1
        self._cache[key] = None
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "CodeSpyglass-private-developer-decoder",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._token:
            headers["Authorization"] = "Bearer " + self._token
        request = urllib.request.Request(
            f"https://api.github.com/repos/{repository}/commits/{sha}", headers=headers
        )
        try:
            with self._opener.open(request, timeout=min(8.0, remaining)) as response:
                # A custom/injected transport must obey the same redirect boundary.
                if response.geturl() != request.full_url:
                    return None
                body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES or self._clock() > self._deadline:
                return None
            payload = json.loads(body)
            if not isinstance(payload, dict) or str(payload.get("sha", "")).lower() != sha.lower():
                return None
            author = payload.get("author")
            login = author.get("login") if isinstance(author, dict) else None
            if login is not None and (not isinstance(login, str) or not _LOGIN.fullmatch(login)):
                return None
        except (OSError, ValueError, TypeError, urllib.error.HTTPError):
            return None
        identity = GitHubCommitIdentity(sha.lower(), login)
        self._cache[key] = identity
        return identity


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("GitHub handle mapping contains duplicate keys")
        result[key] = value
    return result


def _handle(value: object) -> str:
    if not isinstance(value, str) or not _LOGIN.fullmatch(value.removeprefix("@")):
        raise ValueError("GitHub handle mapping contains an invalid login")
    return value.removeprefix("@")


def _mapping_payload(path: Path) -> Any:
    try:
        with path.open("rb") as source:
            raw = source.read(MAX_MAPPING_BYTES + 1)
        if len(raw) > MAX_MAPPING_BYTES:
            raise ValueError("GitHub handle mapping exceeds the size limit")
        return json.loads(raw, object_pairs_hook=_unique_object)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("GitHub handle mapping could not be read as valid JSON") from exc


def load_github_handle_mapping(path: Path) -> dict[str, str]:
    """Load ID mappings only for an already fixed, matching in-memory collection.

    Generic dev numbers are scan-local and may change on recollection. This
    loader is not suitable for a persistent CLI mapping across scans; use
    ``load_identity_handle_mapping`` with exact private Git identities instead.
    """
    payload = _mapping_payload(path)
    if not isinstance(payload, dict):
        # Invalid user-file data follows the CLI's ValueError contract.
        raise ValueError("GitHub handle mapping must be a developer-ID-to-login object")  # noqa: TRY004
    if "format_version" in payload:
        if payload.get("format_version") != 1 or set(payload) != {"format_version", "mappings"}:
            raise ValueError("GitHub handle mapping has an unsupported format")
        payload = payload.get("mappings")
    if not isinstance(payload, dict) or len(payload) > MAX_DECODER_RECORDS:
        raise ValueError("GitHub handle mapping must contain a bounded mapping object")
    result = {}
    for identifier, value in payload.items():
        if not _IDENTIFIER.fullmatch(identifier):
            raise ValueError("GitHub handle mapping contains an invalid developer ID")
        result[identifier] = _handle(value)
    return result


def load_identity_handle_mapping(
    path: Path, records: Sequence[Mapping[str, Any]]
) -> dict[str, str]:
    """Match explicit private Git identity pairs to this collection's current IDs.

    File format: ``{"format_version":1,"mappings":[{"name":"...", "email":"...",
    "github_handle":"..."}]}``. Matching strips surrounding whitespace and
    case-folds the complete canonical name/email pair; it never matches a name,
    email local part, alias or generic developer number on its own. Unobserved
    identity pairs remain unused, allowing one private mapping to cover several
    repositories or time windows without guessing a correspondence.
    """
    payload = _mapping_payload(path)
    instruction = (
        "Provide exact Git identity mapping entries with name, email and github_handle; "
        "dev numbers are scan-local and cannot be reused across scans"
    )
    if (
        not isinstance(payload, dict)
        or payload.get("format_version") != 1
        or set(payload) != {"format_version", "mappings"}
        or not isinstance(payload.get("mappings"), list)
    ):
        raise ValueError(instruction)
    entries = payload["mappings"]
    if len(entries) > MAX_DECODER_RECORDS or len(records) > MAX_DECODER_RECORDS:
        raise ValueError("Git identity handle mapping exceeds the record limit")
    identities: dict[tuple[str, str], str] = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"name", "email", "github_handle"}:
            raise ValueError(instruction)
        name, email = entry.get("name"), entry.get("email")
        if (
            not isinstance(name, str)
            or not name.strip()
            or not isinstance(email, str)
            or not email.strip()
        ):
            raise ValueError(instruction)
        pair = (name.strip().casefold(), email.strip().casefold())
        login = _handle(entry.get("github_handle"))
        previous = identities.get(pair)
        if previous is not None and previous.casefold() != login.casefold():
            raise ValueError(
                "Git identity handle mapping contains conflicting entries for one identity"
            )
        identities.setdefault(pair, login)
    result = {}
    seen: set[str] = set()
    for record in records:
        identifier = record.get("id")
        name, email = record.get("name"), record.get("email")
        if (
            not isinstance(identifier, str)
            or not _IDENTIFIER.fullmatch(identifier)
            or identifier in seen
            or not isinstance(name, str)
            or not isinstance(email, str)
        ):
            raise ValueError(
                "Developer decoder records lack valid unique IDs or exact Git identities"
            )
        seen.add(identifier)
        matched_login = identities.get((name.strip().casefold(), email.strip().casefold()))
        if matched_login is not None:
            result[identifier] = matched_login
    return result


def _safe_cell(value: object) -> str:
    text = str(value) if value is not None else ""
    if len(text) > MAX_CELL_CHARACTERS:
        raise ValueError("Developer decoder contains an oversized text field")
    text = "".join(
        " " if ord(char) < 32 or 127 <= ord(char) <= 159 or char in "\u2028\u2029" else char
        for char in text
    )
    text = text.encode("utf-8", errors="replace").decode("utf-8")
    if re.match(r"^[\s\ufeff]*[=+@-]", text):
        text = "'" + text
    return text


def _decoder_rows(
    records: Sequence[Mapping[str, Any]],
    *,
    github_handles: Mapping[str, str] | None,
    resolver: CommitIdentityResolver | None,
    repository_slugs: Mapping[str, str] | None,
) -> list[dict[str, str]]:
    if len(records) > MAX_DECODER_RECORDS:
        raise ValueError("Developer decoder exceeds the record limit")
    mappings = {identifier: _handle(value) for identifier, value in (github_handles or {}).items()}
    seen: set[str] = set()
    rows = []
    for record in sorted(records, key=lambda row: str(row.get("id", ""))):
        identifier = record.get("id")
        if (
            not isinstance(identifier, str)
            or not _IDENTIFIER.fullmatch(identifier)
            or identifier in seen
        ):
            raise ValueError("Developer decoder contains invalid or duplicate developer IDs")
        seen.add(identifier)
        login = mappings.get(identifier, "")
        state, source = (
            ("resolved", "explicit_mapping") if login else ("unresolved", "not_supplied")
        )
        if not login and resolver is not None:
            handles: dict[str, str] = {}
            for sample in record.get("sample_commits", [])[:3]:
                if not isinstance(sample, Mapping):
                    continue
                repository, sha = sample.get("repository"), sample.get("sha")
                slug = (
                    (repository_slugs or {}).get(repository)
                    if isinstance(repository, str)
                    else None
                )
                if (
                    not slug
                    or not _valid_repository(slug)
                    or not isinstance(sha, str)
                    or not _SHA.fullmatch(sha)
                ):
                    continue
                source = "github_commit_api"
                try:
                    identity = resolver(slug, sha)
                except Exception:  # noqa: BLE001
                    # Even a custom transport's exception can contain auth data.
                    identity = None
                if (
                    isinstance(identity, GitHubCommitIdentity)
                    and isinstance(identity.sha, str)
                    and identity.sha.lower() == sha.lower()
                    and isinstance(identity.login, str)
                    and _LOGIN.fullmatch(identity.login)
                ):
                    handles.setdefault(identity.login.casefold(), identity.login)
            if len(handles) == 1:
                login, state = next(iter(handles.values())), "resolved"
            elif len(handles) > 1:
                state = "ambiguous"
        repositories = record.get("repositories", [])
        if not isinstance(repositories, Sequence) or isinstance(repositories, str):
            repositories = []
        rows.append(
            {
                "generic_label": str(record.get("label", identifier)),
                "id": identifier,
                "github_handle": login,
                "resolution_status": state,
                "handle_source": source,
                "git_name": str(record.get("name", "")),
                "git_email": str(record.get("email", "")),
                "repositories": "; ".join(sorted({str(path) for path in repositories})),
            }
        )
    return rows


def _render_rows(rows: Sequence[Mapping[str, str]]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(_CSV_COLUMNS)
    for row in rows:
        writer.writerow(_safe_cell(row[column]) for column in _CSV_COLUMNS)
    return stream.getvalue()


def render_developer_decoder_csv(
    records: Sequence[Mapping[str, Any]],
    *,
    github_handles: Mapping[str, str] | None = None,
    resolver: CommitIdentityResolver | None = None,
    repository_slugs: Mapping[str, str] | None = None,
) -> str:
    """Create a private CSV; network is impossible unless a resolver is supplied.

    ``github_handles`` is keyed to these exact, already collected records. Do
    not reuse a generic-ID map from a previous scan; resolve persistent private
    identity mappings with ``load_identity_handle_mapping`` after collection.
    """
    return _render_rows(
        _decoder_rows(
            records,
            github_handles=github_handles,
            resolver=resolver,
            repository_slugs=repository_slugs,
        )
    )


def write_developer_decoder(
    path: Path,
    records: Sequence[Mapping[str, Any]],
    *,
    force: bool = False,
    github_handles: Mapping[str, str] | None = None,
    resolver: CommitIdentityResolver | None = None,
    repository_slugs: Mapping[str, str] | None = None,
) -> DecoderExport:
    """Atomically write mode-0600 private CSV; refuse existing outputs by default."""
    path = Path(path)
    if not force and path.exists():
        raise FileExistsError("Developer decoder already exists; use force to replace it")
    rows = _decoder_rows(
        records, github_handles=github_handles, resolver=resolver, repository_slugs=repository_slugs
    )
    csv_text = _render_rows(rows)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".codespyglass-decoder-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as output:
            os.chmod(temporary, 0o600)
            output.write(csv_text)
            output.flush()
            os.fsync(output.fileno())
        if force:
            os.replace(temporary, path)
        else:
            # Linking within one directory provides atomic creation without a
            # time-of-check/replace race that could overwrite another file.
            os.link(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    return DecoderExport(
        path,
        len(rows),
        sum(row["resolution_status"] == "resolved" for row in rows),
        sum(row["resolution_status"] == "unresolved" for row in rows),
        sum(row["resolution_status"] == "ambiguous" for row in rows),
    )
