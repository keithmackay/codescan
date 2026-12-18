"""Artifact construction and extraction cannot copy target data or escape staging."""

import hashlib
import os
import stat
import zipfile
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path

import pytest

from codespyglass.release import ReleaseError, load_release_manifest
from codespyglass.release_artifacts import (
    RELEASE_GUIDE_FILES,
    build_development_bundle,
    extract_verified_zip,
)


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "CodeSpyglass source ü"
    root.mkdir()
    (root / "src/codespyglass").mkdir(parents=True)
    (root / "install").mkdir()
    (root / "docs").mkdir()
    for path in [
        "pyproject.toml",
        "uv.lock",
        "README.md",
        "CodeSpyglass.cmd",
        "CodeSpyglass.command",
        "codespyglass.sh",
        "install/bootstrap.sh",
        "install/bootstrap.ps1",
        "install/uv-pins.tsv",
        "src/codespyglass/__init__.py",
        *RELEASE_GUIDE_FILES,
    ]:
        (root / path).write_text("authored inert fixture\n")
    (root / ".env").write_text("PRIVATE_MARKER")
    (root / "src/codespyglass/.env").write_text("PRIVATE_MARKER")
    (root / "docs/competitor-reports").mkdir(parents=True)
    (root / "docs/competitor-reports/private.pdf").write_bytes(b"PRIVATE_MARKER")
    return root


def test_development_bundle_is_deterministic_and_not_a_production_release(source, tmp_path):
    options = {
        "release_id": "0.1.0-dev.1",
        "source_revision": "a" * 40,
        "created_at": datetime(2026, 12, 10, tzinfo=UTC),
    }
    first = build_development_bundle(source, tmp_path / "first", **options)
    second = build_development_bundle(source, tmp_path / "second", **options)
    assert first["archive_sha256"] == second["archive_sha256"]
    raw = Path(first["manifest"]).read_bytes()
    assert raw == Path(second["manifest"]).read_bytes()
    manifest = load_release_manifest(
        raw,
        first["manifest_sha256"],
        allow_development=True,
        now=datetime(2026, 12, 10, tzinfo=UTC),
    )
    assert all(item.status == "candidate" for item in manifest.platforms)
    with pytest.raises(ReleaseError, match="Development releases"):
        load_release_manifest(raw, first["manifest_sha256"], now=datetime(2026, 12, 10, tzinfo=UTC))
    with zipfile.ZipFile(first["archive"]) as archive:
        assert ".env" not in archive.namelist()
        assert not any("competitor" in name for name in archive.namelist())
        assert all(b"PRIVATE_MARKER" not in archive.read(name) for name in archive.namelist())
    installed = tmp_path / "installed"
    files = extract_verified_zip(
        Path(first["archive"]),
        installed,
        expected_sha256=first["archive_sha256"],
        expected_size=first["archive_bytes"],
    )
    assert "codespyglass.sh" in files
    assert (installed / "codespyglass.sh").read_bytes() == (source / "codespyglass.sh").read_bytes()
    if os.name != "nt":  # Windows has no POSIX execute bit.
        assert stat.S_IMODE((installed / "codespyglass.sh").stat().st_mode) & 0o100


def test_builder_rejects_symlinked_runtime_source(source, tmp_path):
    (source / "src/codespyglass/private.py").symlink_to(source / ".env")
    with pytest.raises(ReleaseError):
        build_development_bundle(
            source, tmp_path / "release", release_id="0.1.0-dev.1", source_revision="a" * 40
        )


def test_builder_never_overwrites_existing_output_or_writes_inside_source(source, tmp_path):
    output = tmp_path / "release"
    output.mkdir()
    (output / "keep").write_text("keep")
    for destination in [output, source / "release"]:
        with pytest.raises(ReleaseError):
            build_development_bundle(
                source, destination, release_id="0.1.0-dev.1", source_revision="a" * 40
            )
    assert (output / "keep").read_text() == "keep"


@pytest.mark.parametrize(
    "names",
    [
        ["../escape"],
        ["/absolute"],
        ["C:/drive"],
        ["back\\slash"],
        ["same", "same"],
        ["Case", "case"],
        ["NUL"],
        ["file."],
    ],
)
def test_archive_paths_cannot_escape_or_collide(names, tmp_path):
    archive = tmp_path / "unsafe.zip"
    warning = (
        pytest.warns(UserWarning, match="Duplicate name")
        if len(names) != len(set(names))
        else nullcontext()
    )
    with warning, zipfile.ZipFile(archive, "w") as stream:
        for name in names:
            # ZipInfo turns os.sep into "/" on Windows; keep the name literal.
            info = zipfile.ZipInfo(name)
            info.filename = name
            info.external_attr = 0o600 << 16
            stream.writestr(info, b"inert")
    with pytest.raises(ReleaseError):
        extract_verified_zip(
            archive,
            tmp_path / "staging",
            expected_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
            expected_size=archive.stat().st_size,
        )
    assert not (tmp_path / "escape").exists()
    assert not (tmp_path / "staging").exists()


def test_archive_path_replacement_cannot_replace_the_verified_bytes(tmp_path, monkeypatch):
    archive = tmp_path / "release.zip"
    with zipfile.ZipFile(archive, "w") as stream:
        stream.writestr("safe", b"original")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    size = archive.stat().st_size
    original = zipfile.ZipFile

    def replaced(value, *args, **kwargs):
        archive.write_bytes(b"changed after verification")
        return original(value, *args, **kwargs)

    monkeypatch.setattr(zipfile, "ZipFile", replaced)
    destination = tmp_path / "staging"
    extract_verified_zip(archive, destination, expected_sha256=digest, expected_size=size)
    assert (destination / "safe").read_bytes() == b"original"


def test_archive_digest_size_and_links_are_checked_before_activation(tmp_path):
    archive = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive, "w") as stream:
        info = zipfile.ZipInfo("link")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        stream.writestr(info, "outside")
    for digest, size in [
        ("0" * 64, archive.stat().st_size),
        (hashlib.sha256(archive.read_bytes()).hexdigest(), 1),
        (hashlib.sha256(archive.read_bytes()).hexdigest(), archive.stat().st_size),
    ]:
        with pytest.raises(ReleaseError):
            extract_verified_zip(
                archive, tmp_path / "staging", expected_sha256=digest, expected_size=size
            )
    assert not (tmp_path / "staging").exists()
