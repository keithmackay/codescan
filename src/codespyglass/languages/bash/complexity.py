"""Bash/POSIX-shell named-function syntax metrics without running a shell."""

from tree_sitter import Node

from codespyglass.languages.base import FunctionMetric
from codespyglass.languages.treesitter import text, walk

DECISIONS = frozenset(
    {
        "if_statement",
        "elif_clause",
        "for_statement",
        "c_style_for_statement",
        "while_statement",
        "ternary_expression",
    }
)


def measure_functions(root: Node, source: bytes) -> list[FunctionMetric]:
    values = []
    for function in walk(root):
        if function.type != "function_definition":
            continue
        body = function.child_by_field_name("body")
        if body is None:
            continue
        decisions, nesting = 1, 0
        pending = [(body, 0)]
        while pending:
            node, depth = pending.pop()
            if node.type == "function_definition":
                continue
            if node.type in DECISIONS:
                decisions += 1
            if node.type in {"list", "binary_expression"}:
                decisions += sum(
                    text(child, source) in {"&&", "||"}
                    for child in node.children
                    if not child.is_named
                )
            if node.type == "case_item":
                patterns = [
                    child for child in node.children if child.type in {"word", "extglob_pattern"}
                ]
                if not (len(patterns) == 1 and text(patterns[0], source) == "*"):
                    decisions += 1
            if node.type in (DECISIONS - {"elif_clause"}) | {"case_statement"}:
                depth += 1
                nesting = max(nesting, depth)
            pending.extend((child, depth) for child in reversed(node.named_children))
        values.append(
            FunctionMetric(
                function.start_point.row + 1, function.end_point.row + 1, decisions, nesting
            )
        )
    return sorted(values, key=lambda value: (value.line, value.end_line))
