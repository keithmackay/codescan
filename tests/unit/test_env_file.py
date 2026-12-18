import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from codespyglass import env_file
from codespyglass.env_file import (
    EnvFileError,
    credential,
    credential_source,
    env_file_path,
    load_saved_credentials,
    parse_env_text,
    remove_credential,
    save_credential,
)

SECRET = "PLANTED-env-secret-0123456789abcdef"
REPOSITORY = Path(__file__).resolve().parents[2]


def test_parser_reads_allowlisted_pairs_without_interpolation_or_commands():
    text = """# comment

ADO_TOKEN=plain-value-123
export ANTHROPIC_API_KEY='quoted value'
GITHUB_TOKEN="double-quoted" # trailing comment
GH_TOKEN=$(touch /tmp/never)
OTHER_SECRET=ignored-but-well-formed
UNRELATED=${ADO_TOKEN}
"""
    values, malformed = parse_env_text(text)
    # Only allowlisted names; values are literal text and nothing is expanded or run.
    assert values == {
        "ADO_TOKEN": "plain-value-123",
        "ANTHROPIC_API_KEY": "quoted value",
        "GITHUB_TOKEN": "double-quoted",
    }
    assert malformed == 1  # "$(touch /tmp/never)" has an unquoted space
    assert parse_env_text("GH_TOKEN='$(id)${HOME}'")[0] == {"GH_TOKEN": "$(id)${HOME}"}


@pytest.mark.parametrize(
    "line",
    [
        "no equals sign",
        "1BAD=value",
        "ADO_TOKEN='unterminated",
        "ADO_TOKEN='closed' trailing",
        "ADO_TOKEN=two words",
        'ADO_TOKEN="bell\x07"',
        "=value",
    ],
)
def test_malformed_lines_are_counted_and_skipped(line):
    values, malformed = parse_env_text(line + "\nADO_TOKEN_OK=1\n")
    assert malformed == 1
    assert "ADO_TOKEN" not in values


def test_last_assignment_wins_and_empty_value_unsets():
    assert parse_env_text("ADO_TOKEN=first\nADO_TOKEN=second\n")[0] == {"ADO_TOKEN": "second"}
    assert parse_env_text("ADO_TOKEN=first\nADO_TOKEN=\n")[0] == {}


def test_save_is_owner_only_atomic_and_preserves_other_lines(tmp_path):
    path = env_file_path()
    path.parent.mkdir(parents=True)
    path.write_text("# my notes\nOTHER=keep\nADO_TOKEN=old-token-1234\nADO_TOKEN=dupe-token-12\n")
    saved = save_credential("ADO_TOKEN", SECRET)
    assert saved == path
    assert path.read_text() == f"# my notes\nOTHER=keep\nADO_TOKEN={SECRET}\n"
    if sys.platform != "win32":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not [item for item in path.parent.iterdir() if item.name.startswith(".env-")]
    save_credential("ANTHROPIC_API_KEY", "sk-ant-example-key")
    assert path.read_text().endswith("ANTHROPIC_API_KEY=sk-ant-example-key\n")
    assert remove_credential("ADO_TOKEN") is True
    assert "ADO_TOKEN" not in path.read_text()
    assert "OTHER=keep" in path.read_text()
    assert remove_credential("ADO_TOKEN") is False


def test_new_file_gets_a_header_and_private_mode():
    path = save_credential("GITHUB_TOKEN", "ghp_examplevalue1234")
    lines = path.read_text().splitlines()
    assert lines[0].startswith("# CodeSpyglass saved credentials")
    assert lines[1] == "GITHUB_TOKEN=ghp_examplevalue1234"
    if sys.platform != "win32":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("name,value", [("NOT_ALLOWED", "abcdefghijk"), ("ADO_TOKEN", "a b")])
def test_save_rejects_unknown_names_and_implausible_values(name, value):
    with pytest.raises(EnvFileError) as raised:
        save_credential(name, value)
    assert value not in str(raised.value)
    assert not env_file_path().exists()


def test_atomic_write_failure_leaves_the_previous_file(monkeypatch):
    save_credential("ADO_TOKEN", "first-token-123")

    def broken(*args, **kwargs):
        raise OSError("disk full " + SECRET)

    monkeypatch.setattr(env_file.os, "replace", broken)
    with pytest.raises(EnvFileError) as raised:
        save_credential("ADO_TOKEN", SECRET)
    assert SECRET not in str(raised.value)
    assert env_file_path().read_text().endswith("ADO_TOKEN=first-token-123\n")
    assert not [p for p in env_file_path().parent.iterdir() if p.name.startswith(".env-")]


def test_precedence_entered_then_environment_then_config_then_launch(tmp_path, monkeypatch):
    launch = tmp_path / "launch"
    launch.mkdir()
    (launch / ".env").write_text("ADO_TOKEN=launch-value-1\nGH_TOKEN=launch-only-1\n")
    config = env_file_path()
    config.parent.mkdir(parents=True)
    config.write_text("ADO_TOKEN=config-value-1\n")
    config.chmod(0o600)
    monkeypatch.setattr(env_file, "_launch_directory", lambda: launch)
    assert load_saved_credentials(tmp_path / "elsewhere") == []
    assert credential("ADO_TOKEN") == "config-value-1"
    assert credential_source("ADO_TOKEN") == ("saved", config)
    assert credential("GH_TOKEN") == "launch-only-1"
    assert credential_source("GH_TOKEN") == ("launch", launch / ".env")
    monkeypatch.setenv("ADO_TOKEN", "environment-value")
    assert credential("ADO_TOKEN") == "environment-value"
    env_file.use_for_this_run("ADO_TOKEN", "typed-value-123")
    assert credential("ADO_TOKEN") == "typed-value-123"
    # Loaded values are never exported to the process environment.
    assert "GH_TOKEN" not in os.environ
    assert os.environ["ADO_TOKEN"] == "environment-value"


def test_saved_values_are_not_inherited_by_subprocesses(monkeypatch):
    save_credential("ANTHROPIC_API_KEY", SECRET)
    assert credential("ANTHROPIC_API_KEY") == SECRET
    completed = subprocess.run(
        [sys.executable, "-c", "import os; print(os.environ.get('ANTHROPIC_API_KEY', ''))"],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert SECRET not in completed.stdout


@pytest.mark.parametrize("where", ["root", "inside"])
def test_never_reads_a_launch_folder_env_inside_the_scanned_root(tmp_path, monkeypatch, where):
    root = tmp_path / "project"
    launch = root if where == "root" else root / "sub"
    launch.mkdir(parents=True)
    (launch / ".env").write_text(f"ADO_TOKEN={SECRET}\n")
    monkeypatch.setattr(env_file, "_launch_directory", lambda: launch)
    load_saved_credentials(root)
    assert credential("ADO_TOKEN") is None
    # The parent of a scanned project is not part of it.
    monkeypatch.setattr(env_file, "_launch_directory", lambda: tmp_path)
    (tmp_path / ".env").write_text("ADO_TOKEN=parent-value-1\n")
    load_saved_credentials(root)
    assert credential("ADO_TOKEN") == "parent-value-1"


def test_config_directory_inside_scanned_root_is_neither_read_nor_written(tmp_path, monkeypatch):
    root = tmp_path / "project"
    config = root / "settings"
    config.mkdir(parents=True)
    (config / ".env").write_text(f"ADO_TOKEN={SECRET}\n")
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(config))
    load_saved_credentials(root)
    assert credential("ADO_TOKEN") is None
    with pytest.raises(EnvFileError):
        save_credential("ADO_TOKEN", "replacement-123", scan_root=root)
    assert SECRET in (config / ".env").read_text()


def test_malformed_and_oversized_files_warn_without_echoing(tmp_path, monkeypatch):
    config = env_file_path()
    config.parent.mkdir(parents=True)
    config.write_text(f"ADO_TOKEN={SECRET} extra\nGH_TOKEN=good-value-1\n")
    config.chmod(0o600)
    warnings = load_saved_credentials()
    assert warnings == [f"Ignored 1 malformed line(s) in {config}."]
    assert credential("GH_TOKEN") == "good-value-1"
    assert credential("ADO_TOKEN") is None
    config.write_text("#" * (env_file.MAX_ENV_FILE_BYTES + 1))
    warnings = load_saved_credentials()
    assert len(warnings) == 1 and "larger than" in warnings[0]
    assert credential("GH_TOKEN") is None
    config.write_bytes(b"ADO_TOKEN=\xff\xfe\n")
    assert "not UTF-8" in load_saved_credentials()[0]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits and symlinks")
def test_symlinked_or_shared_files_are_reported(tmp_path, monkeypatch):
    real = tmp_path / "real.env"
    real.write_text(f"ADO_TOKEN={SECRET}\n")
    config = env_file_path()
    config.parent.mkdir(parents=True)
    config.symlink_to(real)
    warnings = load_saved_credentials()
    assert credential("ADO_TOKEN") is None
    assert warnings and "symbolic link" in warnings[0] and SECRET not in warnings[0]
    with pytest.raises(EnvFileError):
        save_credential("ADO_TOKEN", "replacement-123")
    config.unlink()
    config.write_text("ADO_TOKEN=readable-value\n")
    config.chmod(0o644)
    warnings = load_saved_credentials()
    assert credential("ADO_TOKEN") == "readable-value"
    assert any("chmod 600" in warning for warning in warnings)


def test_relative_config_override_is_a_warning_not_a_crash(monkeypatch):
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", "relative/path")
    warnings = load_saved_credentials()
    assert warnings and "absolute" in warnings[0]
    with pytest.raises(EnvFileError):
        save_credential("ADO_TOKEN", "value-123456")


def test_repository_gitignore_excludes_env_files():
    assert ".env" in (REPOSITORY / ".gitignore").read_text().splitlines()
    git = subprocess.run(
        ["git", "-C", str(REPOSITORY), "check-ignore", ".env", "sub/.env"],
        capture_output=True,
        timeout=30,
        check=False,
    )
    if git.returncode == 128:
        pytest.skip("git is unavailable for this checkout")
    assert git.returncode == 0
    assert git.stdout.split() == [b".env", b"sub/.env"]
