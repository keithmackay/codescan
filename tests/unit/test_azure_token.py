import base64

import pytest

from codescan.insights.hosted import resolve_azure_authorization
from codescan.integrations.azure_boards import collect_azure_boards
from codescan.integrations.azure_token import azure_devops_token


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("ADO_TOKEN", raising=False)
    monkeypatch.delenv("AZDO_TOKEN", raising=False)


def test_ado_token_is_used(monkeypatch):
    monkeypatch.setenv("ADO_TOKEN", "new")
    assert azure_devops_token() == "new"


def test_legacy_name_is_a_fallback(monkeypatch):
    monkeypatch.setenv("AZDO_TOKEN", "old")
    assert azure_devops_token() == "old"


def test_ado_token_wins_when_both_are_set(monkeypatch):
    monkeypatch.setenv("ADO_TOKEN", "new")
    monkeypatch.setenv("AZDO_TOKEN", "old")
    assert azure_devops_token() == "new"


def test_empty_ado_token_falls_back_and_nothing_set_is_none(monkeypatch):
    assert azure_devops_token() is None
    monkeypatch.setenv("ADO_TOKEN", "")
    monkeypatch.setenv("AZDO_TOKEN", "old")
    assert azure_devops_token() == "old"


def test_hosted_authorization_uses_shared_helper(monkeypatch):
    monkeypatch.setenv("AZDO_TOKEN", "old")
    monkeypatch.setenv("ADO_TOKEN", "new")
    expected = "Basic " + base64.b64encode(b":new").decode("ascii")
    assert resolve_azure_authorization() == expected


def test_hosted_authorization_accepts_legacy_name(monkeypatch):
    monkeypatch.setenv("AZDO_TOKEN", "old")
    expected = "Basic " + base64.b64encode(b":old").decode("ascii")
    assert resolve_azure_authorization() == expected


def test_standalone_adapter_reads_legacy_name_and_messages_name_ado_token(monkeypatch):
    missing = collect_azure_boards("org", "project")
    assert missing.status == "skipped"
    assert "ADO_TOKEN" in missing.message
    assert "AZDO_TOKEN" not in missing.message
    monkeypatch.setenv("AZDO_TOKEN", "old")
    monkeypatch.setattr(
        "codescan.integrations.azure_boards.urllib.request.urlopen",
        lambda *_a, **_k: (_ for _ in ()).throw(OSError("blocked")),
    )
    assert collect_azure_boards("org", "project").status != "skipped"
