import base64

import pytest

from codescan.insights.hosted import resolve_azure_authorization
from codescan.integrations.azure_boards import collect_azure_boards
from codescan.integrations.azure_token import azure_devops_token


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("ADO_TOKEN", raising=False)


def test_ado_token_is_used(monkeypatch):
    monkeypatch.setenv("ADO_TOKEN", "new")
    assert azure_devops_token() == "new"


def test_empty_or_unset_ado_token_is_none(monkeypatch):
    assert azure_devops_token() is None
    monkeypatch.setenv("ADO_TOKEN", "")
    assert azure_devops_token() is None


def test_only_ado_token_is_read(monkeypatch):
    monkeypatch.setenv("AZDO_TOKEN", "old")
    assert azure_devops_token() is None


def test_hosted_authorization_uses_shared_helper(monkeypatch):
    monkeypatch.setenv("ADO_TOKEN", "new")
    expected = "Basic " + base64.b64encode(b":new").decode("ascii")
    assert resolve_azure_authorization() == expected


def test_standalone_adapter_names_ado_token_when_missing():
    missing = collect_azure_boards("org", "project")
    assert missing.status == "skipped"
    assert "ADO_TOKEN" in missing.message
