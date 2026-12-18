"""Keep all test preferences and saved contacts away from real user settings."""

import pytest


@pytest.fixture(autouse=True)
def isolated_codespyglass_config(tmp_path, monkeypatch):
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(tmp_path / "isolated-codespyglass-config"))


@pytest.fixture(autouse=True)
def isolated_user_folders(tmp_path, monkeypatch):
    """No test, or command a test starts, can reach the real settings or cache folders.

    This matters most for the one-time adoption of folders saved under the
    former product name, which would otherwise move a developer's real folders.
    """
    home = tmp_path / "isolated-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        monkeypatch.setenv(name, str(home / name.lower()))
    monkeypatch.setattr("codespyglass.legacy_names.startup", lambda: None)


@pytest.fixture(autouse=True)
def no_prepared_osv_binary(monkeypatch):
    """Never let a developer's prepared OSV-Scanner make a test hit the network."""
    monkeypatch.setattr(
        "codespyglass.optional_tools.prepared_osv_executable", lambda cache_dir=None: None
    )


@pytest.fixture(autouse=True)
def isolated_saved_credentials(monkeypatch):
    """No test reads a developer's .env from the working directory or keeps loaded values."""
    from codespyglass import env_file

    env_file.forget_loaded()
    monkeypatch.setattr(env_file, "_launch_directory", lambda: None)
    for name in env_file.ALLOWED_KEYS:
        monkeypatch.delenv(name, raising=False)
    yield
    env_file.forget_loaded()
