from codescan.analyzers.inventory import inventory_file
from codescan.discovery import detect_language, discover_files
from codescan.renderers.csv import render_inventory_csv


def test_language_mapping_covers_initial_languages():
    cases = {
        "app.cs": "C#",
        "Main.java": "Java",
        "app.js": "JavaScript",
        "app.ts": "TypeScript",
        "app.cpp": "C++",
        "core.c": "C",
        "legacy.C": "C++",
        "shared.h": "C/C++",
        "main.go": "Go",
        "main.py": "Python",
        "index.php": "PHP",
        "task.rb": "Ruby",
        "schema.sql": "SQL",
        "unknown.zzz": "unknown",
    }
    for filename, expected in cases.items():
        assert detect_language(filename) == expected


def test_inventory_counts_nonblank_physical_lines(tmp_path):
    source = tmp_path / "sample.py"
    source.write_bytes(b"one\r\n\r\ntwo")
    item = inventory_file(source, tmp_path)
    assert item.language == "Python"
    assert item.loc == 2
    assert item.blank_lines == 1
    assert item.total_lines == 3
    assert item.bytes == 10


def test_inventory_handles_empty_and_invalid_utf8_as_text(tmp_path):
    empty = tmp_path / "empty.py"
    empty.write_bytes(b"")
    invalid = tmp_path / "invalid.py"
    invalid.write_bytes(b"alpha\n\xff\n")

    empty_item = inventory_file(empty, tmp_path)
    assert (empty_item.loc, empty_item.total_lines) == (0, 0)
    invalid_item = inventory_file(invalid, tmp_path)
    assert invalid_item.is_binary is False
    assert (invalid_item.loc, invalid_item.total_lines) == (2, 2)


def test_inventory_counts_a_final_newline_as_a_line_terminator_not_an_extra_line(tmp_path):
    source = tmp_path / "final-newline.py"
    source.write_bytes(b"one\n")

    item = inventory_file(source, tmp_path)

    assert (item.loc, item.blank_lines, item.total_lines) == (1, 0, 1)


def test_inventory_marks_binary_files_and_does_not_count_them_as_source_lines(tmp_path):
    source = tmp_path / "image.png"
    source.write_bytes(b"\x89PNG\r\n\x1a\n\x00data")

    item = inventory_file(source, tmp_path)

    assert item.is_binary is True
    assert (item.loc, item.blank_lines, item.total_lines) == (0, 0, 0)
    assert item.bytes == len(b"\x89PNG\r\n\x1a\n\x00data")


def test_discovery_skips_common_generated_folders_and_git(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("pass\n", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "internal.py").write_text("pass\n", encoding="utf-8")
    (tmp_path / "src" / ".git").mkdir()
    (tmp_path / "src" / ".git" / "nested.py").write_text("pass\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "vendor.js").write_text("x\n", encoding="utf-8")
    assert [item.relative_path for item in discover_files(tmp_path)] == ["src/main.py"]


def test_inventory_csv_has_stable_columns_order_and_quotes_paths():
    from codescan.analyzers.inventory import FileInventory

    items = [
        FileInventory("z.py", "Python", 1, 0, 1, 9),
        FileInventory("a,`b.py", "Python", 2, 1, 3, 20),
    ]

    rendered = render_inventory_csv(items)

    assert rendered.splitlines()[0] == "path,language,loc,blank_lines,bytes,is_binary"
    assert rendered.splitlines()[1] == '"a,`b.py",Python,2,1,20,false'
    assert rendered.splitlines()[2] == "z.py,Python,1,0,9,false"
