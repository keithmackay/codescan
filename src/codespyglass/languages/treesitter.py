"""Shared syntax traversal. Grammars are installed with CodeSpyglass, never a target."""

from __future__ import annotations

import sys
import warnings
from collections.abc import Iterator
from functools import cache
from importlib import import_module
from time import monotonic

from tree_sitter import Language, Node, Parser

from codespyglass.languages.base import FunctionMetric

_SAFE_PROGRESS_CALLBACK = sys.version_info >= (3, 14)
_PARSE_TIMEOUT_SECONDS = 2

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


def parse_source(language_id: str, source: bytes, suffix: str = "") -> Node:
    """Reject error-recovered trees instead of treating malformed files as measured."""
    grammar = "tsx" if language_id == "typescript" and suffix == ".tsx" else language_id
    language = _language(grammar)
    if _SAFE_PROGRESS_CALLBACK:
        parser = Parser(language)
        deadline = monotonic() + _PARSE_TIMEOUT_SECONDS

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
            parser = Parser(language, timeout_micros=_PARSE_TIMEOUT_SECONDS * 1_000_000)
        tree = parser.parse(source)
    if tree is None or tree.root_node.has_error:
        raise ValueError("source syntax unavailable")
    return tree.root_node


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
