"""The Windows bootstrap must not depend on inherited PowerShell module paths."""

import os
import platform
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(os.name != "nt", reason="Actual Windows PowerShell bootstrap")
def test_windows_offline_bootstrap_checks_hash_without_module_autoloading(tmp_path):
    machine = platform.machine().casefold()
    architecture = "aarch64" if machine in {"arm64", "aarch64"} else "x86_64"
    cache = tmp_path / "private runtime cache ü"
    runtime = cache / "runtime" / f"uv-0.13.10-windows-{architecture}"
    runtime.mkdir(parents=True)
    (runtime / "uv.exe").write_bytes(b"UNVERIFIED_NOT_AN_EXECUTABLE")
    (runtime / "executable.sha256").write_text("0" * 64)
    modules = tmp_path / "empty-module-path"
    modules.mkdir()
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    project = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [
            str(powershell),
            "-NoLogo",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(project / "install/bootstrap.ps1"),
            "--version",
        ],
        env=os.environ
        | {
            "CODESPYGLASS_LAUNCHER_CACHE_DIR": str(cache),
            "CODESPYGLASS_OFFLINE": "1",
            "PSModulePath": str(modules),
            "PYTHONUTF8": "1",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode != 0
    message = result.stdout + result.stderr
    assert "not cached" in message
    assert "Get-FileHash" not in message
    assert "not recognized" not in message
