"""JavaScript syntax metrics using the shared cross-language profile."""

from tree_sitter import Node

from codespyglass.languages.base import FunctionMetric
from codespyglass.languages.treesitter import measure

FUNCTION_TYPES = frozenset(
    {
        "function_declaration",
        "generator_function_declaration",
        "function_expression",
        "generator_function",
        "arrow_function",
        "method_definition",
    }
)
DECISION_TYPES = frozenset(
    {
        "if_statement",
        "for_statement",
        "for_in_statement",
        "while_statement",
        "do_statement",
        "catch_clause",
        "ternary_expression",
    }
)


def measure_functions(root: Node, source: bytes) -> list[FunctionMetric]:
    return measure(
        root,
        source,
        function_types=FUNCTION_TYPES,
        decision_types=DECISION_TYPES,
        nesting_types=DECISION_TYPES | {"switch_statement"},
        boolean_types=frozenset({"binary_expression"}),
        case_types=frozenset({"switch_case"}),
    )
