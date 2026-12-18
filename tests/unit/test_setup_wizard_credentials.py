"""Guided Azure DevOps token and Anthropic API key steps; no network, getpass or real config."""

import json
import shutil
import stat
import subprocess
import sys
import urllib.error

import pytest

from codespyglass import env_file
from codespyglass import setup_wizard as wizard
from codespyglass.assessment_store import load_assessment_profile
from codespyglass.contact_config import save_saved_contact
from codespyglass.credential_checks import check_anthropic_api_key, check_azure_devops_token
from codespyglass.env_file import env_file_path, save_credential
from codespyglass.run_contact import RunContact

TARGET = ("contoso", "Platform", "service")
ADO_NEW = "PLANTEDadoNEWtoken0123456789abcdef"
ADO_OLD = "PLANTEDadoOLDtoken0123456789abcdef"
API_NEW = "sk-ant-PLANTED-new-key-0123456789"
API_OLD = "sk-ant-PLANTED-old-key-0123456789"
SECRETS = (ADO_NEW, ADO_OLD, API_NEW, API_OLD)


@pytest.fixture
def guided(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    (root / "main.py").write_text("print('example')\n")
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(tmp_path / "settings"))
    monkeypatch.delenv("CODESPYGLASS_REPORTS_DIR", raising=False)
    save_saved_contact(RunContact("Report Contact", "contact@example.com"))
    state = {"calls": [], "statuses": {}, "checked": [], "results": None}

    def scan(**kwargs):
        state["calls"].append(kwargs)
        (kwargs["output"] / "report.html").write_text("report " + repr(kwargs))
        if state["results"] is not None:
            (kwargs["output"] / "results.json").write_text(json.dumps(state["results"]))

    def transport(url, headers):
        value = headers.get("x-api-key") or headers["Authorization"]
        state["checked"].append(url)
        status = next(
            (code for secret, code in state["statuses"].items() if secret in _decoded(value)), 200
        )
        if isinstance(status, Exception):
            raise status
        return status

    monkeypatch.setattr(wizard, "write_scan", scan)
    monkeypatch.setattr(wizard, "_recommend", lambda root: [])
    monkeypatch.setattr(wizard, "_prepare", lambda ids, root: [])
    monkeypatch.setattr(wizard, "_hosted_remotes", lambda root, discovery: {"azure-devops": TARGET})
    monkeypatch.setattr(wizard, "_azure_cli_signed_in", lambda: False)
    monkeypatch.setattr(wizard, "_github_token_available", lambda: True)
    monkeypatch.setattr(wizard, "_claude_installed", lambda: True)
    monkeypatch.setattr(
        wizard,
        "_check_azure",
        lambda target, token: check_azure_devops_token(target, token, transport),
    )
    monkeypatch.setattr(
        wizard, "_check_anthropic", lambda key: check_anthropic_api_key(key, transport)
    )
    state["root"] = root
    return state


def _decoded(header):
    import base64

    if header.startswith("Basic "):
        return base64.b64decode(header[6:]).decode()
    return header


def _run(guided, sections, secrets=(), answers=None):
    prompts, output, secret_prompts = [], [], []
    remaining = list(secrets)

    def ask(prompt):
        prompts.append(prompt)
        if prompt.startswith("Report sections"):
            return sections
        if prompt.startswith("Use these contact details"):
            return ""
        for prefix, value in (answers or {}).items():
            if prompt.startswith(prefix):
                return value
        pytest.fail(f"unexpected prompt: {prompt}")

    def secret(prompt):
        secret_prompts.append(prompt)
        return remaining.pop(0)

    status = wizard.run_setup_wizard(
        guided["root"],
        input_fn=ask,
        output_fn=output.append,
        open_fn=lambda uri: True,
        secret_fn=secret,
    )
    assert remaining == [], "every scripted secret entry should be consumed"
    return status, prompts, output, secret_prompts


def _fresh_process():
    """A later run starts with nothing in memory."""
    env_file.forget_loaded()


def _saved_text():
    path = env_file_path()
    return path.read_text() if path.exists() else ""


def test_default_sections_ask_no_credential_question(guided):
    status, _, output, secret_prompts = _run(guided, "composition")
    assert status == 0 and secret_prompts == []
    assert guided["calls"][0]["insight_options"] is None
    assert not env_file_path().exists()
    assert not any(line.startswith(("Hosted flow", "Azure DevOps", "AI review")) for line in output)


def test_ado_entry_is_explained_saved_privately_and_not_asked_again(guided):
    status, _, output, secret_prompts = _run(guided, "composition,hosted-flow", [ADO_NEW])
    assert status == 0
    text = "\n".join(output)
    assert "Required:" in text and "Code (Read) (vso.code)" in text
    assert "Work Items (Read) (vso.work)" in text and "Recommended optional (read-only" in text
    assert "https://dev.azure.com/contoso" in text
    assert "use-personal-access-tokens-to-authenticate" in text
    assert "az login" in text
    assert "analytics.dev.azure.com and advsec.dev.azure.com" in text
    assert "reduced to counts. No source code is sent." in text
    assert f"Saved ADO_TOKEN to {env_file_path()}" in text
    assert "codespyglass credentials remove ADO_TOKEN" in text
    assert len(secret_prompts) == 1 and "hidden" in secret_prompts[0]
    assert f"ADO_TOKEN={ADO_NEW}" in _saved_text()
    if sys.platform != "win32":
        assert stat.S_IMODE(env_file_path().stat().st_mode) == 0o600
    options = guided["calls"][0]["insight_options"]
    assert options.hosted == ("azure-devops",) and options.llm_provider is None
    # Hosted collection runs on the repositories that section discovers.
    assert "repository" in guided["calls"][0]["report_sections"]
    assert any("repository activity section; it is included" in line for line in output)
    assert guided["checked"][0].startswith(
        "https://dev.azure.com/contoso/Platform/_apis/git/repositories/service"
    )

    _fresh_process()
    status, _, output, secret_prompts = _run(guided, "composition,hosted-flow")
    assert status == 0 and secret_prompts == []
    assert any("using the token from your saved credentials file" in line for line in output)
    assert guided["calls"][1]["insight_options"].hosted == ("azure-devops",)


def test_skip_continues_with_ado_unavailable_and_asks_once(guided):
    status, _, output, secret_prompts = _run(guided, "composition,hosted-flow", [""])
    assert status == 0 and len(secret_prompts) == 1
    assert any("reported as unavailable for this scan" in line for line in output)
    assert not env_file_path().exists()
    assert guided["calls"][0]["insight_options"].hosted == ("azure-devops",)


def test_environment_token_is_used_without_a_prompt(guided, monkeypatch):
    monkeypatch.setenv("ADO_TOKEN", ADO_OLD)
    status, _, output, secret_prompts = _run(guided, "composition,hosted-flow")
    assert status == 0 and secret_prompts == []
    assert any("ADO_TOKEN environment variable" in line for line in output)
    assert not env_file_path().exists()


def test_azure_cli_sign_in_needs_no_token(guided, monkeypatch):
    monkeypatch.setattr(wizard, "_azure_cli_signed_in", lambda: True)
    status, _, output, secret_prompts = _run(guided, "composition,hosted-flow")
    assert status == 0 and secret_prompts == []
    assert any("using your Azure CLI sign-in" in line for line in output)
    assert guided["checked"] == []


def test_expired_saved_token_is_replaced_after_a_new_one_is_accepted(guided):
    save_credential("ADO_TOKEN", ADO_OLD)
    _fresh_process()
    guided["statuses"] = {ADO_OLD: 401}
    status, _, output, secret_prompts = _run(
        guided, "composition,hosted-flow", ["short", ADO_OLD, ADO_NEW]
    )
    assert status == 0 and len(secret_prompts) == 3
    text = "\n".join(output)
    assert "appears invalid or expired" in text
    assert "does not look like a Azure DevOps token" in text or "does not look like" in text
    assert text.count("Azure DevOps rejected the token") == 2
    assert f"ADO_TOKEN={ADO_NEW}" in _saved_text() and ADO_OLD not in _saved_text()


def test_rejected_token_is_kept_when_the_user_skips_replacement(guided):
    save_credential("ADO_TOKEN", ADO_OLD)
    _fresh_process()
    guided["statuses"] = {ADO_OLD: 403}
    status, *_ = _run(guided, "composition,hosted-flow", [""])
    assert status == 0
    assert f"ADO_TOKEN={ADO_OLD}" in _saved_text()


@pytest.mark.parametrize("failure", [429, 500, 503, OSError("offline")])
def test_transient_check_failure_neither_prompts_nor_deletes(guided, failure):
    save_credential("ADO_TOKEN", ADO_OLD)
    _fresh_process()
    guided["statuses"] = {ADO_OLD: failure}
    status, _, output, secret_prompts = _run(guided, "composition,hosted-flow")
    assert status == 0 and secret_prompts == []
    assert any("Continuing with the token" in line for line in output)
    assert f"ADO_TOKEN={ADO_OLD}" in _saved_text()


def test_new_token_is_saved_when_validation_is_unconfirmed(guided):
    guided["statuses"] = {ADO_NEW: 503}
    status, _, output, _ = _run(guided, "composition,hosted-flow", [ADO_NEW])
    assert status == 0 and any("Saving it anyway" in line for line in output)
    assert f"ADO_TOKEN={ADO_NEW}" in _saved_text()


def test_no_supported_remote_offers_nothing(guided, monkeypatch):
    monkeypatch.setattr(wizard, "_hosted_remotes", lambda root, discovery: {})
    status, _, output, secret_prompts = _run(guided, "composition,hosted-flow")
    assert status == 0 and secret_prompts == []
    assert guided["calls"][0]["insight_options"] is None
    assert any("no GitHub or Azure DevOps remote" in line for line in output)


def test_github_remote_is_offered_github_only(guided, monkeypatch):
    monkeypatch.setattr(wizard, "_hosted_remotes", lambda root, discovery: {"github": None})
    monkeypatch.setattr(wizard, "_github_token_available", lambda: False)
    status, _, output, secret_prompts = _run(guided, "composition,hosted-flow")
    assert status == 0 and secret_prompts == []
    assert guided["calls"][0]["insight_options"].hosted == ("github",)
    assert any("codespyglass credentials set GITHUB_TOKEN" in line for line in output)
    assert not any(line.startswith(("Hosted flow (Azure", "Azure DevOps")) for line in output)


AI = {"AI provider": "anthropic-api", "Also send short source excerpts": ""}


def test_api_key_entry_is_explained_saved_remembered_and_reused(guided):
    status, prompts, output, secret_prompts = _run(guided, "composition,ai-review", [API_NEW], AI)
    assert status == 0 and len(secret_prompts) == 1
    text = "\n".join(output)
    assert "https://platform.claude.com/keys/api-keys" in text
    assert "https://platform.claude.com/docs/en/get-api-key" in text
    assert f"Saved ANTHROPIC_API_KEY to {env_file_path()}" in text
    assert f"ANTHROPIC_API_KEY={API_NEW}" in _saved_text()
    options = guided["calls"][0]["insight_options"]
    assert (options.llm_provider, options.llm_excerpts, options.hosted) == (
        "anthropic-api",
        False,
        (),
    )
    assert guided["checked"] == ["https://api.anthropic.com/v1/models?limit=1"]
    profile = load_assessment_profile(guided["root"])
    assert (profile.ai_provider, profile.ai_excerpts) == ("anthropic-api", False)
    assert "ai-review" in profile.sections

    _fresh_process()
    status, prompts, output, secret_prompts = _run(
        guided,
        "composition,ai-review",
        answers={"AI provider": "", "Also send short source excerpts": "y"},
    )
    assert status == 0 and secret_prompts == []
    assert any("[anthropic-api]" in prompt for prompt in prompts)
    options = guided["calls"][1]["insight_options"]
    assert (options.llm_provider, options.llm_excerpts) == ("anthropic-api", True)
    assert load_assessment_profile(guided["root"]).ai_excerpts is True


def test_api_key_skip_runs_no_ai_review(guided):
    status, _, output, _ = _run(guided, "composition,ai-review", [""], AI)
    assert status == 0
    assert guided["calls"][0]["insight_options"] is None
    assert any("The AI review will not run" in line for line in output)
    assert not env_file_path().exists()


def test_rejected_api_key_is_reprompted_and_replaced(guided):
    save_credential("ANTHROPIC_API_KEY", API_OLD)
    _fresh_process()
    guided["statuses"] = {API_OLD: 401}
    status, _, output, _ = _run(guided, "composition,ai-review", [API_NEW], AI)
    assert status == 0
    assert any("appears invalid or expired" in line for line in output)
    assert f"ANTHROPIC_API_KEY={API_NEW}" in _saved_text() and API_OLD not in _saved_text()


def test_key_rejected_during_the_scan_offers_a_replacement_for_next_run(guided):
    save_credential("ANTHROPIC_API_KEY", API_OLD)
    _fresh_process()
    guided["results"] = {
        "insights": {
            "llm": {
                "provider": "anthropic-api",
                "failures": [
                    (
                        "work_mix: The Anthropic API rejected the API key; it may be invalid, "
                        "revoked or expired. Check ANTHROPIC_API_KEY."
                    )
                ],
            }
        }
    }
    status, _, output, _ = _run(guided, "composition,ai-review", [API_NEW], AI)
    assert status == 0
    assert any("was rejected during the scan" in line for line in output)
    assert f"ANTHROPIC_API_KEY={API_NEW}" in _saved_text()


def test_claude_cli_provider_needs_no_key(guided):
    answers = {"AI provider": "claude-cli", "Also send short source excerpts": "n"}
    status, _, _, secret_prompts = _run(guided, "composition,ai-review", answers=answers)
    assert status == 0 and secret_prompts == []
    assert guided["calls"][0]["insight_options"].llm_provider == "claude-cli"
    assert not env_file_path().exists()


def test_missing_claude_cli_points_to_setup_and_can_be_skipped(guided, monkeypatch):
    monkeypatch.setattr(wizard, "_claude_installed", lambda: False)
    answers = {"AI provider": "claude-cli", "Press Enter after installing": "skip"}
    status, _, output, _ = _run(guided, "composition,ai-review", answers=answers)
    assert status == 0
    assert any("https://code.claude.com/docs/en/setup" in line for line in output)
    assert guided["calls"][0]["insight_options"] is None


def test_preference_files_never_hold_a_secret(guided):
    _run(guided, "composition,hosted-flow,ai-review", [ADO_NEW, API_NEW], AI)
    settings = env_file_path().parent
    for path in settings.rglob("*"):
        if path.is_file() and path != env_file_path():
            content = path.read_bytes()
            assert not any(secret.encode() in content for secret in SECRETS), path


@pytest.mark.skipif(shutil.which("git") is None, reason="git is required")
def test_planted_secrets_never_reach_output_reports_or_prompts_on_rejection_paths(
    tmp_path, monkeypatch
):
    """Real scan: ADO and the Anthropic API both refuse the saved credentials mid-scan."""
    from codespyglass.insights import hosted, llm

    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.py").write_text("def main():\n    return 1\n")
    git = ["git", "-C", str(root), "-c", "user.name=T", "-c", "user.email=t@example.invalid"]
    for command in (
        ["init", "-q"],
        ["remote", "add", "origin", "https://dev.azure.com/contoso/Platform/_git/service"],
        ["add", "."],
        ["commit", "-qm", "init"],
    ):
        subprocess.run([*git, *command], check=True, capture_output=True, timeout=30)
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(tmp_path / "settings"))
    monkeypatch.setenv("CODESPYGLASS_REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    save_saved_contact(RunContact("Report Contact", "contact@example.com"))
    save_credential("ADO_TOKEN", ADO_OLD)
    save_credential("ANTHROPIC_API_KEY", API_OLD)
    _fresh_process()
    sent = []

    def refuse(request, *args, **kwargs):
        sent.append(dict(request.header_items()))
        raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr(hosted.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(llm.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(wizard, "_recommend", lambda root: [])
    monkeypatch.setattr(wizard, "_azure_cli_signed_in", lambda: False)
    accepted = lambda *args: wizard.CredentialCheck("accepted", "ok")
    monkeypatch.setattr(wizard, "_check_azure", accepted)
    monkeypatch.setattr(wizard, "_check_anthropic", accepted)
    prompts, output = [], []
    answers = {
        "Report sections": "composition,quality,hosted-flow,ai-review",
        "Use these contact details": "",
        "AI provider": "anthropic-api",
        "Also send short source excerpts": "n",
    }

    def ask(prompt):
        prompts.append(prompt)
        return next(value for key, value in answers.items() if prompt.startswith(key))

    replacements = ["", ""]
    status = wizard.run_setup_wizard(
        root,
        input_fn=ask,
        output_fn=output.append,
        open_fn=lambda uri: True,
        secret_fn=lambda prompt: (prompts.append(prompt), replacements.pop(0))[1],
    )
    assert status == 0, output
    assert sent, "the stubbed services should have been called"
    assert replacements == [], "both rejected credentials should be offered for replacement"
    text = "\n".join(output + prompts)
    assert "Azure DevOps token from your saved credentials file" in text
    assert "Anthropic API key from your saved credentials file" in text
    for secret in SECRETS:
        assert secret not in text
    reports = tmp_path / "reports"
    scanned = [path for path in reports.rglob("*") if path.is_file()]
    assert any(path.name == "results.json" for path in scanned)
    results = json.loads(next(p for p in scanned if p.name == "results.json").read_text())
    assert results["insights"]["hosted"]["repositories"][0]["status"] == "unavailable"
    assert results["insights"]["llm"]["failures"]
    for path in [*scanned, *(tmp_path / "settings").rglob("*"), *(tmp_path / "cache").rglob("*")]:
        if path.is_file() and path != env_file_path():
            content = path.read_bytes()
            for secret in SECRETS:
                assert secret.encode() not in content, path
    # The saved values were kept: a rejection never deletes them.
    assert ADO_OLD in _saved_text() and API_OLD in _saved_text()


def test_journal_and_support_bundle_never_hold_saved_credentials(tmp_path):
    from codespyglass import __version__
    from codespyglass.assessment_models import AssessmentPlan, ProjectAssessmentProfile
    from codespyglass.assessment_sessions import create_session
    from codespyglass.support_bundle import (
        _json_bytes,
        build_support_bundle,
        render_support_preview,
    )

    save_credential("ADO_TOKEN", ADO_NEW)
    save_credential("ANTHROPIC_API_KEY", API_NEW)
    root = tmp_path / "project"
    root.mkdir()
    output = tmp_path / "assessment"
    plan = AssessmentPlan(
        root=root,
        output=output,
        profile=ProjectAssessmentProfile(
            sections=("composition", "repository", "hosted-flow", "ai-review"),
            ai_provider="anthropic-api",
            ai_excerpts=True,
        ),
    )
    create_session(plan)
    bundle = build_support_bundle(plan, [], codespyglass_version=__version__)
    exported = _json_bytes(bundle) + render_support_preview(bundle).encode()
    stored = [
        path.read_bytes()
        for path in env_file_path().parent.rglob("*")
        if path.is_file() and path != env_file_path()
    ]
    assert stored, "the session journal should have been written"
    for content in (*stored, exported, repr(plan.to_dict()).encode()):
        for secret in SECRETS:
            assert secret.encode() not in content


def test_all_sections_never_selects_online_features_implicitly():
    from codespyglass.sections import ONLINE_FEATURE_SECTIONS, choose_sections

    for answer in ("all", "all sections", ""):
        chosen = choose_sections(lambda prompt, value=answer: value, lambda line: None)
        assert not set(chosen) & set(ONLINE_FEATURE_SECTIONS)
    chosen = choose_sections(lambda prompt: "composition,ai-review", lambda line: None)
    assert chosen == ("composition", "ai-review")
