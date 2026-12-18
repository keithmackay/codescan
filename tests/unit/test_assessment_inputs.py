"""Repository input snapshots are deterministic, bounded and path-private."""

import json
import os
from types import SimpleNamespace

import pytest

from codespyglass import assessment_inputs as inputs
from codespyglass.discovery import DiscoveredFile


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "Private Project"
    root.mkdir()
    (root / "main.py").write_bytes(b"print('alpha')\n")
    (root / "notes.txt").write_bytes(b"private notes\n")
    hidden = root / ".hidden"
    hidden.mkdir()
    (hidden / "config.py").write_bytes(b"secret = True\n")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "ignored.js").write_bytes(b"generated\n")
    return root


def test_snapshot_is_deterministic_and_serializes_no_paths_or_source(source):
    first = inputs.create_input_snapshot(source)
    second = inputs.create_input_snapshot(source)
    assert first == second
    assert first.file_count == 2  # node_modules is always excluded; hidden is opt-in
    encoded = json.dumps(first.to_dict())
    assert str(source) not in encoded
    assert "main.py" not in encoded and "alpha" not in encoded
    assert set(first.to_dict()) == {"schema_version", "file_count", "total_bytes", "sha256"}


def test_content_path_and_permission_changes_change_identity(source):
    initial = inputs.create_input_snapshot(source)
    (source / "main.py").write_bytes(b"print('beta')\n")
    changed = inputs.create_input_snapshot(source)
    assert initial.sha256 != changed.sha256
    (source / "main.py").write_bytes(b"print('alpha')\n")
    (source / "main.py").rename(source / "renamed.py")
    renamed = inputs.create_input_snapshot(source)
    assert initial.sha256 != renamed.sha256
    if os.name != "nt":
        path = source / "renamed.py"
        path.chmod(0o755)
        mode_changed = inputs.create_input_snapshot(source)
        assert renamed.sha256 != mode_changed.sha256


def test_metadata_only_touch_changes_identity_without_changing_content(source):
    path = source / "main.py"
    before = path.stat()
    content = path.read_bytes()
    initial = inputs.create_input_snapshot(source)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))
    touched = inputs.create_input_snapshot(source)
    assert path.read_bytes() == content
    assert initial.sha256 != touched.sha256


def test_same_byte_replacement_with_restored_mode_and_mtime_changes_identity(source):
    path = source / "main.py"
    before = path.stat()
    content = path.read_bytes()
    initial = inputs.create_input_snapshot(source)
    replacement = source / "replacement.tmp"
    replacement.write_bytes(content)
    replacement.chmod(before.st_mode)
    os.utime(replacement, ns=(before.st_atime_ns, before.st_mtime_ns))
    replacement.replace(path)
    after = path.stat()
    assert (after.st_dev, after.st_ino) != (before.st_dev, before.st_ino)
    assert after.st_mtime_ns == before.st_mtime_ns
    assert path.read_bytes() == content
    assert inputs.create_input_snapshot(source).sha256 != initial.sha256


def test_edit_restore_with_original_mtime_retains_change_time_detection(source):
    path = source / "main.py"
    before = path.stat()
    content = path.read_bytes()
    initial = inputs.create_input_snapshot(source)
    path.write_bytes(b"a different temporary value\n")
    path.write_bytes(content)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = path.stat()
    assert (after.st_dev, after.st_ino) == (before.st_dev, before.st_ino)
    assert after.st_mtime_ns == before.st_mtime_ns
    assert path.read_bytes() == content
    if after.st_ctime_ns == before.st_ctime_ns:
        pytest.skip("Filesystem does not expose a changed timestamp for restored edits")
    assert inputs.create_input_snapshot(source).sha256 != initial.sha256


def test_excluded_additions_do_not_change_selected_file_identity(source):
    initial = inputs.create_input_snapshot(source, excludes=("ignored-*",))
    (source / "ignored-new.py").write_text("not selected\n")
    (source / "node_modules" / "another.js").write_text("also not selected\n")
    (source / ".hidden" / "another.py").write_text("hidden not selected\n")
    assert inputs.create_input_snapshot(source, excludes=("ignored-*",)) == initial


def test_file_identity_encoding_supports_wide_ids_and_negative_timestamps():
    # Windows filesystem IDs need not fit an unsigned 64-bit fixed-width field;
    # dates before 1970 can also have negative native nanosecond timestamps.
    metadata = SimpleNamespace(
        st_dev=2**96,
        st_ino=2**128 - 1,
        st_mode=0o100600,
        st_nlink=1,
        st_size=17,
        st_mtime_ns=-1,
        st_ctime_ns=2**100,
    )
    encoded = inputs._encoded_identity(metadata)
    assert encoded == inputs._encoded_identity(metadata)
    assert len(encoded) <= inputs._MAX_IDENTITY_BYTES
    assert json.loads(encoded) == list(inputs._identity(metadata))


@pytest.mark.parametrize("value", [2**257, True, "not an identity"])
def test_file_identity_encoding_rejects_invalid_or_unbounded_fields(value):
    metadata = SimpleNamespace(
        st_dev=1,
        st_ino=value,
        st_mode=0o100600,
        st_nlink=1,
        st_size=17,
        st_mtime_ns=1,
        st_ctime_ns=2,
    )
    with pytest.raises(inputs.AssessmentInputError) as caught:
        inputs._encoded_identity(metadata)
    assert caught.value.code == "unsafe_file"


def test_excludes_and_hidden_setting_are_part_of_the_input_selection(source):
    default = inputs.create_input_snapshot(source)
    hidden = inputs.create_input_snapshot(source, include_hidden=True)
    excluded = inputs.create_input_snapshot(source, excludes=("notes.txt",))
    assert default.file_count == 2
    assert hidden.file_count == 3
    assert excluded.file_count == 1
    assert len({default.sha256, hidden.sha256, excluded.sha256}) == 3


@pytest.mark.parametrize(
    "file_count,total_bytes,code",
    [(1, inputs.MAX_INPUT_BYTES, "file_limit"), (inputs.MAX_INPUT_FILES, 4, "byte_limit")],
)
def test_file_and_byte_caps_fail_with_sanitized_codes(source, file_count, total_bytes, code):
    with pytest.raises(inputs.AssessmentInputError) as error:
        inputs.create_input_snapshot(source, max_files=file_count, max_total_bytes=total_bytes)
    assert error.value.code == code
    assert str(source) not in str(error.value)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_files": 0},
        {"max_files": inputs.MAX_INPUT_FILES + 1},
        {"max_total_bytes": 0},
        {"include_hidden": 1},
        {"excludes": ("../secret",)},
    ],
)
def test_invalid_options_reject_before_discovery(source, monkeypatch, kwargs):
    monkeypatch.setattr(inputs, "discover_files", lambda *args: pytest.fail("discovery ran"))
    with pytest.raises(inputs.AssessmentInputError) as error:
        inputs.create_input_snapshot(source, **kwargs)
    assert error.value.code == "invalid_options"


def test_addition_during_capture_is_detected(source, monkeypatch):
    discover = inputs.discover_files
    calls = 0

    def add_before_verification(root, excludes=(), include_hidden=False, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            (source / "new.py").write_text("new")
        return discover(root, excludes, include_hidden, **kwargs)

    monkeypatch.setattr(inputs, "discover_files", add_before_verification)
    with pytest.raises(inputs.AssessmentInputError) as error:
        inputs.create_input_snapshot(source)
    assert error.value.code == "input_changed"


def test_deletion_during_capture_is_detected(source, monkeypatch):
    discover = inputs.discover_files
    calls = 0

    def delete_before_verification(root, excludes=(), include_hidden=False, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            (source / "notes.txt").unlink()
        return discover(root, excludes, include_hidden, **kwargs)

    monkeypatch.setattr(inputs, "discover_files", delete_before_verification)
    with pytest.raises(inputs.AssessmentInputError) as error:
        inputs.create_input_snapshot(source)
    assert error.value.code == "input_changed"


def test_replacement_while_hashing_is_detected(source, monkeypatch):
    stream_digest = inputs._stream_digest

    def replace_after_hash(stream, remaining):
        result = stream_digest(stream, remaining)
        replacement = source / "replacement.py"
        replacement.write_bytes(b"replacement")
        replacement.replace(source / "main.py")
        return result

    monkeypatch.setattr(inputs, "_stream_digest", replace_after_hash)
    with pytest.raises(inputs.AssessmentInputError) as error:
        inputs.create_input_snapshot(source)
    assert error.value.code == "input_changed"


@pytest.mark.skipif(os.name == "nt", reason="POSIX no-follow leaf open")
def test_symlink_replaced_into_discovery_is_never_followed(source, monkeypatch, tmp_path):
    outside = tmp_path / "outside.py"
    outside.write_text("do not read")
    link = source / "link.py"
    link.symlink_to(outside)
    original_discover = inputs.discover_files

    def include_symlink(root, excludes=(), include_hidden=False, **kwargs):
        return original_discover(root, excludes, include_hidden, **kwargs) + [
            DiscoveredFile(link, "link.py")
        ]

    monkeypatch.setattr(inputs, "discover_files", include_symlink)
    with pytest.raises(inputs.AssessmentInputError) as error:
        inputs.create_input_snapshot(source)
    assert error.value.code == "unsafe_file"
    assert outside.read_text() == "do not read"


def test_root_must_exist_and_be_absolute(source):
    with pytest.raises(inputs.AssessmentInputError) as error:
        inputs.create_input_snapshot(source.relative_to(source.parent))
    assert error.value.code == "invalid_root"
