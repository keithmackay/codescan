"""Offline guardrails for the reviewed, inert native-tool download manifest."""

import json
import re
from importlib.resources import files
from pathlib import PurePosixPath
from urllib.parse import urlsplit

import pytest

MANIFEST = json.loads(files("codespyglass").joinpath("data/native-tools-v1.json").read_text())
TOOLS = {tool["id"]: tool for tool in MANIFEST["tools"]}
UPSTREAM = {
    "osv": ("google/osv-scanner", "2.7.1", "v2.7.1"),
    "gitleaks": ("gitleaks/gitleaks", "8.30.1", "v8.30.1"),
    "scc": ("boyter/scc", "4.1.0", "v4.1.0"),
    "ruff": ("astral-sh/ruff", "0.17.6", "0.17.6"),
    "hadolint": ("hadolint/hadolint", "2.15.1", "v2.15.1"),
}
PLATFORMS = {"darwin-arm64", "darwin-x86_64", "linux-arm64", "linux-x86_64", "windows-x86_64"}


def test_packaged_manifest_is_versioned_inert_and_honest_about_review_scope():
    assert MANIFEST["schema_version"] == "1.0"
    assert MANIFEST["verified_at"] == "2026-12-01"
    assert "not legal approval" in MANIFEST["review_scope"]
    assert "platform acceptance" in MANIFEST["review_scope"]
    assert "architectures are never substituted" in MANIFEST["platform_policy"]
    assert len(MANIFEST["tools"]) == len(TOOLS) == 5
    assert set(TOOLS) == set(UPSTREAM)
    # A registry entry describes a download. It cannot supply executable commands,
    # package-manager hooks, target scripts or a request to run a moving installer.
    assert not ({"commands", "script", "shell", "postinstall", "args"} & MANIFEST.keys())
    for tool in TOOLS.values():
        assert tool["install_kind"] == "binary"
        assert tool["license_review"] == "upstream_metadata_only_not_legal_approval"
        assert not ({"commands", "script", "shell", "postinstall", "args"} & tool.keys())


@pytest.mark.parametrize("identifier", UPSTREAM)
def test_every_download_has_an_exact_official_release_and_digest_source(identifier):
    tool = TOOLS[identifier]
    repository, version, tag = UPSTREAM[identifier]
    assert tool["version"] == version and tool["release_tag"] == tag
    assert tool["release_url"] == f"https://github.com/{repository}/releases/tag/{tag}"
    assert tool["license_url"] == f"https://github.com/{repository}/blob/{tag}/LICENSE"
    assert tool["license"] and "approved" not in tool["license"].lower()
    assert set(tool["platforms"]) == PLATFORMS
    for artifact in tool["platforms"].values():
        url = urlsplit(artifact["url"])
        assert url.scheme == "https" and url.netloc == "github.com"
        assert not url.query and not url.fragment
        assert url.path.startswith(f"/{repository}/releases/download/{tag}/")
        assert url.path.count("/releases/download/") == 1
        assert "/latest/" not in artifact["url"] and "/main/" not in artifact["url"]
        assert re.fullmatch(r"[0-9a-f]{64}", artifact["sha256"])
        assert len(set(artifact["sha256"])) > 8
        assert (
            artifact["sha256_source"]
            == f"https://api.github.com/repos/{repository}/releases/tags/{tag}"
        )
        assert artifact["sha256_source_kind"] == "github_release_asset_digest"
        assert type(artifact["asset_size_bytes"]) is int
        assert 1_000_000 < artifact["asset_size_bytes"] < 128 * 1024 * 1024


@pytest.mark.parametrize("identifier", UPSTREAM)
def test_one_allowlisted_regular_archive_member_is_safe_to_extract(identifier):
    for platform, artifact in TOOLS[identifier]["platforms"].items():
        member = artifact["member"]
        path = PurePosixPath(member)
        assert not path.is_absolute() and ".." not in path.parts
        assert "\\" not in member and ":" not in member
        assert all(ord(character) >= 32 for character in member)
        assert artifact["archive"] in {"none", "tar.gz", "zip"}
        assert path.name.endswith(".exe") == platform.startswith("windows-")
        if artifact["archive"] == "tar.gz":
            assert artifact["url"].endswith(".tar.gz")
        elif artifact["archive"] == "zip":
            assert artifact["url"].endswith(".zip")
        else:
            assert path.name == urlsplit(artifact["url"]).path.split("/")[-1]
        assert not path.name.endswith((".sh", ".ps1", ".bat", ".cmd"))


def test_architecture_names_and_archive_layout_do_not_silently_substitute_targets():
    for identifier, tool in TOOLS.items():
        for platform, artifact in tool["platforms"].items():
            basename = urlsplit(artifact["url"]).path.split("/")[-1]
            if platform.endswith("arm64"):
                assert "arm64" in basename or "aarch64" in basename
            else:
                assert any(value in basename for value in ("x86_64", "amd64", "x64"))
            if identifier == "ruff":
                if platform.startswith("windows-"):
                    assert artifact["member"] == "ruff.exe"
                else:
                    assert artifact["member"] == basename.removesuffix(".tar.gz") + "/ruff"
                if platform.startswith("linux-"):
                    assert "-unknown-linux-musl" in basename
            elif artifact["archive"] != "none":
                assert artifact["member"] == identifier + (
                    ".exe" if platform.startswith("windows-") else ""
                )


def test_pins_are_distinct_and_large_assets_have_explicit_size_metadata():
    artifacts = [item for tool in TOOLS.values() for item in tool["platforms"].values()]
    assert len(artifacts) == len({item["url"] for item in artifacts}) == 25
    assert len({item["sha256"] for item in artifacts}) == 25
    assert TOOLS["hadolint"]["platforms"]["darwin-arm64"]["asset_size_bytes"] == 102_616_248
    # These representative archives were also downloaded with TLS verification
    # and hashed while preparing the manifest; tests themselves remain offline.
    assert (
        TOOLS["ruff"]["platforms"]["darwin-arm64"]["sha256"]
        == "72a886253072cd1bb6a5978a33a5a7add848ee315a8b0f1589f164a11c26328d"
    )
    assert (
        TOOLS["scc"]["platforms"]["darwin-arm64"]["sha256"]
        == "7201c7aa4aace058d43308462cba72adb18f6094c08c0741727455976d0a0747"
    )
