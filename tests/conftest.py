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
