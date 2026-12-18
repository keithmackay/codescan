"""PHP mapping to CodeSpyglass's shared callable syntax-complexity profile."""

from tree_sitter import Node

from codespyglass.languages.base import FunctionMetric
from codespyglass.languages.treesitter import measure

FUNCTION_TYPES = frozenset(
    {"function_definition", "method_declaration", "anonymous_function", "arrow_function"}
)
DECISION_TYPES = frozenset(
    {
        "if_statement",
        "else_if_clause",
        "for_statement",
        "foreach_statement",
        "while_statement",
        "do_statement",
        "catch_clause",
        "conditional_expression",
    }
)
NESTING_TYPES = frozenset(
    (DECISION_TYPES - {"else_if_clause"}) | {"switch_statement", "match_expression"}
)


def measure_functions(root: Node, source: bytes) -> list[FunctionMetric]:
    """Count nested functions independently; defaults and coalescing add no decision."""
    return measure(
        root,
        source,
        function_types=FUNCTION_TYPES,
        decision_types=DECISION_TYPES,
        nesting_types=NESTING_TYPES,
        boolean_types=frozenset({"binary_expression"}),
        case_types=frozenset({"case_statement", "match_conditional_expression"}),
    )
