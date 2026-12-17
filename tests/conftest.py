"""Keep all test preferences and saved contacts away from real user settings."""

import pytest


@pytest.fixture(autouse=True)
def isolated_codescan_config(tmp_path, monkeypatch):
    monkeypatch.setenv("CODESCAN_CONFIG_DIR", str(tmp_path / "isolated-codescan-config"))


@pytest.fixture(autouse=True)
def no_prepared_osv_binary(monkeypatch):
    """Never let a developer's prepared OSV-Scanner make a test hit the network."""
    monkeypatch.setattr(
        "codescan.optional_tools.prepared_osv_executable", lambda cache_dir=None: None
    )


@pytest.fixture(autouse=True)
def isolated_saved_credentials(monkeypatch):
    """No test reads a developer's .env from the working directory or keeps loaded values."""
    from codescan import env_file

    env_file.forget_loaded()
    monkeypatch.setattr(env_file, "_launch_directory", lambda: None)
    for name in env_file.ALLOWED_KEYS:
        monkeypatch.delenv(name, raising=False)
    yield
    env_file.forget_loaded()
