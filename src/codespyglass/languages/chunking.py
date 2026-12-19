"""Language-agnostic top-level chunking used to localise whole-file parse errors.

A chunk boundary is deliberately conservative: a line that starts at column 0
right after a blank line, outside heredocs and here-strings, not continued from
the line before, not a closing bracket, and with no bracket left open above it.
A missed boundary only makes localisation coarser; the tolerant parser
re-validates every chunk it blames with a full re-parse, so an imprecise
boundary can never make a broken file look clean.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import defaultdict

# `<<EOF`, `<<-EOF`, `<<~EOF`, `<< 'EOF'`, `<<"EOF"` and PHP's `<<<EOT`. A match
# only counts when a later line holds the terminator word, so `cout << value`
# (C++) is ignored unless a line reads exactly `value`.
_HEREDOC = re.compile(rb"(?<!<)<<[<\-~]?[ \t]*([\"']?)([A-Za-z_][A-Za-z0-9_]*)\1")
# Quoted strings on one line are removed before brackets are counted.
_STRINGS = re.compile(rb"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'")
_OPEN = frozenset(b"([{")
_CLOSE = frozenset(b")]}")
_LINE_COMMENT_PREFIXES = (b"#", b"//", b"--", b";", b"*")
_BLOCK_COMMENTS = ((b"/*", b"*/"), (b"<#", b"#>"))


def _lines(source: bytes) -> list[tuple[int, bytes]]:
    """(start offset, line without its newline) for every line."""
    lines: list[tuple[int, bytes]] = []
    offset = 0
    for line in source.split(b"\n"):
        lines.append((offset, line))
        offset += len(line) + 1
    return lines


def _blank(line: bytes) -> bool:
    return not line.strip()


def _closing_lines(lines: list[tuple[int, bytes]]) -> dict[bytes, list[int]]:
    """Index of every stripped line, so a heredoc terminator is found by bisection."""
    index: dict[bytes, list[int]] = defaultdict(list)
    for number, (_, line) in enumerate(lines):
        index[line.strip()].append(number)
    return index


def _next(index: dict[bytes, list[int]], key: bytes, after: int) -> int | None:
    rows = index.get(key, [])
    position = bisect_right(rows, after)
    return rows[position] if position < len(rows) else None


def _here_string_closers(lines: list[tuple[int, bytes]]) -> dict[bytes, list[int]]:
    """Rows that can close a PowerShell here-string (`"@` or `'@` at column 0)."""
    index: dict[bytes, list[int]] = defaultdict(list)
    for number, (_, line) in enumerate(lines):
        if line.startswith((b'"@', b"'@")):
            index[line[:2]].append(number)
    return index


def _here_string_end(
    lines: list[tuple[int, bytes]], closers: dict[bytes, list[int]], number: int
) -> int | None:
    """PowerShell `@"`/`@'` here-strings close at a line starting `"@`/`'@`."""
    stripped = lines[number][1].rstrip()
    for opener, closer in ((b'@"', b'"@'), (b"@'", b"'@")):
        if stripped.endswith(opener):
            return _next(closers, closer, number)
    return None


def _scan(lines: list[tuple[int, bytes]]) -> list[tuple[int, bool]]:
    """Per line: the bracket depth before it, and whether it is heredoc or here-string body.

    A heredoc's terminator line counts as body; the line after it does not.
    """
    terminators = _closing_lines(lines)
    closers = _here_string_closers(lines)
    states: list[tuple[int, bool]] = []
    depth = 0
    skip_until = -1
    for number, (_, line) in enumerate(lines):
        if number <= skip_until:
            states.append((depth, True))
            continue
        states.append((depth, False))
        end = _here_string_end(lines, closers, number)
        for match in _HEREDOC.finditer(line):
            found = _next(terminators, match.group(2), number)
            if found is not None:
                end = max(end or -1, found)
        if end is not None:
            skip_until = end
        if line.lstrip().startswith(_LINE_COMMENT_PREFIXES):
            continue
        unquoted = _STRINGS.sub(b"", line)
        for byte in unquoted:
            if byte in _OPEN:
                depth += 1
            elif byte in _CLOSE:
                depth = max(depth - 1, 0)
    return states


def _continues(line: bytes) -> bool:
    return line.rstrip().endswith((b"\\", b"`"))


def chunk_starts(source: bytes) -> list[int]:
    """Line numbers (0-based) where a top-level chunk starts; always includes 0."""
    lines = _lines(source)
    starts = [0]
    for number, (depth, body) in enumerate(_scan(lines)):
        line = lines[number][1]
        if (
            number > 0
            and not body
            and depth == 0
            and not _blank(line)
            and line[:1] not in (b" ", b"\t")
            and line[:1] not in (b")", b"]", b"}")
            and _blank(lines[number - 1][1])
            and not (number > 1 and _continues(lines[number - 2][1]))
        ):
            starts.append(number)
    return starts


def statement_starts(source: bytes, *, nested: bool = False) -> list[int]:
    """Byte offsets of lines that can start a statement, at any indentation.

    Such a line is not blank, not heredoc or here-string body, does not start
    with a closing bracket and is not continued from the line before. Without ``nested`` it must also be outside open
    brackets. These are the cut points used to narrow a blamed chunk; the
    caller re-parses every narrowing, so an imperfect cut is rejected, never
    trusted.
    """
    lines = _lines(source)
    return [
        lines[number][0]
        for number, (depth, body) in enumerate(_scan(lines))
        if not body
        and (nested or depth == 0)
        and not _blank(lines[number][1])
        and lines[number][1].lstrip()[:1] not in (b")", b"]", b"}")
        and not (number > 0 and _continues(lines[number - 1][1]))
    ]


def top_level_chunks(source: bytes) -> list[tuple[int, int]]:
    """Contiguous byte spans covering the whole source, one per top-level chunk."""
    lines = _lines(source)
    offsets = [lines[number][0] for number in chunk_starts(source)]
    ends = [*offsets[1:], len(source)]
    return [(start, end) for start, end in zip(offsets, ends, strict=True) if end > start]


def comment_only(chunk: bytes) -> bool:
    """True when a chunk holds nothing but blank lines and comments.

    Some grammars flag a source with no statement as an error, so such a chunk
    parsed alone must never be blamed.
    """
    closer: bytes | None = None
    for raw in chunk.split(b"\n"):
        line = raw.strip()
        if closer is not None:
            if closer in line:
                rest = line.split(closer, 1)[1].strip()
                closer = None
                if rest and not rest.startswith(_LINE_COMMENT_PREFIXES):
                    return False
            continue
        if not line:
            continue
        opened = next((pair for pair in _BLOCK_COMMENTS if line.startswith(pair[0])), None)
        if opened is not None:
            rest = line[len(opened[0]) :]
            if opened[1] in rest:
                tail = rest.split(opened[1], 1)[1].strip()
                if tail and not tail.startswith(_LINE_COMMENT_PREFIXES):
                    return False
            else:
                closer = opened[1]
            continue
        if not line.startswith(_LINE_COMMENT_PREFIXES):
            return False
    return True


def blank_spans(source: bytes, spans: list[tuple[int, int]]) -> bytes:
    """Replace every byte but `\\n` in the spans with a space, keeping all offsets."""
    data = bytearray(source)
    for start, end in spans:
        data[start:end] = bytes(b if b == 0x0A else 0x20 for b in data[start:end])
    return bytes(data)
