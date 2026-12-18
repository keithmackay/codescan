"""The initial helper runs with isolated stdlib Python and preserves owned state."""

import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from codespyglass import release_loader as loader
from codespyglass.release_artifacts import RELEASE_GUIDE_FILES, build_development_bundle


@pytest.fixture
def payload(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "src/codespyglass").mkdir(parents=True)
    (source / "install").mkdir()
    (source / "docs").mkdir()
    for name in [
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
        (source / name).write_text("authored inert fixture\n")
    return build_development_bundle(
        source, tmp_path / "release", release_id="0.1.0-dev.1", source_revision="a" * 40
    )


def install(payload, root):
    return loader.install_pinned_archive(
        Path(payload["archive"]),
        Path(payload["manifest"]),
        root,
        release_id=payload["release_id"],
        manifest_sha256=payload["manifest_sha256"],
        allow_development=True,
    )


def test_payload_activation_cached_reuse_and_corruption_recovery(payload, tmp_path):
    root = tmp_path / "private applications ü"
    app = install(payload, root)
    assert app == root / payload["release_id"]
    assert (
        loader.verified_installation(
            root, payload["release_id"], payload["manifest_sha256"], allow_development=True
        )
        == app
    )
    receipt = json.loads((app / ".release-receipt.json").read_text())
    assert receipt["state"] == "payload_verified"
    (app / "README.md").write_text("corrupt")
    assert (
        loader.verified_installation(
            root, payload["release_id"], payload["manifest_sha256"], allow_development=True
        )
        is None
    )
    assert install(payload, root) == app
    assert (app / "README.md").read_text() == "authored inert fixture\n"
    assert len(list(root.glob(".quarantine-*"))) == 1


def test_development_payload_cannot_be_used_by_default_production_path(payload, tmp_path):
    with pytest.raises(loader.BootstrapError, match="development_release"):
        loader.install_pinned_archive(
            Path(payload["archive"]),
            Path(payload["manifest"]),
            tmp_path / "cache",
            release_id=payload["release_id"],
            manifest_sha256=payload["manifest_sha256"],
        )


def test_helper_runs_under_isolated_python_without_codespyglass_imports(payload, tmp_path):
    root = tmp_path / "applications"
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            loader.__file__,
            "--root",
            str(root),
            "--release-id",
            payload["release_id"],
            "--manifest-sha256",
            payload["manifest_sha256"],
            "--manifest",
            payload["manifest"],
            "--archive",
            payload["archive"],
            "--allow-development",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert Path(result.stdout.strip()).is_dir()


def test_real_os_lock_protects_active_installation_without_deleting_lock(tmp_path):
    root = tmp_path / "applications"
    with loader.installation_lock(root):
        with (
            pytest.raises(loader.BootstrapError, match="installation_busy"),
            loader.installation_lock(root, timeout=0),
        ):
            pytest.fail("An active lock must not be recovered")
        assert (root / ".install.lock").exists()
    with loader.installation_lock(root, timeout=0):
        assert (root / ".install.lock").exists()


def test_loader_preserves_unrecognized_existing_directories(payload, tmp_path):
    root = tmp_path / "applications"
    app = root / payload["release_id"]
    app.mkdir(parents=True)
    marker = app / "keep.txt"
    marker.write_text("preserve")
    with pytest.raises(OSError):
        install(payload, root)
    assert marker.read_text() == "preserve"


def test_manifest_or_archive_corruption_never_activates(payload, tmp_path):
    root = tmp_path / "applications"
    Path(payload["archive"]).write_bytes(b"PRIVATE_MARKER changed bytes")
    with pytest.raises(loader.BootstrapError, match="artifact_integrity") as error:
        install(payload, root)
    assert "PRIVATE_MARKER" not in str(error.value)
    assert not (root / payload["release_id"]).exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX cache permission policy")
def test_insecure_cache_and_symlinks_are_rejected_without_changes(payload, tmp_path):
    real = tmp_path / "real"
    real.mkdir(mode=0o777)
    real.chmod(0o777)
    with pytest.raises(loader.BootstrapError, match="unsafe_storage"):
        install(payload, real)
    real.chmod(0o700)
    link = tmp_path / "linked"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(loader.BootstrapError, match="unsafe_storage"):
        install(payload, link)
    assert not list(real.iterdir())


def test_cached_files_cannot_be_replaced_by_symlinks(payload, tmp_path):
    root = tmp_path / "applications"
    app = install(payload, root)
    original = app / "README.md"
    content = original.read_bytes()
    original.unlink()
    outside = tmp_path / "private.txt"
    outside.write_bytes(content)
    try:
        original.symlink_to(outside)
    except OSError:
        pytest.skip("Host cannot create symbolic links")
    assert (
        loader.verified_installation(
            root, payload["release_id"], payload["manifest_sha256"], allow_development=True
        )
        is None
    )
    assert hashlib.sha256(outside.read_bytes()).hexdigest() == hashlib.sha256(content).hexdigest()


@pytest.mark.parametrize("name", ["../escape", "/absolute", "C:/drive", "NUL", "file.", "safe"])
def test_even_authenticated_bad_payloads_are_rejected_without_activation(payload, tmp_path, name):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as stream:
        stream.writestr(name, b"inert")
    manifest = json.loads(Path(payload["manifest"]).read_text())
    manifest["components"][0]["sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest["components"][0]["size_bytes"] = archive.stat().st_size
    raw = json.dumps(manifest).encode()
    manifest_path = tmp_path / "bad-manifest.json"
    manifest_path.write_bytes(raw)
    root = tmp_path / "applications"
    with pytest.raises(loader.BootstrapError):
        loader.install_pinned_archive(
            archive,
            manifest_path,
            root,
            release_id=payload["release_id"],
            manifest_sha256=hashlib.sha256(raw).hexdigest(),
            allow_development=True,
        )
    assert not (root / payload["release_id"]).exists()
    assert not (tmp_path / "escape").exists()
    assert not list(root.glob(".release-staging-*"))
