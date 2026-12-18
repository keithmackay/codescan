import pytest

from codespyglass.analyzers.inventory import inventory_file
from codespyglass.discovery import discover_files


def test_discovery_excludes_hidden_paths_by_default_and_can_include_them(tmp_path):
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden" / "secret.py").write_text("pass\n", encoding="utf-8")
    (tmp_path / "visible.py").write_text("pass\n", encoding="utf-8")

    assert [item.relative_path for item in discover_files(tmp_path)] == ["visible.py"]
    assert [item.relative_path for item in discover_files(tmp_path, include_hidden=True)] == [
        ".hidden/secret.py",
        "visible.py",
    ]


def test_discovery_globs_match_components_root_paths_and_recursive_directories(tmp_path):
    (tmp_path / "src" / "nested").mkdir(parents=True)
    (tmp_path / "src" / "main.py").write_text("pass\n", encoding="utf-8")
    (tmp_path / "src" / "nested" / "worker.py").write_text("pass\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("docs\n", encoding="utf-8")

    files = discover_files(tmp_path, excludes=("*.py",))
    assert [item.relative_path for item in files] == ["README.md"]

    files = discover_files(tmp_path, excludes=("/src/*.py",))
    assert [item.relative_path for item in files] == ["README.md", "src/nested/worker.py"]

    files = discover_files(tmp_path, excludes=("src/**/*.py",))
    assert [item.relative_path for item in files] == ["README.md"]


def test_discovery_normalizes_windows_glob_separators_and_prunes_directory(tmp_path):
    (tmp_path / "src" / "nested").mkdir(parents=True)
    (tmp_path / "src" / "nested" / "file.js").write_text("x\n", encoding="utf-8")
    (tmp_path / "keep.py").write_text("pass\n", encoding="utf-8")

    files = discover_files(tmp_path, excludes=(r"src\**\*.js",))
    assert [item.relative_path for item in files] == ["keep.py"]
    assert [item.relative_path for item in discover_files(tmp_path, excludes=("src/",))] == [
        "keep.py"
    ]


def test_exclusion_patterns_cannot_match_outside_the_scan_root(tmp_path):
    (tmp_path / "file.py").write_text("pass\n", encoding="utf-8")

    files = discover_files(tmp_path, excludes=("../**",))

    assert [item.relative_path for item in files] == ["file.py"]


def test_discovery_skips_file_and_directory_symlinks(tmp_path):
    target = tmp_path / "real-folder"
    target.mkdir()
    (target / "inside.py").write_text("pass\n", encoding="utf-8")
    (tmp_path / "outside.py").write_text("pass\n", encoding="utf-8")
    try:
        (tmp_path / "linked-file.py").symlink_to(tmp_path / "outside.py")
        (tmp_path / "linked-dir").symlink_to(target, target_is_directory=True)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"symlinks are unavailable: {exc}")

    assert [item.relative_path for item in discover_files(tmp_path)] == [
        "outside.py",
        "real-folder/inside.py",
    ]


def test_inventory_handles_unicode_names_empty_files_and_invalid_utf8(tmp_path):
    empty = tmp_path / "résumé.py"
    empty.write_bytes(b"")
    invalid = tmp_path / "invalid.py"
    invalid.write_bytes(b"value = '\xff'\n\n")

    empty_item = inventory_file(empty, tmp_path)
    invalid_item = inventory_file(invalid, tmp_path)

    assert (empty_item.path, empty_item.loc, empty_item.total_lines, empty_item.bytes) == (
        "résumé.py",
        0,
        0,
        0,
    )
    assert (invalid_item.loc, invalid_item.blank_lines, invalid_item.total_lines) == (1, 1, 2)


def test_excluding_nested_output_keeps_its_ancestor_source_files(tmp_path):
    app = tmp_path / "app"
    (app / "reports").mkdir(parents=True)
    (app / "nested").mkdir()
    (app / "main.py").write_text("value = 1\n")
    (app / "nested" / "more.py").write_text("value = 2\n")
    (app / "reports" / "report.html").write_text("private output")
    found = discover_files(tmp_path, exclude_paths=(app / "reports",))
    assert {entry.relative_path for entry in found} == {"app/main.py", "app/nested/more.py"}
