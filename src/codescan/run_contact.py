"""Validated contact supplied for one scan, separate from developer identities.

Validation checks presentation and common mailbox/phone syntax only. It never
looks up a person, sends mail, verifies a phone, or accesses the network.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import quote

MAX_CONTACT_NAME = 120
MAX_CONTACT_EMAIL = 254
MAX_CONTACT_PHONE = 64
_MESSAGES = {
    "name": "Enter a name using 1 to 120 printable characters.",
    "email": "Enter a valid email address, such as name@example.com.",
    "phone": "Enter an optional phone number using at most 64 characters, digits and common phone punctuation.",
}
_LOCAL_PART = re.compile(r"[A-Za-z0-9!#$%&'*+/^_`{|}~.-]+\Z", re.ASCII)
_DOMAIN_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z", re.ASCII)
_PHONE_PUNCTUATION = frozenset(" +()-./#xXeEtT")


class RunContactError(ValueError):
    """A static, field-specific error that never embeds contact input."""

    def __init__(self, field: str) -> None:
        self.field = field if isinstance(field, str) and field in _MESSAGES else "name"
        super().__init__(_MESSAGES[self.field])


def _printable(value: str) -> bool:
    # Inspect before trimming: an outer CR/LF/tab must not be silently accepted.
    return value.isprintable() and not any(
        unicodedata.category(character).startswith("C") for character in value
    )


def validate_contact_name(value: object) -> str:
    """Trim required printable Unicode names without changing internal spacing."""
    if not isinstance(value, str) or not _printable(value):
        raise RunContactError("name")
    normalized = value.strip()
    if not normalized or len(normalized) > MAX_CONTACT_NAME:
        raise RunContactError("name")
    return normalized


def validate_contact_email(value: object) -> str:
    """Validate a common dot-atom mailbox and canonicalize its IDNA domain."""
    if not isinstance(value, str) or not _printable(value):
        raise RunContactError("email")
    normalized = value.strip()
    if len(normalized) > MAX_CONTACT_EMAIL or normalized.count("@") != 1:
        raise RunContactError("email")
    local, domain = normalized.split("@")
    if (
        not local
        or len(local) > 64
        or not _LOCAL_PART.fullmatch(local)
        or local.startswith(".")
        or local.endswith(".")
        or ".." in local
        or not domain
        or len(domain) > 253
    ):
        raise RunContactError("email")
    try:
        ascii_domain = domain.encode("idna").decode("ascii").lower()
        if not domain.isascii():
            round_trip = ascii_domain.encode("ascii").decode("idna")
            if (
                unicodedata.normalize("NFC", domain).lower()
                != unicodedata.normalize("NFC", round_trip).lower()
            ):
                raise RunContactError("email")
    except UnicodeError:
        raise RunContactError("email") from None
    labels = ascii_domain.split(".")
    if (
        len(labels) < 2
        or len(ascii_domain) > 253
        or any(not _DOMAIN_LABEL.fullmatch(label) for label in labels)
        or not any("a" <= character <= "z" for character in labels[-1])
        or len(labels[-1]) < 2
        or len(local) + 1 + len(ascii_domain) > MAX_CONTACT_EMAIL
    ):
        raise RunContactError("email")
    return local + "@" + ascii_domain


def validate_contact_phone(value: object) -> str | None:
    """Trim an optional phone/extension; this does not verify dialability."""
    if value is None:
        return None
    if not isinstance(value, str) or (value and not _printable(value)):
        raise RunContactError("phone")
    normalized = value.strip()
    if not normalized:
        return None
    if (
        len(normalized) > MAX_CONTACT_PHONE
        or not any(character.isdecimal() for character in normalized)
        or any(
            not character.isdecimal() and character not in _PHONE_PUNCTUATION
            for character in normalized
        )
    ):
        raise RunContactError("phone")
    return normalized


@dataclass(frozen=True)
class RunContact:
    """User-supplied run contact; repr hides PII while explicit serialization works."""

    name: str = field(repr=False)
    email: str = field(repr=False)
    phone: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", validate_contact_name(self.name))
        object.__setattr__(self, "email", validate_contact_email(self.email))
        object.__setattr__(self, "phone", validate_contact_phone(self.phone))


def parse_run_contact(value: object) -> RunContact | None:
    """Read legacy-null, a typed contact, or known fields from a contact object.

    Unknown mapping fields are deliberately ignored rather than copied into the
    run contract. A partial/malformed known contact raises a static field error.
    """
    if value is None:
        return None
    if isinstance(value, RunContact):
        return value
    if not isinstance(value, Mapping):
        raise RunContactError("name")
    return RunContact(
        name=validate_contact_name(value.get("name")),
        email=validate_contact_email(value.get("email")),
        phone=validate_contact_phone(value.get("phone")),
    )


def run_contact_to_dict(value: RunContact | None) -> dict[str, str | None] | None:
    """Serialize only the three validated contact fields, without hidden inputs."""
    contact = parse_run_contact(value)
    return (
        None
        if contact is None
        else {
            "name": contact.name,
            "email": contact.email,
            "phone": contact.phone,
        }
    )


def mailto_href(email: object) -> str:
    """Produce a mailbox-only mailto link with no header/query injection."""
    return "mailto:" + quote(validate_contact_email(email), safe="@")
