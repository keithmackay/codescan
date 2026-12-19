"""Shared syntax traversal. Grammars are installed with CodeSpyglass, never a target."""

from __future__ import annotations

import sys
import warnings
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from importlib import import_module
from time import monotonic

from tree_sitter import Language, Node, Parser

from codespyglass.languages.base import FunctionMetric

_SAFE_PROGRESS_CALLBACK = sys.version_info >= (3, 14)
_PARSE_TIMEOUT_SECONDS = 2
# Timeouts are generous: a deadline guards against pathological input, never a
# performance target. Large files get more time, and a loaded machine still
# finishes valid source well inside the cap.
_PARSE_TIMEOUT_SECONDS_PER_CHUNK = 1
_PARSE_TIMEOUT_CHUNK_BYTES = 256 * 1024
_PARSE_TIMEOUT_MAX_SECONDS = 30

# Error-recovered trees are accepted only while the unparsed part is small and
# local. A region is one outermost ERROR or MISSING node. Each region weighs at
# least TOLERATED_REGION_MIN_BYTES, so zero-width MISSING nodes still count and a
# short file with any gap is rejected rather than measured.
TOLERATED_UNPARSED_FRACTION = 0.02
TOLERATED_UNPARSED_REGIONS = 5
TOLERATED_REGION_MIN_BYTES = 16

GRAMMARS = {
    "javascript": ("tree_sitter_javascript", "language"),
    "typescript": ("tree_sitter_typescript", "language_typescript"),
    "tsx": ("tree_sitter_typescript", "language_tsx"),
    "java": ("tree_sitter_java", "language"),
    "csharp": ("tree_sitter_c_sharp", "language"),
    "php": ("tree_sitter_php", "language_php"),
    "go": ("tree_sitter_go", "language"),
    "ruby": ("tree_sitter_ruby", "language"),
    "cpp": ("tree_sitter_cpp", "language"),
    "c": ("tree_sitter_c", "language"),
    "kotlin": ("tree_sitter_kotlin", "language"),
    "bash": ("tree_sitter_bash", "language"),
    "powershell": ("tree_sitter_powershell", "language"),
    "rust": ("tree_sitter_rust", "language"),
    "scala": ("tree_sitter_scala", "language"),
    "terraform": ("tree_sitter_hcl", "language"),
    "dockerfile": ("codespyglass.languages.dockerfile.grammar", "language"),
    "bicep": ("tree_sitter_bicep", "language"),
}


@cache
def _language(language_id: str) -> Language:
    module_name, factory_name = GRAMMARS[language_id]
    language = getattr(import_module(module_name), factory_name)()
    return language if isinstance(language, Language) else Language(language)


class ParseDeadlineExceeded(ValueError):
    """The parser deadline expired; the source was not judged malformed."""

    def __init__(self, seconds: int) -> None:
        super().__init__(f"parser deadline of {seconds} s expired")
        self.seconds = seconds


class SourceSyntaxUnavailable(ValueError):
    """The grammar could not parse enough of the source to measure it."""

    def __init__(self, recovery: ParseRecovery | None = None) -> None:
        super().__init__("source syntax unavailable")
        self.recovery = recovery


@dataclass(frozen=True)
class ParseRecovery:
    """Where an accepted error-recovered tree could not be parsed (lines are 1-based)."""

    regions: tuple[tuple[int, int], ...] = ()
    unparsed_bytes: int = 0  # Weighted: each region counts at least TOLERATED_REGION_MIN_BYTES.

    @property
    def recovered(self) -> bool:
        return bool(self.regions)

    @property
    def first_line(self) -> int | None:
        return self.regions[0][0] if self.regions else None

    def overlaps(self, start_line: int, end_line: int) -> bool:
        return any(start <= end_line and start_line <= end for start, end in self.regions)


CLEAN = ParseRecovery()


def parse_deadline_seconds(size: int) -> int:
    """Base deadline plus one second per whole 256 KiB, capped."""
    chunks = max(size, 0) // _PARSE_TIMEOUT_CHUNK_BYTES
    return min(
        _PARSE_TIMEOUT_SECONDS + chunks * _PARSE_TIMEOUT_SECONDS_PER_CHUNK,
        _PARSE_TIMEOUT_MAX_SECONDS,
    )


def _parse(language_id: str, source: bytes, suffix: str) -> Node:
    grammar = "tsx" if language_id == "typescript" and suffix == ".tsx" else language_id
    language = _language(grammar)
    seconds = parse_deadline_seconds(len(source))
    if _SAFE_PROGRESS_CALLBACK:
        parser = Parser(language)
        deadline = monotonic() + seconds

        def read_chunk(offset: int, point: object) -> bytes:
            return source[offset : offset + 8192]

        def should_stop(offset: int, has_error: bool) -> bool:
            return monotonic() > deadline

        tree = parser.parse(read_chunk, progress_callback=should_stop)
    else:
        # v0.25.2 builds callback arguments with C format "p", added in Python
        # 3.14, then dereferences NULL on older versions. Keep the native deadline
        # through its supported legacy API instead of entering that callback.
        # Upstream: tree-sitter/py-tree-sitter v0.25.2, binding/parser.c.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            parser = Parser(language, timeout_micros=seconds * 1_000_000)
        tree = parser.parse(source)
    if tree is None:  # Only cancellation by the deadline returns no tree.
        raise ParseDeadlineExceeded(seconds)
    return tree.root_node


def error_recovery(root: Node) -> ParseRecovery:
    """Locate outermost ERROR/MISSING nodes, descending only into erroneous subtrees."""
    if not root.has_error:
        return CLEAN
    nodes: list[Node] = []
    pending = [root]
    while pending:
        node = pending.pop()
        if node.type == "ERROR" or node.is_missing:
            nodes.append(node)
        elif node.has_error:
            pending.extend(reversed(node.children))
    nodes.sort(key=lambda item: item.start_byte)
    regions = tuple((node.start_point.row + 1, node.end_point.row + 1) for node in nodes)
    weight = sum(max(node.end_byte - node.start_byte, TOLERATED_REGION_MIN_BYTES) for node in nodes)
    return ParseRecovery(regions, weight)


def tolerable(recovery: ParseRecovery, size: int) -> bool:
    return (
        len(recovery.regions) <= TOLERATED_UNPARSED_REGIONS
        and recovery.unparsed_bytes < TOLERATED_UNPARSED_FRACTION * size
    )


def parse_source_tolerant(
    language_id: str, source: bytes, suffix: str = ""
) -> tuple[Node, ParseRecovery]:
    """Accept an error-recovered tree only when its unparsed regions are small and few."""
    root = _parse(language_id, source, suffix)
    recovery = error_recovery(root)
    if root.has_error and not (recovery.recovered and tolerable(recovery, len(source))):
        raise SourceSyntaxUnavailable(recovery if recovery.recovered else None)
    return root, recovery


def parse_source(language_id: str, source: bytes, suffix: str = "") -> Node:
    """Reject error-recovered trees instead of treating malformed files as measured."""
    root = _parse(language_id, source, suffix)
    if root.has_error:
        raise SourceSyntaxUnavailable()
    return root


def walk(root: Node) -> Iterator[Node]:
    """Iterative traversal avoids Python recursion failures on deeply nested syntax."""
    pending = [root]
    while pending:
        node = pending.pop()
        yield node
        pending.extend(reversed(node.named_children))


def text(node: Node, source: bytes) -> str:
    """Internal matching only; returned source must never enter report evidence."""
    return source[node.start_byte : node.end_byte].decode("utf-8")


def measure(
    root: Node,
    source: bytes,
    *,
    function_types: frozenset[str],
    decision_types: frozenset[str],
    nesting_types: frozenset[str],
    boolean_types: frozenset[str],
    case_types: frozenset[str] = frozenset(),
) -> list[FunctionMetric]:
    """Measure the shared syntax profile with isolated nested callable scopes."""
    values: list[FunctionMetric] = []
    class_types = {
        "class_declaration",
        "class",
        "class_definition",
        "interface_declaration",
        "record_declaration",
        "enum_declaration",
        "annotation_type_declaration",
        "struct_declaration",
        "class_body",
        "class_specifier",
        "struct_specifier",
        "union_specifier",
        "impl_item",
        "trait_item",
        "struct_item",
        "enum_item",
    }
    for function in walk(root):
        if function.type not in function_types:
            continue
        if function.has_error:  # Error-recovered syntax inside: measured nowhere.
            continue
        body = function.child_by_field_name("body")
        if body is None:  # Abstract signatures and declarations have no executable body.
            continue
        decisions, nesting = 1, 0
        pending = [(body, 0)]
        while pending:
            node, depth = pending.pop()
            if node.type in {"when_clause", "guard"}:
                continue
            if node.type in function_types or node.type in class_types:
                continue
            if node.type in decision_types:
                decisions += 1
            if node.type in boolean_types:
                operator = node.child_by_field_name("operator")
                operators = (
                    [text(operator, source)]
                    if operator is not None
                    else [text(child, source) for child in node.children if not child.is_named]
                )
                decisions += sum(op in {"&&", "||", "and", "or"} for op in operators)
            # An explicit default label contributes no decision.
            if node.type in case_types and not any(
                child.type == "default"
                or (
                    child.type == "discard"
                    and not any(c.type == "when_clause" for c in node.children)
                )
                for child in node.children
            ):
                decisions += 1
            if node.type in nesting_types:
                parent = node.parent
                # Else-if chains have the same control nesting as their initial if.
                is_else_if = (
                    node.type == "if_statement"
                    and parent is not None
                    and (
                        parent.type in {"else_clause", "else"}
                        or (
                            parent.type == "if_statement"
                            and parent.child_by_field_name("alternative") == node
                        )
                    )
                )
                if not is_else_if:
                    depth += 1
                nesting = max(nesting, depth)
            pending.extend((child, depth) for child in reversed(node.named_children))
        values.append(
            FunctionMetric(
                function.start_point.row + 1, function.end_point.row + 1, decisions, nesting
            )
        )
    return sorted(values, key=lambda item: (item.line, item.end_line))
