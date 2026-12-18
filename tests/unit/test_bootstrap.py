import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[2]


def test_bootstrap_release_pins_are_complete_and_match_both_launchers():
    rows = list(csv.DictReader((PROJECT / "install/uv-pins.tsv").open(), delimiter="\t"))
    assert len(rows) == len({row["platform"] for row in rows}) == 8
    for row in rows:
        assert row["version"] == "0.13.10"
        assert row["url"].startswith("https://github.com/astral-sh/uv/releases/download/0.13.10/")
        assert len(row["sha256"]) == 64 and int(row["sha256"], 16)
    for name in ["bootstrap.sh", "bootstrap.ps1"]:
        source = (PROJECT / "install" / name).read_text()
        assert "0.13.10" in source and "3.12.12" in source
        assert "--locked" in source and "--no-config" in source and "--no-env-file" in source
        assert "--no-install-project" in source and "--no-build" in source
    assert (PROJECT / "uv.lock").is_file()


def _runtime(cache):
    architecture = "aarch64" if platform.machine().lower() in {"arm64", "aarch64"} else "x86_64"
    system = "macos" if sys.platform == "darwin" else "linux"
    if (
        system == "linux"
        and "musl"
        in subprocess.run(["ldd", "--version"], capture_output=True, text=True, check=False).stderr
    ):
        system = "linux-musl"
    directory = cache / "runtime" / f"uv-0.13.10-{system}-{architecture}"
    directory.mkdir(parents=True)
    return directory


@pytest.mark.skipif(
    os.name == "nt", reason="Windows launcher is exercised by the Windows managed smoke job"
)
def test_cached_launcher_uses_its_project_from_unrelated_unicode_folder_without_target_config(
    tmp_path,
):
    target = tmp_path / "working folder ü"
    target.mkdir()
    (target / "pyproject.toml").write_text("[project]\nname='untrusted-target'\n")
    (target / ".env").write_text("SHOULD_NOT_LOAD=yes\n")
    cache = tmp_path / "private runtime cache"
    runtime = _runtime(cache)
    calls = tmp_path / "calls.jsonl"
    executable = runtime / "uv"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        f"with open({str(calls)!r}, 'a') as output:\n"
        " output.write(json.dumps({'args':sys.argv[1:],'env':{key:os.environ.get(key) for key in ['UV_PROJECT_ENVIRONMENT','PYTHONPATH','UV_PROJECT','SHOULD_NOT_LOAD']}})+'\\n')\n"
        "print('uv 0.13.10 (fixture)' if sys.argv[1:] == ['--version'] else 'ok')\n"
    )
    executable.chmod(0o700)
    (runtime / "executable.sha256").write_text(hashlib.sha256(executable.read_bytes()).hexdigest())
    environment = os.environ | {
        "CODESPYGLASS_LAUNCHER_CACHE_DIR": str(cache),
        "CODESPYGLASS_OFFLINE": "1",
        "PYTHONPATH": str(target),
        "UV_PROJECT": str(target),
    }
    result = subprocess.run(
        ["/bin/bash", str(PROJECT / "codespyglass.sh"), "--version"],
        cwd=target,
        env=environment,
        capture_output=True,
        check=False,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    records = [json.loads(line) for line in calls.read_text().splitlines()]
    sync = next(row for row in records if row["args"][0] == "sync")
    run = next(row for row in records if row["args"][0] == "run")
    for row in [sync, run]:
        assert row["args"][row["args"].index("--project") + 1] == str(PROJECT)
        assert row["env"]["PYTHONPATH"] is None and row["env"]["UV_PROJECT"] is None
        assert row["env"]["SHOULD_NOT_LOAD"] is None
        assert Path(row["env"]["UV_PROJECT_ENVIRONMENT"]).is_relative_to(cache)
    assert run["args"][-2:] == ["codespyglass", "--version"]
    assert {path.name for path in target.iterdir()} == {"pyproject.toml", ".env"}


@pytest.mark.skipif(os.name == "nt", reason="POSIX bootstrap boundary")
def test_offline_first_launch_never_executes_unverified_cached_binary(tmp_path):
    cache = tmp_path / "cache"
    runtime = _runtime(cache)
    marker = tmp_path / "executed"
    executable = runtime / "uv"
    executable.write_text(f"#!/bin/sh\ntouch '{marker}'\n")
    executable.chmod(0o700)
    (runtime / "executable.sha256").write_text("0" * 64)
    result = subprocess.run(
        ["/bin/bash", str(PROJECT / "codespyglass.sh"), "--version"],
        env=os.environ
        | {"CODESPYGLASS_LAUNCHER_CACHE_DIR": str(cache), "CODESPYGLASS_OFFLINE": "1"},
        capture_output=True,
        check=False,
        text=True,
        timeout=15,
    )
    assert result.returncode != 0
    assert "not cached" in result.stderr
    assert not marker.exists()
