"""Line display rounding is consistent across Python and offline JavaScript."""

import json
import math
import shutil
import subprocess

import pytest

from codespyglass.renderers.line_units import KLOC_JS, format_kloc, format_line_prose


@pytest.mark.parametrize(
    "value,expected",
    [
        (None, "Not measured"),
        (True, "Not measured"),
        ("1234", "Not measured"),
        (math.nan, "Not measured"),
        (math.inf, "Not measured"),
        (-math.inf, "Not measured"),
        (0, "0k"),
        (-0.0, "0k"),
        (0.0001, "<1k"),
        (999, "<1k"),
        (999.999, "<1k"),
        (1000, "1k"),
        (1499, "1k"),
        (1500, "2k"),
        (2500, "3k"),
        (12500, "13k"),
        (151043, "151k"),
        (1000000, "1,000k"),
        (-24, "-<1k"),
        (-1500, "-2k"),
        (2**53, "Not measured"),
        (10**1000, "Not measured"),
    ],
)
def test_shared_line_count_rules_preserve_unknown_and_round_whole_thousands(value, expected):
    assert format_kloc(value) == expected


def test_javascript_and_python_rounding_match_for_counts_rates_and_unknowns():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js required for shared formatter parity")
    values = [
        None,
        False,
        "1234",
        0,
        0.1,
        -0.1,
        999.999,
        1000,
        1499.999,
        1500,
        2500,
        12345,
        151043,
        -999,
        -2500,
        2**53,
        10**1000,
    ]
    script = (
        KLOC_JS
        + "const fs=require('fs');const values=JSON.parse(fs.readFileSync(0,'utf8'));values.push(NaN,Infinity,-Infinity);process.stdout.write(JSON.stringify(values.map(formatKloc)));"
    )
    actual = subprocess.run(
        [node, "-e", script],
        input=json.dumps(values),
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    assert json.loads(actual.stdout) == [
        format_kloc(value) for value in values + [math.nan, math.inf, -math.inf]
    ]


def test_unit_anchored_prose_changes_only_line_counts_not_other_numbers_or_coordinates():
    text = "1,234 files; 5,678 nonblank lines; 75/100 lines (75%); version 1.2.3; api.py:1234 lines; line 1234; +2,500 LOC; -234 physical lines; 99 functions."
    assert (
        format_line_prose(text)
        == "1,234 files; 6k nonblank lines; <1k/<1k lines (75%); version 1.2.3; api.py:1234 lines; line 1234; +3k LOC; -<1k physical lines; 99 functions."
    )
    assert (
        format_line_prose("1k lines; <1k lines; 1.2.3 lines; 1234 KLOC")
        == "1k lines; <1k lines; 1.2.3 lines; 1234 KLOC"
    )


def test_unit_anchored_prose_preserves_filenames_paths_and_sentence_punctuation():
    text = "File named release 123 lines.py at line 42; 1234 lines. Also 2500 LOC. Paths: 123 lines/file.ts and 500 lines\\module.py."
    assert (
        format_line_prose(text)
        == "File named release 123 lines.py at line 42; 1k lines. Also 3k LOC. Paths: 123 lines/file.ts and 500 lines\\module.py."
    )


def test_compound_line_units_and_per_thousand_values_are_not_confused():
    assert (
        format_line_prose("12345 nonblank physical lines and 100 files")
        == "12k nonblank physical lines and 100 files"
    )
