"""State, variables and saved results from before the rename from CodeScan keep working."""

from __future__ import annotations

import errno
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from codespyglass import __version__, legacy_names, program_name
from codespyglass.agent_bundle import create_agent_bundle
from codespyglass.benchmark_preview import create_benchmark_preview
from codespyglass.discovery import discover_files
from codespyglass.insights import llm
from codespyglass.optional_tools import tool_cache_root
from codespyglass.project_preferences import default_config_dir
from codespyglass.release import ReleaseManifest
from codespyglass.support_bundle import validate_support_bundle

FAKE_TOKEN = "ghp_" + "PLANTEDFAKETOKEN0123456789abcdefghijkl"
PROJECT = Path(__file__).resolve().parents[2]


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A private home for the real (unpatched) adoption code; never the developer's."""
    monkeypatch.delenv("CODESPYGLASS_CONFIG_DIR", raising=False)
    monkeypatch.setattr(legacy_names, "_warned", False)
    monkeypatch.setattr(legacy_names, "_migrated", False)
    return Path(os.environ["HOME"])


def _legacy_settings(token: str = FAKE_TOKEN) -> Path:
    legacy = default_config_dir("CodeScan", "codescan")
    (legacy / "project-preferences").mkdir(parents=True)
    (legacy / "project-preferences" / "key.json").write_text("{}", encoding="utf-8")
    env = legacy / ".env"
    env.write_text(f"GITHUB_TOKEN={token}\n", encoding="utf-8")
    if os.name != "nt":
        env.chmod(0o600)
    return legacy


def test_paths_resolve_inside_the_isolated_home(home):
    for path in (default_config_dir(), tool_cache_root(), llm.cache_root()):
        assert Path(os.environ["HOME"]) in path.parents or os.environ["LOCALAPPDATA"] in str(path)
    assert default_config_dir("CodeScan", "codescan").name in {"CodeScan", "codescan"}


def test_fresh_install_creates_nothing(home):
    stream = io.StringIO()
    outcomes = legacy_names.migrate_legacy_folders(stream=stream)
    assert set(outcomes.values()) == {"absent"}
    assert stream.getvalue() == ""
    assert not default_config_dir().exists()


def test_old_settings_move_once_with_permissions_and_load_through_the_normal_reader(home):
    from codespyglass import env_file

    legacy = _legacy_settings()
    stream = io.StringIO()
    outcomes = legacy_names.migrate_legacy_folders(stream=stream)
    current = default_config_dir()
    assert outcomes["saved settings"] == "moved"
    assert not legacy.exists()
    assert (current / "project-preferences" / "key.json").is_file()
    if os.name != "nt":
        assert stat.S_IMODE((current / ".env").stat().st_mode) == 0o600
    message = stream.getvalue()
    assert message.count("\n") == 1 and "moved your saved settings" in message
    assert "CodeScan" in message or "codescan" in message
    assert FAKE_TOKEN not in message
    env_file.load_saved_credentials()
    assert env_file.credential("GITHUB_TOKEN") == FAKE_TOKEN
    # Second run: nothing left to do and nothing printed.
    again = io.StringIO()
    assert legacy_names.migrate_legacy_folders(stream=again)["saved settings"] == "current_exists"
    assert again.getvalue() == ""


def test_existing_new_folder_wins_and_old_folder_is_untouched(home):
    legacy = _legacy_settings()
    current = default_config_dir()
    current.mkdir(parents=True)
    (current / "setup-preferences.json").write_text("{}", encoding="utf-8")
    assert legacy_names.migrate_legacy_folders(stream=io.StringIO())["saved settings"] == (
        "current_exists"
    )
    assert (legacy / ".env").read_text(encoding="utf-8").strip().endswith(FAKE_TOKEN)
    assert not (current / ".env").exists()


def test_explicit_settings_override_disables_the_settings_move(home, tmp_path, monkeypatch):
    legacy = _legacy_settings()
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(tmp_path / "chosen"))
    outcomes = legacy_names.migrate_legacy_folders(stream=io.StringIO())
    assert "saved settings" not in outcomes
    assert legacy.is_dir()
    assert not default_config_dir().exists()


def test_tool_caches_are_adopted_and_still_verified_by_content(home):
    legacy = tool_cache_root("CodeScan", "codescan")
    (legacy / "native-tools" / "osv-x").mkdir(parents=True)
    (legacy / "native-tools" / "osv-x" / "prepared.json").write_text("{}", encoding="utf-8")
    outcomes = legacy_names.migrate_legacy_folders(stream=io.StringIO())
    assert outcomes["tool cache"] == "moved"
    assert (tool_cache_root() / "native-tools" / "osv-x" / "prepared.json").is_file()
    # A marker without a matching executable digest is still rejected after the move.
    from codespyglass.optional_tools import prepared_osv_executable

    assert prepared_osv_executable(tool_cache_root() / "native-tools") is None


def test_cross_device_fallback_copies_then_removes_only_after_success(home, monkeypatch):
    legacy = _legacy_settings()
    current = default_config_dir()
    real_rename = os.rename

    def rename(source, destination):
        if Path(source) == legacy:
            raise OSError(errno.EXDEV, "cross-device link")
        return real_rename(source, destination)

    monkeypatch.setattr(legacy_names.os, "rename", rename)
    assert legacy_names.migrate_once(legacy, current) == "moved"
    assert not legacy.exists()
    assert (current / ".env").read_text(encoding="utf-8").strip().endswith(FAKE_TOKEN)
    if os.name != "nt":
        assert stat.S_IMODE((current / ".env").stat().st_mode) == 0o600
    assert not list(current.parent.glob(".*migrating*"))


def test_partial_copy_failure_leaves_the_old_folder_intact(home, monkeypatch):
    legacy = _legacy_settings()
    current = default_config_dir()

    def rename(source, destination):
        raise OSError(errno.EXDEV, "cross-device link")

    def copytree(source, destination, **options):
        Path(destination).mkdir()
        (Path(destination) / "half").write_text("partial", encoding="utf-8")
        raise shutil.Error([("a", "b", "disk full")])

    monkeypatch.setattr(legacy_names.os, "rename", rename)
    monkeypatch.setattr(legacy_names.shutil, "copytree", copytree)
    stream = io.StringIO()
    outcomes = legacy_names.migrate_legacy_folders(stream=stream)
    assert outcomes["saved settings"] == "failed"
    assert (legacy / ".env").read_text(encoding="utf-8").strip().endswith(FAKE_TOKEN)
    assert not current.exists()
    assert not list(current.parent.glob(".*migrating*"))
    assert "left unchanged" in stream.getvalue() and FAKE_TOKEN not in stream.getvalue()


def test_rename_failure_leaves_old_folder_and_continues_with_new_location(home, monkeypatch):
    legacy = _legacy_settings()

    def rename(source, destination):
        raise PermissionError(errno.EACCES, "denied")

    monkeypatch.setattr(legacy_names.os, "rename", rename)
    stream = io.StringIO()
    assert legacy_names.migrate_legacy_folders(stream=stream)["saved settings"] == "failed"
    assert legacy.is_dir() and not default_config_dir().exists()
    assert stream.getvalue().count("could not move") == 1


@pytest.mark.skipif(os.name == "nt", reason="directory symlinks need privileges on Windows")
def test_symlinked_old_folder_is_not_followed_or_moved(home, tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    (target / ".env").write_text(f"GITHUB_TOKEN={FAKE_TOKEN}\n", encoding="utf-8")
    legacy = default_config_dir("CodeScan", "codescan")
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.symlink_to(target, target_is_directory=True)
    stream = io.StringIO()
    assert legacy_names.migrate_legacy_folders(stream=stream)["saved settings"] == "linked"
    assert legacy.is_symlink() and (target / ".env").is_file()
    assert not default_config_dir().exists()
    assert "is a link" in stream.getvalue()


def test_concurrent_starts_move_exactly_once(home):
    legacy = _legacy_settings()
    current = default_config_dir()
    barrier = threading.Barrier(8)
    outcomes: list[str] = []

    def start():
        barrier.wait()
        outcomes.append(legacy_names.migrate_once(legacy, current))

    threads = [threading.Thread(target=start) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    # The folder moves exactly once. On Windows a rename works on an open handle, so a
    # start that lost the race renames the already-moved folder to its own name and also
    # succeeds; more than one start can therefore report "moved" for the same single move.
    assert outcomes.count("moved") >= 1
    assert set(outcomes) <= {"moved", "current_exists"}
    assert (current / ".env").read_text(encoding="utf-8").strip().endswith(FAKE_TOKEN)
    assert not legacy.exists()


def test_stale_variables_warn_once_by_name_without_values(home, monkeypatch):
    monkeypatch.setenv("CODESCAN_OFFLINE", "PRIVATE_VALUE")
    monkeypatch.setenv("CODESCAN_REPORTS_DIR", "/private/reports")
    monkeypatch.setenv("CODESPYGLASS_REPORTS_DIR", "/new/reports")
    stream = io.StringIO()
    assert legacy_names.warn_stale_environment(stream=stream) is True
    assert legacy_names.warn_stale_environment(stream=stream) is False
    text = stream.getvalue()
    assert text.count("\n") == 1
    assert "CODESPYGLASS_OFFLINE" in text
    assert "CODESPYGLASS_REPORTS_DIR" not in text
    assert "PRIVATE_VALUE" not in text and "/private/reports" not in text


def test_launcher_notice_suppresses_a_second_warning(home, monkeypatch):
    monkeypatch.setenv("CODESCAN_OFFLINE", "1")
    monkeypatch.setenv(legacy_names.NOTICE_SHOWN_ENV, "1")
    stream = io.StringIO()
    assert legacy_names.warn_stale_environment(stream=stream) is False
    assert stream.getvalue() == ""


def test_installed_command_adopts_old_settings_on_first_run(home):
    legacy = _legacy_settings()
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("CODESPYGLASS_")
    }
    environment["CODESCAN_CONFIG_DIR"] = "/ignored/old/location"
    result = subprocess.run(
        [sys.executable, "-m", "codespyglass", "--version"],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"codespyglass {__version__}"
    assert "set CODESPYGLASS_CONFIG_DIR instead" in result.stderr
    assert "moved your saved settings" in result.stderr
    assert FAKE_TOKEN not in result.stderr + result.stdout
    assert not legacy.exists() and (default_config_dir() / ".env").is_file()


@pytest.mark.skipif(os.name == "nt", reason="the POSIX launcher runs on macOS and Linux")
def test_launcher_adopts_the_old_runtime_cache_and_warns_about_old_variables(home, tmp_path):
    if sys.platform == "darwin":
        legacy = home / "Library" / "Caches" / "CodeScan"
        current = home / "Library" / "Caches" / "CodeSpyglass"
    else:
        legacy = Path(os.environ["XDG_CACHE_HOME"]) / "codescan"
        current = Path(os.environ["XDG_CACHE_HOME"]) / "codespyglass"
    (legacy / "packages").mkdir(parents=True)
    (legacy / "packages" / "marker").write_text("cached", encoding="utf-8")
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("CODESPYGLASS_")
    }
    environment |= {"CODESPYGLASS_OFFLINE": "1", "CODESCAN_NO_PAUSE": "PRIVATE_VALUE"}
    result = subprocess.run(
        ["bash", str(PROJECT / "install" / "bootstrap.sh"), "--version"],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
        timeout=60,
    )
    # Offline without a cached runtime stops later; adoption and the warning come first.
    assert "reusing the former CodeScan tool cache" in result.stderr
    assert "set CODESPYGLASS_NO_PAUSE instead" in result.stderr
    assert "PRIVATE_VALUE" not in result.stderr + result.stdout
    assert (current / "packages" / "marker").read_text(encoding="utf-8") == "cached"
    assert not legacy.exists()


def test_scanner_ignores_old_and_new_default_output_folders(tmp_path):
    for folder in ("codescan-output", "codespyglass-output", "src"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "app.py").write_text("print(1)\n", encoding="utf-8")
    paths = {str(getattr(item, "path", item)) for item in discover_files(tmp_path)}
    assert any("src" in path for path in paths)
    assert not any("output" in path for path in paths)


def _old_results() -> dict:
    return {
        "scan_id": "scan-old",
        "codescan_version": "0.1.0",
        "schema_version": "1.0",
        "started_at": "2026-11-12T12:00:00Z",
        "finished_at": "2026-11-12T12:01:00Z",
        "root_label": "old",
        "analyzers": [],
        "findings": [],
        "category_classifier": {"id": "codescan.file-classification", "version": "1.0"},
    }


def test_agent_bundle_reads_old_results_and_writes_the_new_key():
    bundle = json.loads(create_agent_bundle(json.dumps(_old_results())))
    assert bundle["source"]["codespyglass_version"] == "0.1.0"
    assert "codescan_version" not in json.dumps(bundle)


def test_benchmark_preview_reads_the_old_version_key():
    preview = create_benchmark_preview(json.dumps(_old_results()))
    assert preview["outgoing_payload"]["core"]["definitions"]["codespyglass_version"] == "0.1.0"


def test_support_bundle_saved_under_the_old_names_still_validates():
    old = {
        "schema_version": "1.0",
        "package_id": "2f1b9a7e-3c4d-4e5f-8a9b-0c1d2e3f4a5b",
        "created_at": "2026-12-10T12:00:00Z",
        "codescan_version": __version__,
        "assessment_schema_version": "1.0",
        "environment": {"os_family": "linux", "architecture": "x86_64"},
        "component_ids": ["axe", "codescan"],
        "stages": [],
    }
    payload = validate_support_bundle(old)
    assert payload["codespyglass_version"] == __version__
    assert payload["component_ids"] == ["axe", "codespyglass"]
    assert "codescan" not in json.dumps(payload)


def test_release_manifests_published_before_the_rename_keep_their_probe():
    raw = json.loads((PROJECT / "examples/releases/development-manifest.json").read_text())
    raw["components"][0]["readiness_probe"] = "codescan_version"
    assert ReleaseManifest.from_dict(raw).components[0].readiness_probe == "codescan_version"


@pytest.mark.parametrize(
    ("argv0", "default", "expected"),
    [
        ("/usr/local/bin/spyglass", "codespyglass", "spyglass"),
        ("C:\\Tools\\spyglass-web.exe", "codespyglass-web", "spyglass-web"),
        ("/usr/bin/codespyglass", "codespyglass", "codespyglass"),
        ("/usr/bin/spyglass", "codespyglass-web", "codespyglass-web"),
        ("__main__.py", "codespyglass", "codespyglass"),
        ("/usr/bin/codescan", "codespyglass", "codespyglass"),
    ],
)
def test_program_name_follows_the_typed_alias(monkeypatch, argv0, default, expected):
    monkeypatch.setattr(sys, "argv", [argv0.replace("\\", os.sep) if os.name == "nt" else argv0])
    if os.name != "nt" and "\\" in argv0:
        monkeypatch.setattr(sys, "argv", [argv0.rsplit("\\", 1)[-1]])
    assert program_name(default) == expected
