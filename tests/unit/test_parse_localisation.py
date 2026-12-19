"""A whole-file parse error is localised to the top-level chunk the grammar cannot handle."""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import pytest

from codespyglass.languages import treesitter
from codespyglass.languages.chunking import (
    blank_spans,
    chunk_starts,
    comment_only,
    statement_starts,
    top_level_chunks,
)
from codespyglass.languages.runner import analyze_source

FIXTURES = Path(__file__).parents[1] / "fixtures" / "parser_gaps"
WHOLE_FILE = FIXTURES / "whole_file_gap.sh"
GAP_LINE = 110
ASSIGNMENT_RUN = FIXTURES / "assignment_run_gap.sh"
RUN_GAP_LINE = 119  # The middle of an 18-line run of assignments (lines 110-127).

POWERSHELL = b"""# ===========================================
# Synthetic maintenance helpers
# ===========================================

param(
    [string]$Path = '.'
)

# -------------------------------------------

function Get-Label {
    param([string]$Name)
    "label: $Name"
}

$fallback = $null ?? 'default'

function Get-Count {
    param([object[]]$Items)
    $Items.Count
}

Write-Output (Get-Label -Name $Path)
"""


def _first_pass(language: str, source: bytes) -> treesitter.ParseRecovery:
    return treesitter.error_recovery(treesitter._parse(language, source, ""))


def _lines(text: str) -> bytes:
    return text.encode()


# -- boundary finder -------------------------------------------------------


def test_chunks_start_at_column_zero_after_a_blank_line():
    source = _lines("a() {\n  x\n}\n\nb() {\n\n  y\n}\n\n  indented\n\nc=1\n")
    assert chunk_starts(source) == [0, 4, 11]


def test_chunks_cover_the_source_contiguously():
    source = WHOLE_FILE.read_bytes()
    chunks = top_level_chunks(source)
    assert chunks[0][0] == 0 and chunks[-1][1] == len(source)
    assert all(left[1] == right[0] for left, right in pairwise(chunks))
    assert len(chunks) > 10


def test_no_boundary_inside_open_brackets():
    source = _lines("x = [\n  1,\n\nnot_a_boundary,\n]\n\ny = 2\n")
    assert chunk_starts(source) == [0, 6]


def test_brackets_inside_strings_and_comment_lines_are_ignored():
    source = _lines("echo \"(\" '['\n# note (\n\nnext\n")
    assert chunk_starts(source) == [0, 3]


def test_closing_bracket_line_is_never_a_boundary():
    # Depth never goes below zero, but a column-0 closer still starts no chunk.
    source = _lines("a\n\n}\n\nb\n")
    assert chunk_starts(source) == [0, 4]


def test_no_boundary_inside_a_heredoc():
    source = _lines("cat <<'EOF'\nline\n\nlooks_top_level\nEOF\n\nnext\n")
    assert chunk_starts(source) == [0, 6]


def test_indented_heredoc_terminators_are_recognised():
    source = _lines("cat <<-END\n\tbody\n\nbody2\n\tEND\n\nnext\n")
    assert chunk_starts(source) == [0, 6]


def test_shift_operator_without_terminator_is_not_a_heredoc():
    source = _lines("std::cout << value;\n\nint main() {\n  return 0;\n}\n")
    assert chunk_starts(source) == [0, 2]


def test_no_boundary_inside_a_powershell_here_string():
    source = _lines('$t = @"\nhead\n\ncolumn_zero\n"@\n\n$u = 1\n')
    assert chunk_starts(source) == [0, 6]


@pytest.mark.parametrize("continuation", ["\\", "`"])
def test_continued_lines_are_not_boundaries(continuation):
    source = _lines(f"command {continuation}\n\nargument\n\nnext\n")
    assert chunk_starts(source) == [0, 4]


@pytest.mark.parametrize(
    ("chunk", "expected"),
    [
        (b"# ===\n", True),
        (b"\n\n   \n", True),
        (b"// one\n// two\n\n", True),
        (b"<#\n.SYNOPSIS\n  text\n#>\n", True),
        (b"/* a\n * b\n */\n", True),
        (b"# note\n$x = 1\n", False),
        (b"<# a #> $x\n", False),
        (b"/* a */ int x;\n", False),
        (b"param([string]$a)\n", False),
    ],
)
def test_comment_only_chunks(chunk, expected):
    assert comment_only(chunk) is expected


def test_blanking_keeps_every_offset_and_newline():
    source = b"abc\ndef\r\nghi\n"
    blanked = blank_spans(source, [(4, 9)])
    assert len(blanked) == len(source)
    assert blanked == b"abc\n    \n" + b"ghi\n"
    assert [i for i, b in enumerate(blanked) if b == 0x0A] == [
        i for i, b in enumerate(source) if b == 0x0A
    ]


# -- localisation ----------------------------------------------------------


def test_pinned_bash_grammar_puts_nearly_the_whole_fixture_in_one_error():
    """Documents the upstream behaviour localisation exists for."""
    source = WHOLE_FILE.read_bytes()
    recovery = _first_pass("bash", source)
    assert len(recovery.regions) == 1
    start, end = recovery.regions[0]
    assert start < 10 and end >= source.count(b"\n")
    assert not treesitter.tolerable(recovery, len(source))


def test_whole_file_error_is_localised_to_the_failing_chunk():
    source = WHOLE_FILE.read_bytes()
    root, recovery = treesitter.parse_source_tolerant("bash", source, ".sh")

    assert recovery.regions == ((GAP_LINE, GAP_LINE),)
    assert recovery.unparsed_bytes <= treesitter.LOCALISED_MAX_FRACTION * len(source)
    assert not root.has_error
    # Offsets are kept: node text read from the original source is unchanged.
    functions = [node for node in treesitter.walk(root) if node.type == "function_definition"]
    assert len(functions) == 12
    assert all(
        treesitter.text(node, source).split("(")[0].strip()
        in {
            "log",
            "die",
            "require",
            "parse_flags",
            "pick_color",
            "ensure_dir",
            "rotate_log",
            "wait_for_exit",
            "crashed",
            "run_once",
            "supervise",
            "main",
        }
        for node in functions
    )


def test_localised_file_is_measured_outside_the_region():
    result = analyze_source("bash", WHOLE_FILE.read_bytes(), ".sh", WHOLE_FILE.name)

    assert result.status == "completed"
    assert result.parse_status == "recovered"
    assert result.unparsed_regions == 1
    assert result.first_unparsed_line == GAP_LINE
    assert result.reason is not None
    assert f"1 region(s), first at line {GAP_LINE}" in result.reason
    assert "excluded from measurement" in result.reason
    assert "malformed" not in result.reason
    assert result.functions is not None and len(result.functions) == 12
    assert all(not (item.line <= GAP_LINE <= item.end_line) for item in result.functions)
    # The functions after the blanked line are measured, with their real lines.
    supervise = next(item for item in result.functions if item.line > GAP_LINE)
    assert supervise.line == GAP_LINE + 2


def test_genuinely_garbage_shell_is_still_unparsed():
    source = b"".join(
        b'fn_%d() {\n  if [[ "$x" == ) then\n    ((( ]]\n  fi\n}\n\n' % i for i in range(12)
    )
    with pytest.raises(treesitter.SourceSyntaxUnavailable):
        treesitter.parse_source_tolerant("bash", source)
    result = analyze_source("bash", source, ".sh", "garbage.sh")
    assert result.parse_status == "unparsed"
    assert result.functions is None


def test_comment_only_and_param_chunks_are_never_blamed():
    # The PowerShell grammar flags a comment-only source and a lone param block.
    assert _first_pass("powershell", b"# ===\n").recovered
    assert _first_pass("powershell", b"param(\n    [string]$Path = '.'\n)\n").recovered
    assert not treesitter.tolerable(_first_pass("powershell", POWERSHELL), len(POWERSHELL))

    _, recovery = treesitter.parse_source_tolerant("powershell", POWERSHELL, ".ps1")

    assert recovery.regions == ((16, 16),)
    result = analyze_source("powershell", POWERSHELL, ".ps1", "helpers.ps1")
    assert result.parse_status == "recovered"
    assert result.first_unparsed_line == 16


@pytest.mark.parametrize(
    ("language", "suffix", "source"),
    [
        ("bash", ".sh", b"#!/bin/sh\necho hi\n"),
        ("powershell", ".ps1", b"# banner\nWrite-Output 'hi'\n"),
        ("typescript", ".ts", b"export const a = 1;\n"),
        ("javascript", ".js", b"const a = 1;\n"),
    ],
)
def test_a_utf8_bom_is_not_a_parse_error(language, suffix, source):
    with_bom = b"\xef\xbb\xbf" + source
    root, recovery = treesitter.parse_source_tolerant(language, with_bom, suffix)
    assert not recovery.recovered and not root.has_error
    assert root.end_byte == len(with_bom)
    first = root.named_children[0]
    assert first.start_byte == 3  # Offsets still index the original bytes.
    assert treesitter.text(first, with_bom) == treesitter.text(
        treesitter.parse_source(language, source, suffix).named_children[0], source
    )
    result = analyze_source(language, with_bom, suffix, f"bom{suffix}")
    assert result.parse_status == "clean"


def test_localisation_respects_the_chunk_budget(monkeypatch):
    monkeypatch.setattr(treesitter, "LOCALISED_MAX_CHUNKS", 0)
    with pytest.raises(treesitter.SourceSyntaxUnavailable) as raised:
        treesitter.parse_source_tolerant("bash", WHOLE_FILE.read_bytes())
    # Today's rejection and reason are kept: the first-pass region.
    assert raised.value.recovery is not None
    assert raised.value.recovery.first_line is not None
    assert raised.value.recovery.first_line < 10


def test_localisation_respects_the_byte_budget(monkeypatch):
    monkeypatch.setattr(treesitter, "LOCALISED_MAX_FRACTION", 0.001)
    with pytest.raises(treesitter.SourceSyntaxUnavailable):
        treesitter.parse_source_tolerant("bash", WHOLE_FILE.read_bytes())
    result = analyze_source("bash", WHOLE_FILE.read_bytes(), ".sh", WHOLE_FILE.name)
    assert result.parse_status == "unparsed"
    assert result.reason is not None and "more than CodeSpyglass measures around" in result.reason


def test_too_many_failing_chunks_are_not_localised():
    bad = b'X="${V:-a|b|c}"\n\n'
    good = b'f%d() {\n  echo "%d"\n}\n\n'
    source = b"".join(good % (i, i) + bad for i in range(treesitter.LOCALISED_MAX_CHUNKS + 1))
    with pytest.raises(treesitter.SourceSyntaxUnavailable):
        treesitter.parse_source_tolerant("bash", source)


def test_chunk_parses_are_capped(monkeypatch):
    source = WHOLE_FILE.read_bytes()
    calls: list[int] = []
    real = treesitter._parse

    def counting(language_id, data, suffix, deadline=None):
        calls.append(len(data))
        return real(language_id, data, suffix, deadline)

    monkeypatch.setattr(treesitter, "_parse", counting)
    monkeypatch.setattr(treesitter, "LOCALISE_MAX_CHUNK_PARSES", 3)
    try:
        treesitter.parse_source_tolerant("bash", source)
    except treesitter.SourceSyntaxUnavailable:
        pass
    chunk_parses = [size for size in calls if size != len(source)]
    assert 0 < len(chunk_parses) <= 3


def test_chunks_are_merged_down_to_the_cap():
    chunks = [(index, index + 1) for index in range(10)]
    merged = treesitter._coarsen(chunks, 3)
    assert len(merged) <= 3
    assert merged[0][0] == 0 and merged[-1][1] == 10
    assert all(left[1] == right[0] for left, right in pairwise(merged))
    assert treesitter._coarsen(chunks, 20) == chunks


def test_deadline_during_localisation_keeps_the_original_rejection(monkeypatch):
    source = WHOLE_FILE.read_bytes()
    real = treesitter._parse

    def expire_on_chunks(language_id, data, suffix, deadline=None):
        if len(data) != len(source):
            raise treesitter.ParseDeadlineExceeded(2)
        return real(language_id, data, suffix, deadline)

    monkeypatch.setattr(treesitter, "_parse", expire_on_chunks)
    with pytest.raises(treesitter.SourceSyntaxUnavailable) as raised:
        treesitter.parse_source_tolerant("bash", source)
    assert raised.value.recovery is not None


# -- narrowing to the failing lines -----------------------------------------


def _line_offsets(source: bytes) -> list[int]:
    return [0, *(index + 1 for index, byte in enumerate(source[:-1]) if byte == 0x0A)]


def test_statement_starts_skip_nested_heredoc_continued_and_closing_lines():
    source = _lines("a=1\nf() {\n  inner\n}\ncat <<EOF\nbody\nEOF\ncmd \\\n  arg\n\n  last\n")
    offsets = _line_offsets(source)
    assert statement_starts(source) == [offsets[i] for i in (0, 1, 4, 7, 10)]
    assert statement_starts(source, nested=True) == [offsets[i] for i in (0, 1, 2, 4, 7, 10)]


def test_failing_line_in_a_run_of_assignments_is_blanked_alone():
    source = ASSIGNMENT_RUN.read_bytes()
    assert not treesitter.tolerable(_first_pass("bash", source), len(source))

    root, recovery = treesitter.parse_source_tolerant("bash", source, ".sh")

    assert recovery.regions == ((RUN_GAP_LINE, RUN_GAP_LINE),)
    assert not root.has_error
    lines = source.split(b"\n")
    gap = lines[RUN_GAP_LINE - 1]
    assert recovery.unparsed_bytes == len(gap.strip())
    # Every other assignment in the run is still parsed.
    names = {
        treesitter.text(node, source).split("=")[0]
        for node in treesitter.walk(root)
        if node.type == "variable_assignment" and node.parent.type == "program"
    }
    assert {"MODE", "CRASH_PATTERN", "WORKER_NAME", "KEEP_LOGS"} <= names
    assert "MODULE_ERRORS" not in names


def test_chunk_over_budget_is_recovered_at_line_granularity(monkeypatch):
    source = ASSIGNMENT_RUN.read_bytes()
    offsets = _line_offsets(source)
    chunk = next(
        span for span in top_level_chunks(source) if span[0] <= offsets[RUN_GAP_LINE - 1] < span[1]
    )
    assert treesitter._weight(source, chunk) > treesitter.LOCALISED_MAX_FRACTION * len(source)

    result = analyze_source("bash", source, ".sh", ASSIGNMENT_RUN.name)
    assert result.parse_status == "recovered"
    assert result.first_unparsed_line == RUN_GAP_LINE
    assert result.reason is not None
    assert f"1 region(s), first at line {RUN_GAP_LINE}" in result.reason
    assert result.functions is not None and len(result.functions) == 12

    # Without narrowing the chunk is over budget and the file is rejected.
    monkeypatch.setattr(treesitter, "statement_starts", lambda *_args, **_kwargs: [])
    with pytest.raises(treesitter.SourceSyntaxUnavailable):
        treesitter.parse_source_tolerant("bash", source)


def test_context_only_failures_are_restored_before_the_chunk_cap():
    # Each `else` after a blank line is a chunk that fails alone but parses in
    # context; there are far more of them than LOCALISED_MAX_CHUNKS.
    block = b'if [[ -n "$X%d" ]]; then\n  echo yes%d\n\nelse\n  echo no%d\nfi\n\n'
    source = (
        b"".join(block % (i, i, i) for i in range(10))
        + b'X="${V:-a|b|c}"\n\n'
        + b"".join(block % (i, i, i) for i in range(10, 20))
    )
    assert not treesitter.tolerable(_first_pass("bash", source), len(source))
    failing_alone = [
        span
        for span in top_level_chunks(source)
        if treesitter._parse("bash", source[span[0] : span[1]], "").has_error
    ]
    assert len(failing_alone) > 16

    _, recovery = treesitter.parse_source_tolerant("bash", source)

    assert recovery.regions == ((71, 71),)


@pytest.mark.parametrize("cap", [1, 5, 25, 40, 60])
def test_total_parse_budget_is_honoured(monkeypatch, cap):
    source = ASSIGNMENT_RUN.read_bytes()
    calls: list[int] = []
    real = treesitter._parse

    def counting(language_id, data, suffix, deadline=None):
        calls.append(len(data))
        return real(language_id, data, suffix, deadline)

    monkeypatch.setattr(treesitter, "_parse", counting)
    monkeypatch.setattr(treesitter, "LOCALISE_MAX_PARSES", cap)
    try:
        root, recovery = treesitter.parse_source_tolerant("bash", source)
    except treesitter.SourceSyntaxUnavailable:
        root = None
    assert len(calls) <= cap + 1  # The first pass is not localisation.
    if root is not None:
        # Whatever the budget allowed is a validated state, never a guess.
        assert not root.has_error
        assert recovery.first_line is not None and recovery.first_line <= RUN_GAP_LINE
        assert recovery.regions[0][1] >= RUN_GAP_LINE


def test_deadline_during_narrowing_keeps_the_last_validated_span(monkeypatch):
    source = ASSIGNMENT_RUN.read_bytes()
    real = treesitter._parse
    full_parses: list[int] = []

    def expire_after_restore(language_id, data, suffix, deadline=None):
        if len(data) == len(source):
            full_parses.append(1)
            if len(full_parses) > 3:  # First pass, blank-all, one narrowing step.
                raise treesitter.ParseDeadlineExceeded(2)
        return real(language_id, data, suffix, deadline)

    monkeypatch.setattr(treesitter, "_parse", expire_after_restore)
    try:
        root, recovery = treesitter.parse_source_tolerant("bash", source)
    except treesitter.SourceSyntaxUnavailable:
        return  # The chunk-sized span is over budget; rejection is correct.
    assert not root.has_error
    assert recovery.regions[0][0] <= RUN_GAP_LINE <= recovery.regions[0][1]
