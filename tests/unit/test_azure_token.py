import base64

import pytest

from codespyglass.insights.hosted import resolve_azure_authorization
from codespyglass.integrations.azure_boards import collect_azure_boards
from codespyglass.integrations.azure_token import azure_devops_token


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


def test_pat_scope_list_marks_exactly_the_scopes_codespyglass_reads_as_collected():
    from codespyglass.integrations.azure_token import ADO_PAT_SCOPES

    required = [s for s in ADO_PAT_SCOPES if s.required]
    assert [(s.label, s.identifier, s.collected) for s in required] == [
        ("Code (Read)", "vso.code", True),
        ("Work Items (Read)", "vso.work", True),
    ]
    optional = [s for s in ADO_PAT_SCOPES if not s.required]
    assert [s.identifier for s in optional] == [
        "vso.build",
        "vso.analytics",
        "vso.advsec",
        "vso.test",
        "vso.release",
        "vso.project",
        "vso.packaging",
        "vso.wiki",
        "vso.agentpools",
    ]
    assert [s.identifier for s in optional if s.recommended] == [
        "vso.build",
        "vso.analytics",
        "vso.test",
    ]
    # Flipped only for the scopes the pipeline and policy groups call (ado_pipelines).
    assert [s.identifier for s in optional if s.collected] == [
        "vso.build",
        "vso.analytics",
        "vso.advsec",
        "vso.test",
    ]
    for scope in ADO_PAT_SCOPES:
        assert not any(word in scope.identifier for word in ("manage", "write", "full"))
    ids = {s.identifier for s in ADO_PAT_SCOPES}
    assert not ids & {"vso.threads_full", "vso.auditlog"}


def test_guided_scope_text_is_short_and_points_to_the_readme():
    from codespyglass.integrations.azure_token import pat_scope_lines

    lines = pat_scope_lines()
    assert lines[0] == "Required:"
    assert sum("vso.code" in x or "vso.work)" in x for x in lines) == 2
    text = "\n".join(lines)
    assert "Recommended optional (read-only; each adds pipeline evidence" in text
    assert "not used by CodeSpyglass yet" not in text
    assert "Build (Read) (vso.build)" in text and "Analytics (Read) (vso.analytics)" in text
    assert "Test Management (Read) (vso.test)" in text
    assert "vso.advsec" not in text and "vso.wiki" not in text
    assert "README" in lines[-1] and "Azure DevOps (ADO) repositories" in lines[-1]


def test_scope_table_marks_used_and_unused_optional_scopes():
    from codespyglass.integrations.azure_token import ADO_PAT_SCOPES, pat_scope_table

    rows = pat_scope_table().splitlines()[2:]
    assert len(rows) == len(ADO_PAT_SCOPES)
    tiers = [row.split("|")[3].strip() for row in rows]
    assert tiers == ["Required"] * 2 + ["Recommended optional"] * 3 + ["Optional"] * 6
    used = {"vso.code", "vso.work", "vso.build", "vso.analytics", "vso.test", "vso.advsec"}
    for row in rows:
        identifier = row.split("|")[2].strip().strip("`")
        expected = "| yes |" if identifier in used else "| no; CodeSpyglass does not use it yet |"
        assert row.endswith(expected), identifier


def test_guided_instructions_and_docs_tables_read_the_same_scope_list():
    from pathlib import Path

    from codespyglass.credential_prompts import azure_instructions
    from codespyglass.integrations.azure_token import pat_scope_lines, pat_scope_table

    text = "\n".join(azure_instructions("contoso"))
    assert all(line in text for line in pat_scope_lines("     "))
    assert "tick the required read scopes" in text and "Read & write, Manage or Full access" in text
    root = Path(__file__).resolve().parents[2]
    for doc in (root / "README.md", root / "docs" / "EXECUTIVE_BRIEF.md"):
        body = doc.read_text()
        start = body.index("<!-- ado-pat-scopes:start")
        table = body[body.index("\n", start) + 1 : body.index("<!-- ado-pat-scopes:end -->")]
        assert table.strip() == pat_scope_table(), f"regenerate the table in {doc.name}"
        assert "vso.threads_full" in body and "vso.auditlog" in body  # the do-not-tick note
