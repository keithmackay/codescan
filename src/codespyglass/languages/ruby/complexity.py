"""Ruby callable syntax decisions, with independent block/lambda scopes."""

from tree_sitter import Node

from codespyglass.languages.base import FunctionMetric
from codespyglass.languages.treesitter import text, walk

FUNCTION_TYPES = frozenset({"method", "singleton_method", "lambda", "block", "do_block"})
DECISIONS = frozenset(
    {
        "if",
        "elsif",
        "unless",
        "if_modifier",
        "unless_modifier",
        "for",
        "while",
        "until",
        "while_modifier",
        "until_modifier",
        "rescue",
        "rescue_modifier",
        "conditional",
    }
)
NESTING = (DECISIONS - {"elsif"}) | {"case", "case_match"}


def measure_functions(root: Node, source: bytes) -> list[FunctionMetric]:
    values = []
    for function in walk(root):
        if function.type not in FUNCTION_TYPES:
            continue
        if (
            function.type in {"block", "do_block"}
            and function.parent is not None
            and function.parent.type == "lambda"
        ):
            continue
        body = function.child_by_field_name("body")
        if body is None:
            continue
        decisions, nesting = 1, 0
        pending = [(body, 0)]
        while pending:
            node, depth = pending.pop()
            if node != body and node.type in FUNCTION_TYPES | {
                "class",
                "singleton_class",
                "module",
            }:
                continue
            if node.type in {"if_guard", "unless_guard"}:
                continue
            if node.type in DECISIONS or node.type == "when":
                decisions += 1
            if node.type == "in_clause":
                pattern = node.child_by_field_name("pattern")
                if pattern is not None and (
                    pattern.type != "identifier" or node.child_by_field_name("guard") is not None
                ):
                    decisions += 1
            if node.type == "binary":
                operator = node.child_by_field_name("operator")
                if operator is not None and text(operator, source) in {"&&", "||", "and", "or"}:
                    decisions += 1
            if node.type in NESTING:
                depth += 1
                nesting = max(nesting, depth)
            pending.extend((child, depth) for child in reversed(node.named_children))
        values.append(
            FunctionMetric(
                function.start_point.row + 1, function.end_point.row + 1, decisions, nesting
            )
        )
    return sorted(values, key=lambda value: (value.line, value.end_line))
