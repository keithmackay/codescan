"""Contact entry confirms saved details and commits only complete replacements."""

import pytest

from codespyglass import contact_prompt
from codespyglass.contact_config import contact_config_path, load_saved_contact, save_saved_contact
from codespyglass.contact_prompt import (
    ContactPromptCancelled,
    collect_run_contact,
    require_saved_run_contact,
)
from codespyglass.run_contact import RunContact


def _collect(answers, **supplied):
    values = iter(answers)
    prompts, messages = [], []

    def ask(prompt):
        prompts.append(prompt)
        return next(values)

    result = collect_run_contact(ask, messages.append, **supplied)
    return result, prompts, messages


def test_guided_contact_requires_name_email_and_offers_phone():
    result, prompts, messages = _collect(["  Ada Lovelace  ", " ada@example.com ", ""])
    assert result == RunContact("Ada Lovelace", "ada@example.com")
    assert prompts == ["Contact name: ", "Contact email: ", "Contact phone (optional): "]
    assert "saved locally for future runs" in messages[0]
    assert load_saved_contact() == result


def test_invalid_field_retries_preserve_other_valid_values():
    result, prompts, _ = _collect(
        ["", "Report Contact", "invalid", "contact@example.com", "phone?", "+1 202 555 0123"]
    )
    assert result == RunContact("Report Contact", "contact@example.com", "+1 202 555 0123")
    assert prompts.count("Contact name: ") == 2
    assert prompts.count("Contact email: ") == 2
    assert prompts.count("Contact phone (optional): ") == 2


def test_complete_supplied_contact_needs_no_prompts():
    result, prompts, _ = _collect([], name="Report Contact", email="contact@example.com")
    assert result == RunContact("Report Contact", "contact@example.com")
    assert prompts == []


def test_partial_supplied_contact_asks_only_missing_fields():
    result, prompts, _ = _collect(["contact@example.com", ""], name="Report Contact")
    assert result == RunContact("Report Contact", "contact@example.com")
    assert prompts == ["Contact email: ", "Contact phone (optional): "]


def test_invalid_supplied_field_is_corrected_without_reasking_valid_fields():
    result, prompts, _ = _collect(
        ["contact@example.com"],
        name="Report Contact",
        email="not-an-email",
        phone="+44 20 1234 5678",
    )
    assert result == RunContact("Report Contact", "contact@example.com", "+44 20 1234 5678")
    assert prompts == ["Contact email: "]


@pytest.mark.parametrize("answer", ["q", " QUIT ", "cancel"])
def test_contact_cancellation_is_explicit(answer):
    with pytest.raises(ContactPromptCancelled):
        _collect([answer])


@pytest.mark.parametrize("error", [EOFError, KeyboardInterrupt])
def test_interrupts_are_left_for_calling_interface(error):
    def ask(prompt):
        raise error

    with pytest.raises(error):
        collect_run_contact(ask, lambda text: None)


@pytest.mark.parametrize("answer", ["", "y", "YES"])
def test_saved_contact_is_displayed_and_confirmed_once(answer):
    saved = RunContact("Saved Owner", "owner@example.com", "+1 202 555 0123")
    save_saved_contact(saved)
    before = contact_config_path().read_bytes()
    result, prompts, messages = _collect([answer])
    assert result == saved
    assert prompts == ["Use these contact details? [Y/n]: "]
    assert any("Saved Owner <owner@example.com>" in message for message in messages)
    assert any("+1 202 555 0123" in message for message in messages)
    assert contact_config_path().read_bytes() == before


def test_declining_saved_contact_collects_full_replacement_and_clears_blank_phone():
    save_saved_contact(RunContact("Old Owner", "old@example.com", "+1 202 555 0123"))
    result, prompts, _ = _collect(["no", "New Owner", "new@example.com", ""])
    assert result == RunContact("New Owner", "new@example.com")
    assert len(prompts) == 4
    assert load_saved_contact() == result


@pytest.mark.parametrize("answers", [["q"], ["n", "q"], ["n", "New Owner", "cancel"]])
def test_cancel_during_confirmation_or_replacement_preserves_previous_contact(answers):
    saved = RunContact("Old Owner", "old@example.com", "+1 202 555 0123")
    save_saved_contact(saved)
    before = contact_config_path().read_bytes()
    with pytest.raises(ContactPromptCancelled):
        _collect(answers)
    assert contact_config_path().read_bytes() == before


@pytest.mark.parametrize("error", [EOFError, KeyboardInterrupt])
def test_interruption_during_replacement_keeps_previous_saved_contact(error):
    save_saved_contact(RunContact("Old Owner", "old@example.com"))
    before = contact_config_path().read_bytes()
    answers = iter(["n", "New Owner"])

    def ask(prompt):
        try:
            return next(answers)
        except StopIteration:
            raise error

    with pytest.raises(error):
        collect_run_contact(ask, lambda text: None)
    assert contact_config_path().read_bytes() == before


def test_confirmation_retries_invalid_choice_without_starting_replacement():
    saved = RunContact("Saved Owner", "owner@example.com")
    save_saved_contact(saved)
    result, prompts, messages = _collect(["maybe", "y"])
    assert result == saved
    assert prompts == ["Use these contact details? [Y/n]: "] * 2
    assert any("Enter y" in message for message in messages)


def test_explicit_contact_takes_precedence_and_is_saved_without_reuse_prompt():
    save_saved_contact(RunContact("Old Owner", "old@example.com"))
    result, prompts, messages = _collect([], name="New Owner", email="new@example.com")
    assert prompts == []
    assert load_saved_contact() == result == RunContact("New Owner", "new@example.com")
    assert not any("Old Owner" in message for message in messages)


def test_corrupt_saved_contact_warns_without_echo_and_can_be_replaced():
    save_saved_contact(RunContact("Old Owner", "old@example.com"))
    contact_config_path().write_text('"PRIVATE_CORRUPT_CONTACT"')
    result, _, messages = _collect(["New Owner", "new@example.com", ""])
    assert load_saved_contact() == result
    assert any("could not be read safely" in message for message in messages)
    assert "PRIVATE_CORRUPT_CONTACT" not in " ".join(messages)


def test_save_failure_keeps_valid_contact_for_this_run(monkeypatch):
    def fail(*args, **kwargs):
        from codespyglass.contact_config import ContactConfigError

        raise ContactConfigError("save_failed")

    monkeypatch.setattr(contact_prompt, "save_saved_contact", fail)
    result, _, messages = _collect(["New Owner", "new@example.com", ""])
    assert result == RunContact("New Owner", "new@example.com")
    assert any("could not be saved safely" in message for message in messages)
    assert not contact_config_path().exists()


def test_explicit_saved_contact_reuse_is_noninteractive_and_never_creates_missing_file():
    with pytest.raises(ValueError, match="No saved report contact"):
        require_saved_run_contact()
    assert not contact_config_path().exists()
    saved = RunContact("Saved Owner", "owner@example.com")
    save_saved_contact(saved)
    assert require_saved_run_contact() == saved


def test_explicit_interactive_saved_reuse_requires_existing_valid_contact():
    with pytest.raises(ValueError, match="No saved report contact"):
        _collect([], require_saved=True)
    save_saved_contact(RunContact("Old Owner", "old@example.com"))
    contact_config_path().write_text('"PRIVATE_CORRUPT_CONTACT"')
    with pytest.raises(ValueError):
        _collect([], require_saved=True)


def test_repository_contact_storage_inside_target_is_not_read_or_written(tmp_path, monkeypatch):
    target = tmp_path / "target"
    target.mkdir()
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(target / "settings"))
    result, _, messages = _collect(["New Owner", "new@example.com", ""], target_root=target)
    assert result == RunContact("New Owner", "new@example.com")
    assert list(target.iterdir()) == []
    assert any("could not be saved safely" in message for message in messages)
