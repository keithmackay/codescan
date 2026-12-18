"""Kotlin callable syntax metrics; declaration signatures have no body."""

from tree_sitter import Node

from codespyglass.languages.base import FunctionMetric
from codespyglass.languages.treesitter import text, walk

FUNCTION_TYPES = frozenset(
    {
        "function_declaration",
        "lambda_literal",
        "anonymous_function",
        "secondary_constructor",
        "getter",
        "setter",
    }
)
DECISIONS = frozenset(
    {"if_expression", "for_statement", "while_statement", "do_while_statement", "catch_block"}
)


def _body(node: Node) -> Node | None:
    if node.type == "lambda_literal":
        return node
    return next(
        (child for child in node.named_children if child.type in {"function_body", "block"}), None
    )


def measure_functions(root: Node, source: bytes) -> list[FunctionMetric]:
    values = []
    for function in walk(root):
        if function.type not in FUNCTION_TYPES:
            continue
        body = _body(function)
        if body is None:
            continue
        decisions, nesting = 1, 0
        pending = [(body, 0)]
        while pending:
            node, depth = pending.pop()
            if node != body and node.type in FUNCTION_TYPES | {
                "class_declaration",
                "object_declaration",
                "object_literal",
            }:
                continue
            if node.type == "when_entry" and not any(
                child.type == "else" for child in node.children
            ):
                decisions += 1
            if node.type in DECISIONS:
                decisions += 1
            if node.type == "binary_expression":
                decisions += sum(
                    text(child, source) in {"&&", "||"}
                    for child in node.children
                    if not child.is_named
                )
            if node.type in DECISIONS | {"when_expression"}:
                parent = node.parent
                is_elif = (
                    node.type == "if_expression"
                    and parent is not None
                    and parent.type == "if_expression"
                    and any(child.type == "else" for child in parent.children)
                    and parent.named_children[-1] == node
                )
                if not is_elif:
                    depth += 1
                nesting = max(nesting, depth)
            pending.extend((child, depth) for child in reversed(node.named_children))
        values.append(
            FunctionMetric(
                function.start_point.row + 1, function.end_point.row + 1, decisions, nesting
            )
        )
    return sorted(values, key=lambda value: (value.line, value.end_line))
