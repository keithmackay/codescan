"""Collect, confirm and remember a validated report contact on this computer."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from codespyglass.contact_config import ContactConfigError, load_saved_contact, save_saved_contact
from codespyglass.run_contact import (
    RunContact,
    RunContactError,
    validate_contact_email,
    validate_contact_name,
    validate_contact_phone,
)

_Value = TypeVar("_Value", str, str | None)


class ContactPromptCancelled(Exception):
    """The person cancelled contact entry before analysis began."""


def _value(
    supplied: str | None,
    prompt: str,
    validator: Callable[[object], _Value],
    ask: Callable[[str], str],
    tell: Callable[[str], None],
) -> _Value:
    answer = supplied
    while True:
        if answer is None:
            answer = ask(prompt)
            if answer.strip().casefold() in {"q", "quit", "cancel"}:
                raise ContactPromptCancelled
        try:
            return validator(answer)
        except RunContactError as exc:
            tell(str(exc))
            answer = None


def collect_run_contact(
    ask: Callable[[str], str],
    tell: Callable[[str], None],
    *,
    name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    require_saved: bool = False,
    target_root: Path | None = None,
) -> RunContact:
    """Confirm saved details or collect and remember a complete replacement.

    Explicit supplied fields take precedence. A complete CLI name/email pair
    needs no optional-phone question. Nothing is saved until all fields validate;
    EOF and keyboard interruption are handled by the calling user interface.
    """
    tell(
        "Report contact — shown in this report and saved locally for future runs. Enter q to cancel."
    )
    if all(value is None for value in (name, email, phone)):
        try:
            saved = load_saved_contact(target=target_root)
        except ContactConfigError:
            if require_saved:
                raise
            tell("Saved contact details could not be read safely. Enter the contact for this run.")
            saved = None
        if saved is None and require_saved:
            raise ValueError(
                "No saved report contact is available. Use guided setup or --interactive to save one."
            )
        if saved is not None:
            tell(f"Saved contact: {saved.name} <{saved.email}>")
            tell("Phone: " + (saved.phone or "not provided"))
            while True:
                answer = ask("Use these contact details? [Y/n]: ").strip().casefold()
                if answer in {"q", "quit", "cancel"}:
                    raise ContactPromptCancelled
                if answer in {"", "y", "yes"}:
                    return saved
                if answer in {"n", "no"}:
                    break
                tell("Enter y to use the saved contact, n to replace it, or q to cancel.")
    offer_phone = name is None or email is None
    contact_name = _value(name, "Contact name: ", validate_contact_name, ask, tell)
    contact_email = _value(email, "Contact email: ", validate_contact_email, ask, tell)
    contact_phone = (
        _value(phone, "Contact phone (optional): ", validate_contact_phone, ask, tell)
        if offer_phone or phone is not None
        else None
    )
    contact = RunContact(contact_name, contact_email, contact_phone)
    try:
        save_saved_contact(contact, target=target_root)
    except ContactConfigError:
        tell("The contact could not be saved safely. It will still appear in this run's report.")
    return contact


def require_saved_run_contact(*, target_root: Path | None = None) -> RunContact:
    """Load explicitly requested saved details without prompting or changing them."""
    contact = load_saved_contact(target=target_root)
    if contact is None:
        raise ValueError(
            "No saved report contact is available. Use guided setup or --interactive to save one."
        )
    return contact
