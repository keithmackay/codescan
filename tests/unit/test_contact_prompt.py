"""Contact entry retries only invalid fields and never reuses past contacts."""

import pytest

from codescan.contact_prompt import ContactPromptCancelled, collect_run_contact
from codescan.run_contact import RunContact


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
    assert "not saved for future runs" in messages[0]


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
