"""Assessment profiles remain private user configuration, never target files."""

import json
import os
import stat

import pytest

from codespyglass.assessment_models import ProjectAssessmentProfile, WebsiteTarget
from codespyglass.assessment_store import (
    AssessmentStoreError,
    assessment_profile_path,
    load_assessment_profile,
    save_assessment_profile,
)


@pytest.fixture
def project_pair(tmp_path):
    first = tmp_path / "Project One"
    second = tmp_path / "Project Two"
    first.mkdir()
    second.mkdir()
    (first / "source.py").write_text("print('one')\n")
    (second / "source.py").write_text("print('two')\n")
    return first, second


@pytest.fixture
def profile():
    return ProjectAssessmentProfile(
        sections=("composition", "website", "extras"),
        selected_tools=("ruff",),
        declined_tools=("bandit",),
        websites=(
            WebsiteTarget("public", "https://example.com/", ("mobile",), ("lighthouse",), ("app",)),
        ),
        online_metadata=True,
        report_layout="both",
        activity_view="separate",
    )


def test_profile_roundtrip_keeps_choices_and_is_stored_outside_project(project_pair, profile):
    root, _ = project_pair
    before = sorted(
        (path.relative_to(root).as_posix(), path.read_bytes()) for path in root.rglob("*")
    )
    path = save_assessment_profile(root, profile)
    assert load_assessment_profile(root) == profile
    assert path == assessment_profile_path(root)
    assert not path.is_relative_to(root)
    payload = json.loads(path.read_text())
    assert set(payload) == {"schema_version", "profile"}
    assert str(root) not in path.read_text()
    assert (
        sorted((item.relative_to(root).as_posix(), item.read_bytes()) for item in root.rglob("*"))
        == before
    )
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


def test_each_canonical_project_has_an_independent_profile(project_pair, profile):
    first, second = project_pair
    save_assessment_profile(first, profile)
    assert load_assessment_profile(second) is None
    assert assessment_profile_path(first) != assessment_profile_path(second)


def test_missing_profile_has_no_creation_side_effect(project_pair, tmp_path):
    assert load_assessment_profile(project_pair[0]) is None
    assert not (tmp_path / "isolated-codespyglass-config").exists()


def test_bad_root_and_config_inside_project_are_rejected(project_pair, monkeypatch):
    root, _ = project_pair
    with pytest.raises(AssessmentStoreError, match="absolute"):
        assessment_profile_path(root.relative_to(root.parent))
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(root / "settings"))
    with pytest.raises(AssessmentStoreError, match="outside"):
        save_assessment_profile(root, ProjectAssessmentProfile(("composition",)))
    assert sorted(path.name for path in root.iterdir()) == ["source.py"]


@pytest.mark.parametrize(
    "mutate,code",
    [
        (lambda payload: payload.update(unexpected="secret"), "unsupported_format"),
        (lambda payload: payload["profile"].update(api_token="secret"), "invalid_profile"),
    ],
)
def test_unknown_fields_are_not_accepted(project_pair, profile, mutate, code):
    root, _ = project_pair
    path = save_assessment_profile(root, profile)
    payload = json.loads(path.read_text())
    mutate(payload)
    path.write_text(json.dumps(payload))
    if os.name != "nt":
        path.chmod(0o600)
    with pytest.raises(AssessmentStoreError) as error:
        load_assessment_profile(root)
    assert error.value.code == code and "secret" not in str(error.value)


@pytest.mark.parametrize(
    "content,code",
    [
        (b"not json", "malformed"),
        (b'{"schema_version":"1.0","schema_version":"1.0","profile":{}}', "malformed"),
        (b'{"schema_version":"2.0","profile":{}}', "unsupported_format"),
    ],
)
def test_malformed_profiles_fail_closed(project_pair, profile, content, code):
    root, _ = project_pair
    path = save_assessment_profile(root, profile)
    path.write_bytes(content)
    if os.name != "nt":
        path.chmod(0o600)
    with pytest.raises(AssessmentStoreError) as error:
        load_assessment_profile(root)
    assert error.value.code == code


def test_unsafe_file_permissions_are_rejected(project_pair, profile):
    root, _ = project_pair
    path = save_assessment_profile(root, profile)
    if os.name != "nt":
        path.chmod(0o644)
        with pytest.raises(AssessmentStoreError) as error:
            load_assessment_profile(root)
        assert error.value.code == "unsafe_permissions"


@pytest.mark.skipif(os.name == "nt", reason="POSIX no-follow storage contract")
def test_profile_symlink_is_rejected_without_reading_target(project_pair, profile, tmp_path):
    root, _ = project_pair
    path = assessment_profile_path(root)
    path.parent.mkdir(parents=True, mode=0o700)
    outside = tmp_path / "outside.json"
    outside.write_text("protected")
    outside.chmod(0o600)
    path.symlink_to(outside)
    with pytest.raises(AssessmentStoreError):
        load_assessment_profile(root)
    assert outside.read_text() == "protected"


def test_oversized_profile_is_rejected(project_pair, profile):
    root, _ = project_pair
    path = save_assessment_profile(root, profile)
    path.write_bytes(b" " * (64 * 1024 + 1))
    if os.name != "nt":
        path.chmod(0o600)
    with pytest.raises(AssessmentStoreError) as error:
        load_assessment_profile(root)
    assert error.value.code == "too_large"
