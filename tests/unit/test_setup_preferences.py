import json
import os
import stat

import pytest

from codespyglass.setup_preferences import (
    SetupPreferences,
    SetupPreferencesError,
    create_report_directory,
    create_standalone_report_directory,
    load_setup_preferences,
    save_setup_preferences,
    setup_preferences_path,
)


@pytest.fixture(autouse=True)
def config_home(tmp_path, monkeypatch):
    directory = tmp_path / "CodeSpyglass settings"
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(directory))
    monkeypatch.delenv("CODESPYGLASS_REPORTS_DIR", raising=False)
    return directory


def test_missing_setup_preferences_do_not_create_any_files(config_home):
    assert load_setup_preferences() == SetupPreferences()
    assert not config_home.exists()


def test_choices_roundtrip_privately_outside_unicode_target(tmp_path):
    root = tmp_path / "客户 project"
    root.mkdir()
    choices = SetupPreferences(str(root), ("gitleaks", "ruff"), False)

    path = save_setup_preferences(root, choices)

    assert load_setup_preferences() == choices
    assert not path.is_relative_to(root)
    assert list(root.iterdir()) == []
    value = json.loads(path.read_text())
    assert set(value) == {"schema_version", "last_folder", "selected_tools", "online_metadata"}
    assert value["schema_version"] == "1.0"
    assert value["selected_tools"] == ["gitleaks", "ruff"]
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("tools", [None, ()])
def test_unconfigured_and_explicit_skip_are_different_saved_choices(tmp_path, tools):
    root = tmp_path / "project"
    root.mkdir()
    choices = SetupPreferences(str(root), tools)
    save_setup_preferences(root, choices)
    assert load_setup_preferences().selected_tools == tools


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "[]",
        "{" * 2000,
        " " * 16385,
        json.dumps({"schema_version": "2.0"}),
        json.dumps(
            {
                "schema_version": "1.0",
                "last_folder": "relative",
                "selected_tools": [],
                "online_metadata": True,
            }
        ),
        json.dumps(
            {
                "schema_version": "1.0",
                "last_folder": None,
                "selected_tools": [";run"],
                "online_metadata": True,
            }
        ),
        json.dumps(
            {
                "schema_version": "1.0",
                "last_folder": None,
                "selected_tools": ["ruff", "ruff"],
                "online_metadata": True,
            }
        ),
        json.dumps(
            {
                "schema_version": "1.0",
                "last_folder": None,
                "selected_tools": {},
                "online_metadata": True,
            }
        ),
        json.dumps(
            {
                "schema_version": "1.0",
                "last_folder": None,
                "selected_tools": [],
                "online_metadata": 1,
            }
        ),
        json.dumps(
            {
                "schema_version": "1.0",
                "last_folder": None,
                "selected_tools": [],
                "online_metadata": True,
                "seed": "not allowed",
            }
        ),
    ],
)
def test_malformed_setup_choices_are_rejected(config_home, content):
    config_home.mkdir()
    setup_preferences_path().write_text(content)
    with pytest.raises(SetupPreferencesError):
        load_setup_preferences()


def test_preferences_and_reports_inside_target_are_rejected_without_writes(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(root / "settings"))
    with pytest.raises(SetupPreferencesError, match="outside"):
        save_setup_preferences(root, SetupPreferences(str(root)))
    with pytest.raises(SetupPreferencesError, match="outside"):
        create_report_directory(root)
    assert list(root.iterdir()) == []


def test_report_override_cannot_write_into_target(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setenv("CODESPYGLASS_REPORTS_DIR", str(root / "reports"))
    with pytest.raises(SetupPreferencesError, match="outside"):
        create_report_directory(root)
    assert list(root.iterdir()) == []


def test_report_folders_are_unique_timestamped_and_outside_target(tmp_path):
    root = tmp_path / "project with spaces"
    root.mkdir()
    first = create_report_directory(root)
    second = create_report_directory(root)
    assert first != second
    assert first.is_dir() and second.is_dir()
    assert first.name.startswith("project-with-spaces-")
    assert first.parent == setup_preferences_path().parent / "reports"
    assert not first.is_relative_to(root)
    assert list(root.iterdir()) == []


def test_linked_settings_cannot_be_read_or_overwritten(tmp_path, config_home):
    config_home.mkdir()
    protected = tmp_path / "protected.json"
    protected.write_text("private")
    try:
        setup_preferences_path().symlink_to(protected)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    with pytest.raises(SetupPreferencesError, match="symbolic"):
        load_setup_preferences()
    with pytest.raises(SetupPreferencesError, match="symbolic"):
        save_setup_preferences(tmp_path / "project", SetupPreferences())
    assert protected.read_text() == "private"


def test_relative_storage_override_is_rejected(monkeypatch):
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", "relative")
    with pytest.raises(SetupPreferencesError, match="absolute"):
        load_setup_preferences()


def test_standalone_assessment_reports_are_private_and_under_user_reports(config_home):
    first = create_standalone_report_directory()
    second = create_standalone_report_directory()
    assert first != second and first.is_dir() and second.is_dir()
    assert first.name.startswith("website-assessment-")
    assert first.parent == config_home / "reports"
    if os.name != "nt":
        assert stat.S_IMODE(first.stat().st_mode) == 0o700
