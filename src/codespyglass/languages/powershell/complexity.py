"""PowerShell named callable/script-block syntax metrics, never executed."""

from tree_sitter import Node

from codespyglass.languages.base import FunctionMetric
from codespyglass.languages.treesitter import text, walk

FUNCTION_TYPES = frozenset(
    {"function_statement", "class_method_definition", "script_block_expression"}
)
DECISIONS = frozenset(
    {
        "if_statement",
        "elseif_clause",
        "for_statement",
        "foreach_statement",
        "while_statement",
        "do_statement",
        "catch_clause",
    }
)


def measure_functions(root: Node, source: bytes) -> list[FunctionMetric]:
    values = []
    for function in walk(root):
        if function.type not in FUNCTION_TYPES:
            continue
        body = next(
            (
                child
                for child in function.named_children
                if child.type in {"script_block", "statement_block"}
            ),
            None,
        )
        if body is None:
            continue
        decisions, nesting = 1, 0
        pending = [(body, 0)]
        while pending:
            node, depth = pending.pop()
            if node.type in FUNCTION_TYPES | {"class_statement"}:
                continue
            if node.type in DECISIONS:
                decisions += 1
            if node.type in {"logical_expression", "pipeline_chain"}:
                decisions += sum(
                    text(child, source).casefold() in {"-and", "-or", "&&", "||"}
                    for child in node.children
                    if not child.is_named
                )
            if node.type == "switch_clause":
                condition = next(
                    (
                        child
                        for child in node.named_children
                        if child.type == "switch_clause_condition"
                    ),
                    None,
                )
                if condition is not None and text(condition, source).casefold() != "default":
                    decisions += 1
            if node.type in (DECISIONS - {"elseif_clause"}) | {"switch_statement"}:
                depth += 1
                nesting = max(nesting, depth)
            pending.extend((child, depth) for child in reversed(node.named_children))
        values.append(
            FunctionMetric(
                function.start_point.row + 1, function.end_point.row + 1, decisions, nesting
            )
        )
    return sorted(values, key=lambda value: (value.line, value.end_line))
