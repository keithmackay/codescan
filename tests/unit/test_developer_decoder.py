"""Private decoder opt-in, identity association and safe export boundaries."""

from __future__ import annotations

import csv
import io
import json
import os
import stat
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

import codespyglass.developer_decoder as decoder
from codespyglass.developer_decoder import (
    GitHubCommitIdentity,
    GitHubCommitResolver,
    discover_github_repositories,
    github_repository_from_remote,
    load_github_handle_mapping,
    load_identity_handle_mapping,
    render_developer_decoder_csv,
    write_developer_decoder,
)

SHA = "a" * 40
OTHER_SHA = "b" * 40


def _record(**overrides):
    return {
        "id": "dev01",
        "label": "dev 01",
        "name": "Example Developer",
        "email": "invented.handle@example.invalid",
        "aliases": [{"name": "Example Developer", "email": "invented.handle@example.invalid"}],
        "repositories": ["apps/web", "api"],
        "sample_commits": [
            {
                "repository": "api",
                "sha": SHA,
                "author_name": "Example Developer",
                "author_email": "invented.handle@example.invalid",
            }
        ],
        **overrides,
    }


def _rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_no_network_or_guessed_handles_by_default(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("default decoder attempted a network operation")

    monkeypatch.setattr(decoder.urllib.request, "build_opener", forbidden)
    result = _rows(render_developer_decoder_csv([_record()]))[0]
    assert result == {
        "generic_label": "dev 01",
        "id": "dev01",
        "github_handle": "",
        "resolution_status": "unresolved",
        "handle_source": "not_supplied",
        "git_name": "Example Developer",
        "git_email": "invented.handle@example.invalid",
        "repositories": "api; apps/web",
    }


def test_explicit_mapping_wins_without_querying():
    def forbidden(*args):
        pytest.fail("explicit mapping should not perform a lookup")

    result = _rows(
        render_developer_decoder_csv(
            [_record()], github_handles={"dev01": "@actual-login"}, resolver=forbidden
        )
    )[0]
    assert result["github_handle"] == "actual-login"
    assert result["handle_source"] == "explicit_mapping"
    assert result["resolution_status"] == "resolved"


def test_verified_commit_association_and_case_variants():
    calls = []

    def lookup(repository, sha):
        calls.append((repository, sha))
        return GitHubCommitIdentity(sha, "Canonical-Login" if sha == SHA else "canonical-login")

    samples = [
        {"repository": "api", "sha": SHA},
        {"repository": "api", "sha": OTHER_SHA},
    ]
    row = _rows(
        render_developer_decoder_csv(
            [_record(sample_commits=samples)],
            resolver=lookup,
            repository_slugs={"api": "owner/repo"},
        )
    )[0]
    assert calls == [("owner/repo", SHA), ("owner/repo", OTHER_SHA)]
    assert row["github_handle"] == "Canonical-Login"
    assert row["resolution_status"] == "resolved"
    assert row["handle_source"] == "github_commit_api"


@pytest.mark.parametrize(
    "identity",
    [
        None,
        GitHubCommitIdentity(SHA, None),
        GitHubCommitIdentity(OTHER_SHA, "wrong-account"),
        GitHubCommitIdentity(SHA, "bad\nlogin"),
        GitHubCommitIdentity(None, "invalid-transport-result"),
    ],
)
def test_unverified_null_or_invalid_identity_never_becomes_a_handle(identity):
    row = _rows(
        render_developer_decoder_csv(
            [_record()], resolver=lambda *_: identity, repository_slugs={"api": "owner/repo"}
        )
    )[0]
    assert row["github_handle"] == ""
    assert row["resolution_status"] == "unresolved"


def test_conflicting_verified_handles_are_ambiguous_not_guessed():
    samples = [{"repository": "api", "sha": SHA}, {"repository": "api", "sha": OTHER_SHA}]
    row = _rows(
        render_developer_decoder_csv(
            [_record(sample_commits=samples)],
            resolver=lambda _, sha: GitHubCommitIdentity(sha, "one" if sha == SHA else "two"),
            repository_slugs={"api": "owner/repo"},
        )
    )[0]
    assert row["github_handle"] == ""
    assert row["resolution_status"] == "ambiguous"


def test_lookup_failures_are_unresolved_without_leaking_error_details():
    def failure(*args):
        raise RuntimeError("Authorization: Bearer DO-NOT-EXPORT")

    text = render_developer_decoder_csv(
        [_record()], resolver=failure, repository_slugs={"api": "owner/repo"}
    )
    assert "DO-NOT-EXPORT" not in text
    assert _rows(text)[0]["resolution_status"] == "unresolved"


@pytest.mark.parametrize(
    "slug",
    [
        None,
        "https://gitlab.com/owner/repo",
        "owner/../repo",
        "owner/repo?token=secret",
        "owner/repo/extra",
    ],
)
def test_non_github_or_invalid_repository_metadata_never_queries(slug):
    def forbidden(*args):
        pytest.fail("invalid or non-GitHub remote triggered a lookup")

    slugs = {"api": slug} if slug is not None else {}
    result = _rows(
        render_developer_decoder_csv([_record()], resolver=forbidden, repository_slugs=slugs)
    )[0]
    assert result["resolution_status"] == "unresolved"


@pytest.mark.parametrize(
    "remote,expected",
    [
        ("https://github.com/owner/repo.git", "owner/repo"),
        ("https://github.com/owner/repo", "owner/repo"),
        ("git@github.com:owner/repo.git", "owner/repo"),
        ("ssh://git@github.com/owner/repo.git", "owner/repo"),
        ("https://github.com/owner/repo.git/", "owner/repo"),
        ("https://user:secret@github.com/owner/repo.git", None),
        ("https://secret@github.com/owner/repo.git", None),
        ("https://github.com.evil.invalid/owner/repo", None),
        ("https://github.com/owner/repo?token=secret", None),
        ("https://github.com/owner/repo#secret", None),
        ("git@evil.invalid:owner/repo", None),
        ("https://gitlab.com/owner/repo", None),
        ("file:///owner/repo", None),
        ("https://github.com/../repo", None),
        ("https://github.com:8080/owner/repo", None),
        ("https://github.com/owner/repo\nsecret", None),
    ],
)
def test_strict_remote_validation(remote, expected):
    assert github_repository_from_remote(remote) == expected


def test_origin_discovery_honors_boundary_and_sanitizes_credentials(monkeypatch, tmp_path):
    (tmp_path / "api").mkdir()
    (tmp_path / "web").mkdir()
    calls = []

    def local_git(root, *args, **kwargs):
        calls.append((root, args, kwargs))
        url = (
            "git@github.com:owner/repo.git"
            if root.name == "api"
            else "https://token:secret@github.com/owner/private"
        )
        return SimpleNamespace(returncode=0, stdout=url + "\n")

    monkeypatch.setattr(decoder, "_git", local_git)
    samples = [{"repository": path, "sha": SHA} for path in ["api", "web", "escape", "../outside"]]
    result = discover_github_repositories(tmp_path, [_record(sample_commits=samples)])
    assert result == {"api": "owner/repo"}
    assert {call[0].name for call in calls} == {"api", "web"}
    assert all(call[1] == ("remote", "get-url", "origin") for call in calls)
    assert "secret" not in repr(result)


def test_origin_discovery_rejects_symlink_escape(monkeypatch, tmp_path):
    try:
        (tmp_path / "escape").symlink_to(tmp_path.parent, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is unavailable")
    monkeypatch.setattr(
        decoder, "_git", lambda *args, **kwargs: pytest.fail("Git followed a symlink escape")
    )
    samples = [{"repository": "escape", "sha": SHA}]
    assert discover_github_repositories(tmp_path, [_record(sample_commits=samples)]) == {}


class Response(io.BytesIO):
    def __init__(self, payload, url):
        super().__init__(payload if isinstance(payload, bytes) else json.dumps(payload).encode())
        self.url = url

    def geturl(self):
        return self.url


class Transport:
    def __init__(self, payload=None, *, final_url=None, error=None):
        self.payload = (
            payload if payload is not None else {"sha": SHA, "author": {"login": "verified"}}
        )
        self.final_url = final_url
        self.error = error
        self.calls = []

    def open(self, request, timeout):
        self.calls.append((request, timeout))
        if self.error:
            raise self.error
        return Response(self.payload, self.final_url or request.full_url)


def test_api_request_verifies_sha_and_stores_no_diff(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "PRIVATE_TOKEN")
    transport = Transport(
        {"sha": SHA, "author": {"login": "verified"}, "files": [{"patch": "DO-NOT-RETAIN-DIFF"}]}
    )
    resolver = GitHubCommitResolver(opener=transport)
    identity = resolver("owner/repo", SHA)
    assert identity == GitHubCommitIdentity(SHA, "verified")
    request, timeout = transport.calls[0]
    assert request.full_url == f"https://api.github.com/repos/owner/repo/commits/{SHA}"
    assert request.get_header("Authorization") == "Bearer PRIVATE_TOKEN"
    assert 0 < timeout <= 8
    assert "DO-NOT-RETAIN-DIFF" not in repr(identity)
    assert "PRIVATE_TOKEN" not in repr(identity)
    assert resolver("OWNER/REPO", SHA) == identity
    assert len(transport.calls) == 1


@pytest.mark.parametrize(
    "payload",
    [
        {"sha": OTHER_SHA, "author": {"login": "verified"}},
        {"sha": SHA, "author": {"login": "bad/login"}},
        {"sha": SHA, "author": {"login": "evil\r\nheader"}},
        [],
        b"invalid JSON",
    ],
)
def test_api_invalid_responses_are_unresolved(payload):
    assert GitHubCommitResolver(opener=Transport(payload))("owner/repo", SHA) is None


def test_api_null_author_stays_unresolved():
    identity = GitHubCommitResolver(opener=Transport({"sha": SHA, "author": None}))(
        "owner/repo", SHA
    )
    assert identity == GitHubCommitIdentity(SHA, None)


def test_api_rejects_redirects_and_has_a_nonredirecting_default(monkeypatch):
    assert (
        GitHubCommitResolver(opener=Transport(final_url="https://evil.invalid/steal"))(
            "owner/repo", SHA
        )
        is None
    )
    captured = []
    monkeypatch.setattr(
        decoder.urllib.request,
        "build_opener",
        lambda *handlers: captured.extend(handlers) or Transport(),
    )
    GitHubCommitResolver()
    # The default opener verifies against the OS trust store and refuses redirects.
    assert any(isinstance(h, decoder.urllib.request.HTTPSHandler) for h in captured)
    redirect = next(
        h for h in captured if isinstance(h, decoder.urllib.request.HTTPRedirectHandler)
    )
    assert (
        redirect.redirect_request(None, None, 302, "Redirect", {}, "https://evil.invalid") is None
    )


def test_api_output_request_and_time_limits(monkeypatch):
    monkeypatch.setattr(decoder, "MAX_RESPONSE_BYTES", 20)
    transport = Transport(b"x" * 21)
    assert GitHubCommitResolver(opener=transport)("owner/repo", SHA) is None
    transport = Transport()
    resolver = GitHubCommitResolver(opener=transport, max_lookups=1)
    resolver("owner/repo", SHA)
    resolver("owner/repo", OTHER_SHA)
    assert len(transport.calls) == 1
    now = [10.0]
    resolver = GitHubCommitResolver(opener=transport, clock=lambda: now[0], total_seconds=1)
    now[0] = 12
    assert resolver("owner/repo", SHA) is None
    assert len(transport.calls) == 1


def test_api_auth_failures_are_not_raised_or_copied():
    transport = Transport(
        error=urllib.error.HTTPError("https://api.github.com", 401, "SECRET_AUTH_ERROR", {}, None)
    )
    assert GitHubCommitResolver(opener=transport)("owner/repo", SHA) is None


@pytest.mark.parametrize(
    "prefix", ["=", "+", "-", "@", "  =", "\t=", "\r\n+", "\ufeff=", "\u00a0=", " \ufeff \t@"]
)
def test_csv_formula_injection_and_newlines_are_neutralized(prefix):
    row = _rows(
        render_developer_decoder_csv(
            [_record(name=prefix + "DANGEROUS()", email="line1\r\nline2@example.invalid")]
        )
    )[0]
    assert row["git_name"].startswith("'")
    assert "\r" not in row["git_name"] and "\n" not in row["git_name"]
    assert row["git_email"] == "line1  line2@example.invalid"


def test_csv_quoting_preserves_commas_and_quotes():
    row = _rows(render_developer_decoder_csv([_record(name='Example, "Developer"')]))[0]
    assert row["git_name"] == 'Example, "Developer"'


def test_write_private_atomic_mode_and_overwrite_behavior(tmp_path):
    path = tmp_path / "private" / "decoder.csv"
    summary = write_developer_decoder(path, [_record()], github_handles={"dev01": "verified"})
    assert summary.developer_count == summary.resolved == 1
    assert summary.unresolved == summary.ambiguous == 0
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert _rows(path.read_text())[0]["github_handle"] == "verified"
    with pytest.raises(FileExistsError, match="already exists"):
        write_developer_decoder(path, [_record()])
    assert _rows(path.read_text())[0]["github_handle"] == "verified"
    write_developer_decoder(path, [_record()], force=True)
    assert _rows(path.read_text())[0]["resolution_status"] == "unresolved"
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert list(path.parent.glob(".codespyglass-decoder-*")) == []


def test_write_loses_creation_race_without_overwriting(monkeypatch, tmp_path):
    real_link = os.link
    path = tmp_path / "decoder.csv"

    def racing_link(source, destination):
        Path(destination).write_text("KEEP EXISTING")
        return real_link(source, destination)

    monkeypatch.setattr(decoder.os, "link", racing_link)
    with pytest.raises(FileExistsError):
        write_developer_decoder(path, [_record()])
    assert path.read_text() == "KEEP EXISTING"
    assert list(tmp_path.glob(".codespyglass-decoder-*")) == []


def test_mapping_loads_only_valid_explicit_ids_and_handles(tmp_path):
    path = tmp_path / "mapping.json"
    path.write_text(json.dumps({"dev01": "@verified", "dev02": "github-actions[bot]"}))
    assert load_github_handle_mapping(path) == {"dev01": "verified", "dev02": "github-actions[bot]"}
    path.write_text(json.dumps({"format_version": 1, "mappings": {"dev01": "verified"}}))
    assert load_github_handle_mapping(path) == {"dev01": "verified"}


@pytest.mark.parametrize(
    "payload",
    [
        '{"dev01":"one","dev01":"two"}',
        '{"dev01":"a/b"}',
        '{"actual@email.invalid":"one"}',
        '{"format_version":2,"mappings":{}}',
        "[]",
        '{"dev01":"https://github.com/actual"}',
    ],
)
def test_invalid_mapping_does_not_infer_or_accept_urls(tmp_path, payload):
    path = tmp_path / "mapping.json"
    path.write_text(payload)
    with pytest.raises(ValueError):
        load_github_handle_mapping(path)


def test_duplicate_record_ids_are_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        render_developer_decoder_csv([_record(), _record()])


def _identity_mapping_file(tmp_path, entries):
    path = tmp_path / "private-handles.json"
    path.write_text(json.dumps({"format_version": 1, "mappings": entries}))
    return path


def test_identity_handle_mapping_follows_git_pair_when_dev_numbers_change(tmp_path):
    path = _identity_mapping_file(
        tmp_path,
        [
            {
                "name": "Example Developer",
                "email": "invented.handle@example.invalid",
                "github_handle": "first-handle",
            },
            {
                "name": "Second Developer",
                "email": "second@example.invalid",
                "github_handle": "second-handle",
            },
        ],
    )
    first = _record()
    second = _record(
        id="dev02", label="dev 02", name="Second Developer", email="second@example.invalid"
    )
    assert load_identity_handle_mapping(path, [first, second]) == {
        "dev01": "first-handle",
        "dev02": "second-handle",
    }
    recollected = [first | {"id": "dev02"}, second | {"id": "dev01"}]
    assert load_identity_handle_mapping(path, recollected) == {
        "dev02": "first-handle",
        "dev01": "second-handle",
    }
    decoded = _rows(
        render_developer_decoder_csv(
            recollected, github_handles=load_identity_handle_mapping(path, recollected)
        )
    )
    assert decoded[0]["git_name"] == "Second Developer"
    assert decoded[0]["github_handle"] == "second-handle"
    assert decoded[1]["github_handle"] == "first-handle"


def test_identity_handle_mapping_matches_complete_normalized_canonical_pair_only(tmp_path):
    path = _identity_mapping_file(
        tmp_path,
        [
            {
                "name": " EXAMPLE DEVELOPER ",
                "email": " INVENTED.HANDLE@EXAMPLE.INVALID ",
                "github_handle": "@verified",
            },
            {
                "name": "Not Observed",
                "email": "unobserved@example.invalid",
                "github_handle": "unused",
            },
        ],
    )
    records = [
        _record(),
        _record(id="dev02", email="different@example.invalid"),
        _record(id="dev03", name="Different Developer"),
        _record(id="dev04", name="Alias Developer", email="alias@example.invalid"),
    ]
    assert load_identity_handle_mapping(path, records) == {"dev01": "verified"}


@pytest.mark.parametrize(
    "payload",
    [
        {"dev01": "handle"},
        {"format_version": 1, "mappings": {"dev01": "handle"}},
        {"format_version": 1, "mappings": [{"id": "dev01", "github_handle": "handle"}]},
    ],
)
def test_identity_cli_loader_rejects_reusable_generic_id_mapping(tmp_path, payload):
    path = tmp_path / "old-map.json"
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="exact Git identity.*dev numbers are scan-local"):
        load_identity_handle_mapping(path, [_record()])


def test_identity_handle_mapping_rejects_conflicts_without_exposing_identity(tmp_path):
    path = _identity_mapping_file(
        tmp_path,
        [
            {"name": "Private Person", "email": "private@example.invalid", "github_handle": "one"},
            {
                "name": " PRIVATE PERSON ",
                "email": "PRIVATE@EXAMPLE.INVALID",
                "github_handle": "two",
            },
        ],
    )
    with pytest.raises(ValueError, match="conflicting") as caught:
        load_identity_handle_mapping(path, [_record()])
    assert "Private Person" not in str(caught.value)
    assert "private@example.invalid" not in str(caught.value)


def test_duplicate_consistent_identity_mapping_is_not_ambiguous(tmp_path):
    identity = {
        "name": "Example Developer",
        "email": "invented.handle@example.invalid",
        "github_handle": "Verified",
    }
    path = _identity_mapping_file(tmp_path, [identity, identity | {"github_handle": "verified"}])
    assert load_identity_handle_mapping(path, [_record()]) == {"dev01": "Verified"}


@pytest.mark.parametrize(
    "entry",
    [
        {"name": "", "email": "private@example.invalid", "github_handle": "one"},
        {"name": "Private Person", "email": None, "github_handle": "one"},
        {
            "name": "Private Person",
            "email": "private@example.invalid",
            "github_handle": "https://github.com/one",
        },
    ],
)
def test_invalid_private_identity_handle_entry_is_rejected(tmp_path, entry):
    path = _identity_mapping_file(tmp_path, [entry])
    with pytest.raises(ValueError):
        load_identity_handle_mapping(path, [_record()])
