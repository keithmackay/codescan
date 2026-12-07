"""Collect the report contact for one run without storing reusable preferences."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from codescan.run_contact import (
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
) -> RunContact:
    """Validate supplied fields and prompt for missing/invalid values only.

    A complete CLI name/email pair needs no optional-phone question. A guided
    run, or a partial CLI contact, also offers the optional phone field.
    EOF and keyboard interruption are handled by the calling user interface.
    """
    offer_phone = name is None or email is None
    tell("Report contact — shown in this report, not saved for future runs. Enter q to cancel.")
    contact_name = _value(name, "Contact name: ", validate_contact_name, ask, tell)
    contact_email = _value(email, "Contact email: ", validate_contact_email, ask, tell)
    contact_phone = (
        _value(phone, "Contact phone (optional): ", validate_contact_phone, ask, tell)
        if offer_phone or phone is not None
        else None
    )
    return RunContact(contact_name, contact_email, contact_phone)
