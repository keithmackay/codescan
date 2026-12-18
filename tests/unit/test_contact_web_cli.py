"""The website command shares explicit, private saved-contact behavior."""

import pytest

from codespyglass import web_cli
from codespyglass.contact_config import contact_config_path, load_saved_contact, save_saved_contact
from codespyglass.run_contact import RunContact


@pytest.fixture
def website(tmp_path, monkeypatch):
    calls = []

    def assess(url, tools, **kwargs):
        calls.append(kwargs)
        return {"status": "completed"}

    monkeypatch.setattr(web_cli, "assess_website", assess)
    monkeypatch.setattr(web_cli, "write_website_report", lambda *args: tmp_path / "report.html")
    return ["https://example.com", "--axe"], calls


def test_website_interactive_first_entry_reuse_and_replacement(website, monkeypatch):
    arguments, calls = website
    answers = iter(["First Owner", "first@example.com", "+1 202 555 0123"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    assert web_cli.main(arguments + ["--interactive"]) == 0
    assert load_saved_contact() == calls[-1]["contact"]
    answers = iter(["y"])
    assert web_cli.main(arguments + ["--interactive"]) == 0
    assert calls[-1]["contact"] == RunContact("First Owner", "first@example.com", "+1 202 555 0123")
    answers = iter(["n", "Next Owner", "next@example.com", ""])
    assert web_cli.main(arguments + ["--interactive"]) == 0
    assert (
        load_saved_contact() == calls[-1]["contact"] == RunContact("Next Owner", "next@example.com")
    )


def test_website_unattended_reuse_requires_flag_and_does_not_prompt(website, monkeypatch):
    arguments, calls = website
    saved = RunContact("Saved Owner", "owner@example.com")
    save_saved_contact(saved)
    before = contact_config_path().read_bytes()
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("No unattended prompt"))
    assert web_cli.main(arguments) == 0
    assert calls[-1]["contact"] is None
    assert web_cli.main(arguments + ["--use-saved-contact"]) == 0
    assert calls[-1]["contact"] == saved
    assert contact_config_path().read_bytes() == before


def test_website_unattended_explicit_fields_do_not_update_profile(website):
    arguments, calls = website
    saved = RunContact("Saved Owner", "owner@example.com")
    save_saved_contact(saved)
    assert (
        web_cli.main(
            arguments + ["--contact-name", "New Owner", "--contact-email", "new@example.com"]
        )
        == 0
    )
    assert calls[-1]["contact"] == RunContact("New Owner", "new@example.com")
    assert load_saved_contact() == saved


@pytest.mark.parametrize(
    "options", [["--use-saved-contact"], ["--use-saved-contact", "--contact-name", "PRIVATE_NAME"]]
)
def test_website_invalid_saved_reuse_starts_no_assessment(website, options, capsys):
    arguments, calls = website
    assert web_cli.main(arguments + options) == 2
    assert calls == []
    assert "PRIVATE_NAME" not in capsys.readouterr().err


@pytest.mark.parametrize("error", ["q", EOFError, KeyboardInterrupt])
def test_website_cancellation_preserves_saved_contact(website, monkeypatch, error):
    arguments, calls = website
    save_saved_contact(RunContact("Saved Owner", "owner@example.com"))
    before = contact_config_path().read_bytes()

    def ask(prompt):
        if isinstance(error, str):
            return error
        raise error

    monkeypatch.setattr("builtins.input", ask)
    assert web_cli.main(arguments + ["--interactive"]) == 130
    assert calls == []
    assert contact_config_path().read_bytes() == before
