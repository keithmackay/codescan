import argparse

import pytest

from codespyglass import cli, env_file
from codespyglass.credential_prompts import run_credentials_command
from codespyglass.env_file import env_file_path, save_credential
from codespyglass.insights import llm
from codespyglass.integrations.azure_token import azure_devops_token

SECRET = "sk-ant-PLANTED-cli-key-0123456789"
ADO = "PLANTEDcliADOtoken0123456789"


def _args(command, name=None):
    return argparse.Namespace(credentials_command=command, name=name)


def test_status_names_sources_and_never_values(capsys, monkeypatch):
    save_credential("ANTHROPIC_API_KEY", SECRET)
    monkeypatch.setenv("ADO_TOKEN", ADO)
    env_file.forget_loaded()
    assert cli.main(["credentials", "status"]) == 0
    out = capsys.readouterr().out
    assert f"Saved credentials file: {env_file_path()}" in out
    assert f"ANTHROPIC_API_KEY: saved file {env_file_path()}" in out
    assert "ADO_TOKEN: environment variable" in out
    assert "GITHUB_TOKEN: not set" in out
    assert SECRET not in out and ADO not in out


def test_set_uses_hidden_entry_and_remove_deletes_only_that_line(capsys):
    prompts = []

    def secret(prompt):
        prompts.append(prompt)
        return f"  {ADO}  "

    assert (
        run_credentials_command(_args("set", "ADO_TOKEN"), secret=secret, interactive=lambda: True)
        == 0
    )
    assert prompts == ["ADO_TOKEN (input hidden): "]
    save_credential("GH_TOKEN", "ghp_keepthisvalue1")
    assert f"ADO_TOKEN={ADO}\n" in env_file_path().read_text()
    assert cli.main(["credentials", "remove", "ADO_TOKEN"]) == 0
    assert "ADO_TOKEN" not in env_file_path().read_text()
    assert "GH_TOKEN=ghp_keepthisvalue1" in env_file_path().read_text()
    assert ADO not in capsys.readouterr().out


def test_set_never_prompts_without_a_terminal_and_rejects_bad_values(capsys):
    def forbidden(prompt):
        pytest.fail("no prompt without a terminal")

    assert (
        run_credentials_command(
            _args("set", "ADO_TOKEN"), secret=forbidden, interactive=lambda: False
        )
        == 2
    )
    assert str(env_file_path()) in capsys.readouterr().err
    assert (
        run_credentials_command(
            _args("set", "ADO_TOKEN"), secret=lambda p: "a b", interactive=lambda: True
        )
        == 2
    )
    assert not env_file_path().exists()


def test_unknown_names_and_values_on_the_command_line_are_rejected():
    assert cli.main(["credentials", "set", "PATH"]) == 2
    assert cli.main(["credentials", "set", "ADO_TOKEN", "value"]) == 2


def test_advanced_scan_uses_a_saved_key_and_never_prompts(tmp_path, monkeypatch, capsys):
    save_credential("ANTHROPIC_API_KEY", SECRET)
    save_credential("ADO_TOKEN", ADO)
    env_file.forget_loaded()
    seen = {}

    def scan(*args, **kwargs):
        seen["key"] = llm.anthropic_api_key()
        seen["ado"] = azure_devops_token()
        seen["options"] = kwargs["insight_options"]

    monkeypatch.setattr(cli, "write_scan", scan)
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("no prompt in an unattended scan"))
    project = tmp_path / "project"
    project.mkdir()
    code = cli.main(
        ["scan", str(project), "--output", str(tmp_path / "out"), "--developer-pseudonyms",
         "--llm", "anthropic-api", "--hosted", "azure-devops"]
    )  # fmt: skip
    assert code == 0
    assert seen["key"] == SECRET and seen["ado"] == ADO
    assert seen["options"].llm_provider == "anthropic-api"
    captured = capsys.readouterr()
    assert SECRET not in captured.out + captured.err and ADO not in captured.out + captured.err


def test_advanced_scan_without_a_key_fails_fast_naming_the_env_file(tmp_path, capsys):
    code = cli.main(
        ["scan", str(tmp_path), "--output", str(tmp_path / "out"), "--llm", "anthropic-api"]
    )
    assert code == 2
    err = capsys.readouterr().err
    assert "ANTHROPIC_API_KEY" in err and str(env_file_path()) in err


def test_advanced_scan_ignores_a_launch_folder_env_inside_the_project(
    tmp_path, monkeypatch, capsys
):
    project = tmp_path / "project"
    project.mkdir()
    (project / ".env").write_text(f"ANTHROPIC_API_KEY={SECRET}\n")
    monkeypatch.setattr(env_file, "_launch_directory", lambda: project)
    code = cli.main(
        ["scan", str(project), "--output", str(tmp_path / "out"), "--llm", "anthropic-api"]
    )
    assert code == 2
    assert SECRET not in capsys.readouterr().err
