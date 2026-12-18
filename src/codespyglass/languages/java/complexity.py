"""Java callable metrics under the shared syntax-decision profile."""

from tree_sitter import Node

from codespyglass.languages.base import FunctionMetric
from codespyglass.languages.treesitter import measure

FUNCTION_TYPES = frozenset(
    {
        "method_declaration",
        "constructor_declaration",
        "compact_constructor_declaration",
        "lambda_expression",
    }
)


def measure_functions(root: Node, source: bytes) -> list[FunctionMetric]:
    return measure(
        root,
        source,
        function_types=FUNCTION_TYPES,
        decision_types=frozenset(
            {
                "if_statement",
                "for_statement",
                "enhanced_for_statement",
                "while_statement",
                "do_statement",
                "catch_clause",
                "ternary_expression",
            }
        ),
        nesting_types=frozenset(
            {
                "if_statement",
                "for_statement",
                "enhanced_for_statement",
                "while_statement",
                "do_statement",
                "catch_clause",
                "ternary_expression",
                "switch_expression",
            }
        ),
        boolean_types=frozenset({"binary_expression"}),
        case_types=frozenset({"switch_label"}),
    )
