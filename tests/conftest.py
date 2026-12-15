"""Keep all test preferences and saved contacts away from real user settings."""

import pytest


@pytest.fixture(autouse=True)
def isolated_codescan_config(tmp_path, monkeypatch):
    monkeypatch.setenv("CODESCAN_CONFIG_DIR", str(tmp_path / "isolated-codescan-config"))
