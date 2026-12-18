"""Scala 2/3 syntax decisions for parsed method and lambda bodies."""

from tree_sitter import Node

from codespyglass.languages.base import FunctionMetric
from codespyglass.languages.treesitter import text, walk

FUNCTION_TYPES = frozenset({"function_definition", "lambda_expression"})
DECISIONS = frozenset(
    {"if_expression", "for_expression", "while_expression", "do_while_expression"}
)


def measure_functions(root: Node, source: bytes) -> list[FunctionMetric]:
    values = []
    for function in walk(root):
        if function.type not in FUNCTION_TYPES:
            continue
        body = function.child_by_field_name("body")
        if body is None and function.type == "lambda_expression":
            body = function.named_children[-1] if function.named_children else None
        if body is None:
            continue
        decisions, nesting = 1, 0
        pending = [(body, 0)]
        while pending:
            node, depth = pending.pop()
            if node.type in FUNCTION_TYPES | {
                "class_definition",
                "object_definition",
                "trait_definition",
                "enum_definition",
            }:
                continue
            if node.type == "guard":
                continue
            if node.type in DECISIONS:
                decisions += 1
            if node.type == "case_clause":
                pattern = node.child_by_field_name("pattern")
                guarded = any(child.type == "guard" for child in node.named_children)
                is_catch = (
                    node.parent is not None
                    and node.parent.parent is not None
                    and node.parent.parent.type == "catch_clause"
                )
                if pattern is not None and (is_catch or pattern.type != "wildcard" or guarded):
                    decisions += 1
            if node.type == "infix_expression":
                operator = node.child_by_field_name("operator")
                if operator is not None and text(operator, source) in {"&&", "||"}:
                    decisions += 1
            if node.type in DECISIONS | {"match_expression", "catch_clause"}:
                parent = node.parent
                is_elif = (
                    node.type == "if_expression"
                    and parent is not None
                    and parent.type == "if_expression"
                    and parent.child_by_field_name("alternative") == node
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
