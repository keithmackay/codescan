"""Run contact validation never echoes PII or performs external verification."""

from dataclasses import FrozenInstanceError, asdict
from types import MappingProxyType
from urllib.parse import unquote

import pytest

from codespyglass.run_contact import (
    RunContact,
    RunContactError,
    mailto_href,
    parse_run_contact,
    run_contact_to_dict,
    validate_contact_email,
    validate_contact_name,
    validate_contact_phone,
)


def test_contact_normalizes_trim_preserves_name_spacing_and_is_frozen():
    contact = RunContact(
        "  María  O’Neill  ", "  Person+scan@EXAMPLE.COM  ", " +1 (212) 555-0123 ext. 4 "
    )
    assert asdict(contact) == {
        "name": "María  O’Neill",
        "email": "Person+scan@example.com",
        "phone": "+1 (212) 555-0123 ext. 4",
    }
    assert run_contact_to_dict(contact) == asdict(contact)
    assert repr(contact) == "RunContact()"
    assert "Person+scan" not in repr(contact)
    with pytest.raises(FrozenInstanceError):
        contact.name = "Other"


@pytest.mark.parametrize(
    "name",
    [
        "Alice Example",
        "李 小明",
        "أحمد علي",
        "José",
        "Zoë 👩",
        "A" * 120,
        "A <b>printable</b> name",
    ],
)
def test_names_allow_printable_unicode_without_guessing_personhood(name):
    assert validate_contact_name(name) == name


@pytest.mark.parametrize(
    "value",
    [
        None,
        False,
        1,
        [],
        {},
        "",
        "   ",
        "A" * 121,
        "PRIVATE_NAME\r",
        "\nPRIVATE_NAME",
        "PRIVATE\tNAME",
        "PRIVATE\x00NAME",
        "PRIVATE\x7fNAME",
        "PRIVATE\u202eNAME",
        "PRIVATE\u2066NAME",
        "PRIVATE\u200bNAME",
        "PRIVATE\ud800NAME",
        "PRIVATE\u2028NAME",
    ],
)
def test_invalid_names_have_static_field_errors_without_echo(value):
    with pytest.raises(RunContactError) as caught:
        validate_contact_name(value)
    assert caught.value.field == "name"
    assert "PRIVATE" not in str(caught.value) and "PRIVATE" not in repr(caught.value)
    assert value not in caught.value.args if isinstance(value, str) and value else True


@pytest.mark.parametrize(
    "email,expected",
    [
        ("alice@example.com", "alice@example.com"),
        ("  First.Last+review@Sub.Example.COM  ", "First.Last+review@sub.example.com"),
        ("o'connor@example.co.uk", "o'connor@example.co.uk"),
        ("team&reports@example.com", "team&reports@example.com"),
        ("audit#tag@example.com", "audit#tag@example.com"),
        ("contact@bücher.example", "contact@xn--bcher-kva.example"),
        ("contact@bu\u0308cher.example", "contact@xn--bcher-kva.example"),
        ("person@例え.テスト", "person@xn--r8jz45g.xn--zckzah"),
    ],
)
def test_common_mailboxes_and_idna_domains_normalize_safely(email, expected):
    assert validate_contact_email(email) == expected


@pytest.mark.parametrize(
    "email",
    [
        None,
        True,
        123,
        [],
        {},
        "",
        " ",
        "PRIVATE_EMAIL",
        "private@@example.com",
        "@example.com",
        "private@",
        "private@example",
        "private@localhost",
        ".private@example.com",
        "private.@example.com",
        "pri..vate@example.com",
        "private user@example.com",
        '"private user"@example.com',
        "Private User <private@example.com>",
        "mailto:private@example.com",
        "https://private@example.com",
        "private@example.com?subject=PRIVATE",
        "private?subject=PRIVATE@example.com",
        "private@example.com#PRIVATE",
        "private@example.com\r\nBcc:private@elsewhere.example",
        "\nprivate@example.com",
        "private@example.com\r",
        "private\x00@example.com",
        "private\u202e@example.com",
        "private@bad_domain.example",
        "private@-bad.example",
        "private@bad-.example",
        "private@example..com",
        "private@example.com.",
        "private@[127.0.0.1]",
        "private@127.0.0.1",
        "private@" + "a" * 64 + ".example",
        "a" * 65 + "@example.com",
        "private@" + "é" * 64 + ".example",
        "private@\ud800.example",
        "private@faß.example",
        "private@ｅxample.com",
    ],
)
def test_invalid_mailboxes_and_header_injection_raise_safe_email_error(email):
    with pytest.raises(RunContactError) as caught:
        validate_contact_email(email)
    assert caught.value.field == "email"
    assert "PRIVATE" not in str(caught.value) and "private" not in str(caught.value)
    assert "@elsewhere.example" not in repr(caught.value)
    assert caught.value.__suppress_context__ or caught.value.__context__ is None


@pytest.mark.parametrize(
    "phone,expected",
    [
        (None, None),
        ("", None),
        ("  ", None),
        (" +44 (0)20 1234 5678 ", "+44 (0)20 1234 5678"),
        ("212.555.0123 x44", "212.555.0123 x44"),
        ("212-555-0123 ext. #44", "212-555-0123 ext. #44"),
        ("١٢٣٤٥٦٧", "١٢٣٤٥٦٧"),
        ("1" * 64, "1" * 64),
    ],
)
def test_optional_phone_accepts_common_printable_formats_without_verification(phone, expected):
    assert validate_contact_phone(phone) == expected


@pytest.mark.parametrize(
    "phone",
    [
        False,
        123,
        [],
        {},
        "ext.",
        "+() .#",
        "PRIVATE 123",
        "1" * 65,
        "123\r",
        "\n123",
        "123\t456",
        "123\u202e456",
        "123\ud800456",
        "tel:+123",
        "<script>123</script>",
        "123?subject=PRIVATE",
    ],
)
def test_invalid_phone_fields_are_rejected_without_echo(phone):
    with pytest.raises(RunContactError) as caught:
        validate_contact_phone(phone)
    assert caught.value.field == "phone"
    assert "PRIVATE" not in str(caught.value) and "123" not in str(caught.value)


def test_legacy_null_and_known_mapping_fields_round_trip_without_unknown_pii():
    assert parse_run_contact(None) is None
    assert run_contact_to_dict(None) is None
    contact = parse_run_contact(
        MappingProxyType(
            {
                "name": "  Example Person ",
                "email": "person@example.com",
                "phone": "",
                "private_token": "PRIVATE_NOT_RETAINED",
                "github_handle": "PRIVATE_HANDLE",
            }
        )
    )
    assert contact == RunContact("Example Person", "person@example.com")
    assert parse_run_contact(contact) is contact
    assert run_contact_to_dict(contact) == {
        "name": "Example Person",
        "email": "person@example.com",
        "phone": None,
    }
    assert "PRIVATE" not in repr(contact)


@pytest.mark.parametrize(
    "payload,field",
    [
        ({}, "name"),
        ({"email": "person@example.com"}, "name"),
        ({"name": "Person"}, "email"),
        ({"name": "Person", "email": None}, "email"),
        ({"name": "Person", "email": "person@example.com", "phone": True}, "phone"),
        ("PRIVATE_TEXT", "name"),
        ([], "name"),
        (False, "name"),
    ],
)
def test_partial_or_malformed_known_contact_is_not_silently_invented(payload, field):
    with pytest.raises(RunContactError) as caught:
        parse_run_contact(payload)
    assert caught.value.field == field
    assert "PRIVATE" not in str(caught.value)


def test_mailto_only_encodes_valid_mailbox_without_header_or_fragment_interpretation():
    email = "team+review&archive#tag@example.com"
    href = mailto_href(email)
    assert href == "mailto:team%2Breview%26archive%23tag@example.com"
    assert unquote(href.removeprefix("mailto:")) == email
    assert "?" not in href and "#" not in href and "&" not in href
    with pytest.raises(RunContactError):
        mailto_href("person@example.com?body=PRIVATE")


def test_contact_constructor_and_serializer_require_no_network_or_filesystem(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("no external contact lookup permitted")

    monkeypatch.setattr("urllib.request.urlopen", denied)
    monkeypatch.setattr("socket.create_connection", denied)
    monkeypatch.setattr("pathlib.Path.read_text", denied)
    monkeypatch.setattr("pathlib.Path.write_text", denied)
    contact = RunContact("Example", "person@example.com", "123 ext 4")
    assert run_contact_to_dict(contact)["phone"] == "123 ext 4"


def test_invalid_error_field_itself_cannot_echo_pii():
    error = RunContactError("PRIVATE_UNKNOWN_FIELD")
    assert error.field == "name" and "PRIVATE" not in str(error) and "PRIVATE" not in repr(error)
