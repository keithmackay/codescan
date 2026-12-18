"""Windows path/handle checks remain testable on every CI host."""

import os
import stat
import sys
from types import SimpleNamespace

import pytest

from codespyglass import composition_graph, optional_tools, windows_files


@pytest.mark.parametrize(
    "actual,expected",
    [
        (r"\\?\C:\Source\模块\main.py", r"c:\Source\模块\main.py"),
        (r"\\?\UNC\server\Share\main.py", r"\\server\Share\main.py"),
        (r"\\?\unc\server\Share\main.py", "//server/Share/main.py"),
    ],
)
def test_extended_dos_and_unc_handle_paths_normalize_consistently(actual, expected):
    assert windows_files._normalize_windows_path(actual) == windows_files._normalize_windows_path(
        expected
    )


def test_extended_open_paths_preserve_unc_servers_and_do_not_double_prefix():
    assert windows_files._extended_path(r"C:\source\file.py") == r"\\?\C:\source\file.py"
    assert (
        windows_files._extended_path(r"\\server\share\file.py") == r"\\?\UNC\server\share\file.py"
    )
    assert windows_files._extended_path(r"\\?\C:\source\file.py") == r"\\?\C:\source\file.py"


def test_case_sensitive_directory_and_file_components_are_not_equated():
    normalize = windows_files._normalize_windows_path
    assert normalize(r"C:\scan\main.py") != normalize(r"C:\Scan\main.py")
    assert normalize(r"C:\scan\main.py") != normalize(r"C:\scan\Main.py")


def _source(monkeypatch, tmp_path):
    path = tmp_path / "模块.py"
    path.write_bytes(b"0123456789")
    opened = []

    def open_file(requested):
        assert requested == path.resolve()
        descriptor = os.open(path, os.O_RDONLY)
        opened.append(descriptor)
        return descriptor

    monkeypatch.setattr(windows_files, "_open_windows_file", open_file)
    return path, opened


def test_reader_verifies_handle_before_bytes_and_keeps_exact_max_plus_one_bound(
    monkeypatch, tmp_path
):
    path, opened = _source(monkeypatch, tmp_path)

    def final_path(descriptor):
        assert os.lseek(descriptor, 0, os.SEEK_CUR) == 0
        return str(path.resolve())

    monkeypatch.setattr(windows_files, "_final_windows_path", final_path)
    assert windows_files.read_windows_regular_file(tmp_path, path.name, 4) == b"01234"
    with pytest.raises(OSError):
        os.fstat(opened[0])


def test_changed_or_linked_handle_path_is_rejected_without_reading(monkeypatch, tmp_path):
    path, opened = _source(monkeypatch, tmp_path)

    def redirected(descriptor):
        assert os.lseek(descriptor, 0, os.SEEK_CUR) == 0
        return str(tmp_path.parent / "outside.py")

    monkeypatch.setattr(windows_files, "_final_windows_path", redirected)
    with pytest.raises(OSError, match="traverses a link"):
        windows_files.read_windows_regular_file(tmp_path, path.name, 10)
    with pytest.raises(OSError):
        os.fstat(opened[0])


def test_replaced_root_is_never_resolved_into_an_outside_directory(monkeypatch, tmp_path):
    root, outside = tmp_path / "scan", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "main.py").write_bytes(b"original")
    (outside / "main.py").write_bytes(b"EXTERNAL SOURCE")
    canonical_root = root.resolve()
    root.rename(tmp_path / "old-scan")
    try:
        root.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("This account cannot create directory symlinks")
    descriptors = []

    def redirected_open(requested):
        # A race can redirect the OS open, but must not redefine the expected root.
        assert requested == canonical_root / "main.py"
        descriptor = os.open(requested, os.O_RDONLY)
        descriptors.append(descriptor)
        return descriptor

    monkeypatch.setattr(windows_files, "_open_windows_file", redirected_open)
    monkeypatch.setattr(windows_files, "_final_windows_path", lambda _: str(outside / "main.py"))
    with pytest.raises(OSError, match="traverses a link"):
        windows_files.read_windows_regular_file(canonical_root, "main.py", 100)
    with pytest.raises(OSError):
        os.fstat(descriptors[0])


@pytest.mark.parametrize("mode,attributes", [(stat.S_IFDIR, 0), (stat.S_IFREG, 0x400)])
def test_nonregular_or_reparse_file_is_rejected_before_path_or_content_reads(
    monkeypatch, tmp_path, mode, attributes
):
    path, _ = _source(monkeypatch, tmp_path)
    monkeypatch.setattr(
        windows_files,
        "os",
        SimpleNamespace(
            fdopen=os.fdopen,
            fstat=lambda _: SimpleNamespace(st_mode=mode, st_file_attributes=attributes),
        ),
    )
    monkeypatch.setattr(
        windows_files,
        "_final_windows_path",
        lambda _: pytest.fail("unsafe handle reached path/read stage"),
    )
    with pytest.raises(OSError, match="non-reparse"):
        windows_files.read_windows_regular_file(tmp_path, path.name, 10)


@pytest.mark.parametrize(
    "relative",
    ["../outside.py", "/outside.py", r"child\file.py", "file.py:stream", "bad\n.py", "", "."],
)
def test_unsafe_relative_paths_never_open_a_handle(monkeypatch, tmp_path, relative):
    monkeypatch.setattr(
        windows_files, "_open_windows_file", lambda _: pytest.fail("unsafe path opened")
    )
    with pytest.raises(OSError):
        windows_files.read_windows_regular_file(tmp_path, relative, 10)


@pytest.mark.parametrize(
    "module,reader,limit_name",
    [
        (composition_graph, "_read_source", "MAX_SOURCE_BYTES"),
        (optional_tools, "_read_file", "MAX_FILE_BYTES"),
    ],
)
def test_graph_and_optional_snapshots_share_the_same_windows_boundary(
    monkeypatch, tmp_path, module, reader, limit_name
):
    monkeypatch.setattr(
        module,
        "os",
        SimpleNamespace(O_RDONLY=os.O_RDONLY, open=os.open, supports_dir_fd=set(), name="nt"),
    )
    monkeypatch.setattr(module, limit_name, 7)
    captured = []

    def read(root, relative, maximum):
        captured.append((root, relative, maximum))
        return b"verified"

    monkeypatch.setattr(windows_files, "read_windows_regular_file", read)
    assert getattr(module, reader)(tmp_path, "source.py") == b"verified"
    assert captured == [(tmp_path, "source.py", 7)]


@pytest.mark.skipif(sys.platform != "win32", reason="Actual Windows handle API smoke")
def test_actual_windows_regular_read(tmp_path):
    source = tmp_path / "模块.py"
    source.write_bytes(b"safe source\n")
    assert windows_files.read_windows_regular_file(tmp_path, source.name, 4) == b"safe "


@pytest.mark.skipif(sys.platform != "win32", reason="Actual Windows handle API smoke")
def test_actual_windows_leaf_symlink_rejection(tmp_path):
    source = tmp_path / "source.py"
    source.write_bytes(b"safe source\n")
    link = tmp_path / "link.py"
    try:
        link.symlink_to(source)
    except OSError:
        pytest.skip("Windows account cannot create symlinks")
    with pytest.raises(OSError):
        windows_files.read_windows_regular_file(tmp_path, link.name, 20)
