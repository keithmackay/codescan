"""Generated standalone prototypes preserve pins, hermetic scope and offline reuse."""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from codespyglass.release_artifacts import RELEASE_GUIDE_FILES, build_development_bundle
from codespyglass.release_launchers import write_development_launchers
from codespyglass.release_loader import install_pinned_archive

PROJECT = Path(__file__).resolve().parents[2]


@pytest.fixture
def generated(tmp_path):
    source = tmp_path / "source"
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
        "install/bootstrap.ps1",
        "src/codespyglass/__init__.py",
        *RELEASE_GUIDE_FILES,
    ]:
        (source / name).write_text("authored fixture\n")
    (source / "install/bootstrap.sh").write_text(
        '#!/bin/bash\nprintf "VERIFIED_FIXTURE:%s\\n" "$*"\n'
    )
    shutil.copyfile(PROJECT / "install/uv-pins.tsv", source / "install/uv-pins.tsv")
    result = build_development_bundle(
        source, tmp_path / "release", release_id="0.1.0-dev.1", source_revision="a" * 40
    )
    details = write_development_launchers(
        Path(result["manifest"]), source / "install/uv-pins.tsv", tmp_path / "release"
    )
    return result, details


def test_generated_scripts_pin_every_download_and_do_not_bypass_os_policy(generated):
    result, details = generated
    shell = Path(result["manifest"]).parent / "CodeSpyglass-0.1.0-dev.1.sh"
    windows = shell.with_suffix(".ps1")
    assert details["development_only"] is True
    assert details["publisher_signed"] is False
    assert all(item["bytes"] < 100_000 for item in details["outputs"].values())
    for script in [shell, windows]:
        text = script.read_text()
        assert result["manifest_sha256"] in text
        assert result["archive_sha256"] in text
        assert "0.13.10" in text and "3.12.12" in text
        assert "--no-project" in text and "--no-env-file" in text
        assert "not a signed production release" in text
        assert "@HELPER@" not in text and "@UV_CASES@" not in text
        assert "-ExecutionPolicy" not in text and "Set-ExecutionPolicy" not in text
    if os.name != "nt":
        syntax = subprocess.run(
            ["bash", "-n", str(shell)], capture_output=True, text=True, check=False
        )
        assert syntax.returncode == 0, syntax.stderr


def test_generated_windows_script_parses_when_powershell_is_available(generated):
    executable = shutil.which("pwsh") or shutil.which("powershell")
    if executable is None:
        pytest.skip("PowerShell parser is not installed on this host")
    result, _ = generated
    script = Path(result["manifest"]).parent / "CodeSpyglass-0.1.0-dev.1.ps1"
    parsed = subprocess.run(
        [
            executable,
            "-NoProfile",
            "-Command",
            "$tokens=$null; $errors=$null; [System.Management.Automation.Language.Parser]::ParseFile($env:CODESPYGLASS_PARSE_SCRIPT,[ref]$tokens,[ref]$errors) | Out-Null; if ($errors.Count) {exit 1}",
        ],
        env=os.environ | {"CODESPYGLASS_PARSE_SCRIPT": str(script)},
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert parsed.returncode == 0, parsed.stderr


@pytest.mark.skipif(os.name == "nt", reason="POSIX generated launcher")
def test_generated_launcher_reuses_payload_offline_without_a_source_checkout(generated, tmp_path):
    result, _ = generated
    cache = tmp_path / "private cache ü"
    applications = cache / "applications"
    install_pinned_archive(
        Path(result["archive"]),
        Path(result["manifest"]),
        applications,
        release_id=result["release_id"],
        manifest_sha256=result["manifest_sha256"],
        allow_development=True,
    )
    system = "macos" if sys.platform == "darwin" else "linux"
    architecture = "aarch64" if platform.machine().casefold() in {"arm64", "aarch64"} else "x86_64"
    runtime = cache / "runtime" / f"uv-0.13.10-{system}-{architecture}"
    runtime.mkdir(parents=True)
    uv = runtime / "uv"
    # Authored trusted-cache fixture: execute the emitted embedded helper using this interpreter.
    uv.write_text(
        f'#!{sys.executable}\nimport os,sys\nif sys.argv[1:]==["--version"]: print("uv 0.13.10 (fixture)");sys.exit(0)\nposition=sys.argv.index("python")\nos.execv(sys.executable,[sys.executable,*sys.argv[position+1:]])\n'
    )
    uv.chmod(0o700)
    (runtime / "executable.sha256").write_text(hashlib.sha256(uv.read_bytes()).hexdigest())
    launcher = Path(result["manifest"]).parent / "CodeSpyglass-0.1.0-dev.1.sh"
    relocated = tmp_path / "standalone.sh"
    shutil.copyfile(launcher, relocated)
    shutil.rmtree(Path(result["manifest"]).parent)
    target = tmp_path / "working folder"
    target.mkdir()
    (target / ".env").write_text("PRIVATE_MARKER")
    run = subprocess.run(
        ["bash", str(relocated), "--version"],
        cwd=target,
        env=os.environ
        | {"CODESPYGLASS_LAUNCHER_CACHE_DIR": str(cache), "CODESPYGLASS_OFFLINE": "1"},
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert run.returncode == 0, run.stderr
    assert "VERIFIED_FIXTURE:--version" in run.stdout
    assert "PRIVATE_MARKER" not in run.stdout + run.stderr
    assert sorted(item.name for item in target.iterdir()) == [".env"]


def test_generated_scripts_adopt_the_former_cache_once_without_weakening_checks(generated):
    result, _ = generated
    shell = (Path(result["manifest"]).parent / "CodeSpyglass-0.1.0-dev.1.sh").read_text()
    windows = (Path(result["manifest"]).parent / "CodeSpyglass-0.1.0-dev.1.ps1").read_text()
    assert 'adopt_legacy_cache "$legacy_cache" "$default_cache"' in shell
    assert shell.index('adopt_legacy_cache "$legacy') < shell.index("unsafe_storage;; esac")
    assert "[IO.Directory]::Move($legacyCache, $currentCache)" in windows
    for script in (shell, windows):
        assert "CODESPYGLASS_LEGACY_ENV_NOTICE" in script
        assert "manifest_integrity" in script and "artifact_integrity" in script
