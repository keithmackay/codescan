"""The local contact store never treats broken/private storage as absent."""

import json
import os
import stat
from pathlib import Path

import pytest

import codespyglass.contact_config as store
from codespyglass.run_contact import RunContact

NAME = "Sample Person Ω"
EMAIL = "person@example.com"


@pytest.fixture(autouse=True)
def isolated_configuration(tmp_path, monkeypatch):
    folder = tmp_path / "CodeSpyglass settings"
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(folder))
    return folder


@pytest.fixture
def contact():
    return RunContact(NAME, EMAIL, "+1 (555) 010-1234")


def _write(content):
    path = store.contact_config_path()
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    path.chmod(0o600)
    return path


def test_missing_contact_has_no_filesystem_side_effect(isolated_configuration):
    assert store.load_saved_contact() is None
    assert not isolated_configuration.exists()


def test_roundtrip_only_stores_validated_versioned_contact_outside_target(tmp_path, contact):
    target = tmp_path / "Source project"
    target.mkdir()
    store.save_saved_contact(contact, target=target)
    path = store.contact_config_path()
    assert path.parent.name == "contact" and path.name == "contact.json"
    assert store.load_saved_contact(target=target) == contact
    assert json.loads(path.read_text()) == {
        "schema_version": "1.0",
        "contact": {"name": NAME, "email": EMAIL, "phone": "+1 (555) 010-1234"},
    }
    assert not path.is_relative_to(target) and not list(target.iterdir())
    assert not list(path.parent.glob(".contact-*"))
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


def test_replacement_is_complete_and_does_not_retain_previous_details(contact):
    store.save_saved_contact(contact)
    replacement = RunContact("Replacement Person", "replacement@example.net")
    store.save_saved_contact(replacement)
    assert store.load_saved_contact() == replacement
    assert EMAIL not in store.contact_config_path().read_text()
    assert len(list(store.contact_config_path().parent.iterdir())) == 1


def test_injectable_path_works_without_touching_default(tmp_path, isolated_configuration, contact):
    path = tmp_path / "separate" / "custom.json"
    store.save_saved_contact(contact, path=path)
    assert store.load_saved_contact(path=path) == contact
    assert not isolated_configuration.exists()


@pytest.mark.parametrize("operation", ["path", "load", "save"])
def test_target_override_cannot_make_contact_config_a_target_write(
    tmp_path, monkeypatch, contact, operation
):
    target = tmp_path / "scanned"
    target.mkdir()
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(target / "config"))
    with pytest.raises(store.ContactConfigError) as error:
        if operation == "path":
            store.contact_config_path(target=target)
        elif operation == "load":
            store.load_saved_contact(target=target)
        else:
            store.save_saved_contact(contact, target=target)
    assert error.value.code == "unsafe_path" and not list(target.iterdir())


def test_relative_override_and_relative_injected_paths_are_rejected(monkeypatch, contact):
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", "relative")
    with pytest.raises(store.ContactConfigError, match="absolute"):
        store.load_saved_contact()
    with pytest.raises(store.ContactConfigError, match="absolute"):
        store.save_saved_contact(contact, path=Path("relative.json"))


@pytest.mark.parametrize(
    "content,code",
    [
        ("not json", "malformed"),
        (b"\xff", "malformed"),
        ("{" * 2000, "malformed"),
        ('{"schema_version":"1.0","schema_version":"1.0","contact":{}}', "malformed"),
        ("[]", "unsupported_format"),
        ('{"schema_version":"2.0","contact":{}}', "unsupported_format"),
        ('{"schema_version":"1.0","contact":null}', "unsupported_format"),
        ('{"schema_version":"1.0","contact":{"name":"Name"}}', "unsupported_format"),
        (
            '{"schema_version":"1.0","contact":{"name":"Name","email":"person@example.com","extra":"private"}}',
            "unsupported_format",
        ),
        (
            '{"schema_version":"1.0","contact":{"name":"Name","email":"invalid"}}',
            "invalid_contact",
        ),
        (" " * (store.MAX_CONTACT_CONFIG_BYTES + 1), "too_large"),
    ],
)
def test_malformed_storage_is_not_silently_treated_as_missing(content, code):
    _write(content)
    with pytest.raises(store.ContactConfigError) as error:
        store.load_saved_contact()
    assert error.value.code == code
    assert "private" not in str(error.value)


def test_optional_phone_may_be_omitted_in_version_one():
    _write('{"schema_version":"1.0","contact":{"name":"Name","email":"person@example.com"}}')
    assert store.load_saved_contact() == RunContact("Name", EMAIL)


@pytest.mark.parametrize("linked_parent", [False, True])
def test_linked_file_or_parent_is_never_read_or_overwritten(tmp_path, contact, linked_parent):
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    protected = outside / "contact.json"
    protected.write_text("protected")
    protected.chmod(0o600)
    path = store.contact_config_path()
    path.parent.parent.mkdir(parents=True, exist_ok=True)
    try:
        if linked_parent:
            path.parent.symlink_to(outside, target_is_directory=True)
        else:
            path.parent.mkdir(mode=0o700)
            path.symlink_to(protected)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links unavailable")
    for operation in (
        lambda: store.load_saved_contact(),
        lambda: store.save_saved_contact(contact),
    ):
        with pytest.raises(store.ContactConfigError):
            operation()
    assert protected.read_text() == "protected" and len(list(outside.iterdir())) == 1


def test_nonregular_contact_is_rejected_without_replacing_it(contact):
    path = store.contact_config_path()
    path.mkdir(parents=True, mode=0o700)
    for operation in (store.load_saved_contact, lambda: store.save_saved_contact(contact)):
        with pytest.raises(store.ContactConfigError):
            operation()
    assert path.is_dir()


@pytest.mark.skipif(os.name == "nt", reason="POSIX ownership and mode contract")
def test_existing_publicly_readable_contact_is_rejected(contact):
    store.save_saved_contact(contact)
    path = store.contact_config_path()
    path.chmod(0o644)
    with pytest.raises(store.ContactConfigError) as error:
        store.load_saved_contact()
    assert error.value.code == "unsafe_permissions"


@pytest.mark.skipif(os.name == "nt", reason="POSIX ownership and mode contract")
def test_existing_open_parent_is_rejected_without_changing_directory_permissions(contact):
    store.save_saved_contact(contact)
    path = store.contact_config_path()
    path.parent.chmod(0o755)
    with pytest.raises(store.ContactConfigError) as error:
        store.load_saved_contact()
    assert error.value.code == "unsafe_permissions"
    with pytest.raises(store.ContactConfigError) as error:
        store.save_saved_contact(contact)
    assert error.value.code == "unsafe_permissions"
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o755


@pytest.mark.skipif(os.name == "nt", reason="POSIX hard-link behavior")
def test_hardlinked_contact_is_rejected(tmp_path, contact):
    store.save_saved_contact(contact)
    path = store.contact_config_path()
    os.link(path, tmp_path / "copy")
    with pytest.raises(store.ContactConfigError) as error:
        store.load_saved_contact()
    assert error.value.code == "unsafe_path"


def test_atomic_write_failure_preserves_existing_contact_and_cleans_temporary(monkeypatch, contact):
    store.save_saved_contact(contact)
    original = store.contact_config_path().read_bytes()

    def fail(*args, **kwargs):
        raise OSError(NAME + EMAIL)

    monkeypatch.setattr(store.os, "replace", fail)
    with pytest.raises(store.ContactConfigError) as error:
        store.save_saved_contact(RunContact("New person", "new@example.net"))
    assert error.value.code == "save_failed"
    assert NAME not in str(error.value) and EMAIL not in str(error.value)
    assert store.contact_config_path().read_bytes() == original
    assert len(list(store.contact_config_path().parent.iterdir())) == 1


def test_unreadable_storage_reports_static_error_without_path_or_contact(monkeypatch, contact):
    store.save_saved_contact(contact)

    def fail(*args, **kwargs):
        raise PermissionError(NAME + EMAIL)

    # Windows reads through a verified handle, not os.open.
    if os.name == "nt":
        monkeypatch.setattr(store, "read_windows_regular_file", fail)
    else:
        monkeypatch.setattr(store.os, "open", fail)
    with pytest.raises(store.ContactConfigError) as error:
        store.load_saved_contact()
    assert error.value.code == "unreadable"
    assert NAME not in str(error.value) and EMAIL not in str(error.value)


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory-relative replacement")
def test_directory_swap_does_not_redirect_contact_output(tmp_path, monkeypatch, contact):
    store.save_saved_contact(contact)
    path = store.contact_config_path()
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    original_parent = path.parent.with_name("original-contact")
    replace = store.os.replace

    def swap_then_replace(*args, **kwargs):
        path.parent.rename(original_parent)
        path.parent.symlink_to(outside, target_is_directory=True)
        return replace(*args, **kwargs)

    monkeypatch.setattr(store.os, "replace", swap_then_replace)
    store.save_saved_contact(RunContact("Replacement", "replacement@example.net"))
    assert not list(outside.iterdir())
    assert store.load_saved_contact(path=original_parent / path.name) == RunContact(
        "Replacement", "replacement@example.net"
    )


@pytest.mark.skipif(os.name != "nt", reason="Windows no-delete-sharing directory handles")
def test_windows_write_holds_parent_against_rename(tmp_path, monkeypatch, contact):
    store.save_saved_contact(contact)
    path = store.contact_config_path()
    replace = store.os.replace
    attempted = []

    def cannot_swap_then_replace(*args, **kwargs):
        with pytest.raises(OSError):
            path.parent.rename(tmp_path / "moved-contact")
        attempted.append(True)
        return replace(*args, **kwargs)

    monkeypatch.setattr(store.os, "replace", cannot_swap_then_replace)
    store.save_saved_contact(RunContact("Replacement", "replacement@example.net"))
    assert attempted == [True]
    assert store.load_saved_contact() == RunContact("Replacement", "replacement@example.net")
