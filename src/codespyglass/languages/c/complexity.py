"""Callable syntax decisions for parsed C definitions."""

from tree_sitter import Node

from codespyglass.languages.base import FunctionMetric
from codespyglass.languages.treesitter import measure

FUNCTION_TYPES = frozenset({"function_definition"})
DECISION_TYPES = frozenset(
    {"if_statement", "for_statement", "while_statement", "do_statement", "conditional_expression"}
)
NESTING_TYPES = DECISION_TYPES | {"switch_statement"}


def measure_functions(root: Node, source: bytes) -> list[FunctionMetric]:
    return measure(
        root,
        source,
        function_types=FUNCTION_TYPES,
        decision_types=DECISION_TYPES,
        nesting_types=NESTING_TYPES,
        boolean_types=frozenset({"binary_expression"}),
        case_types=frozenset({"case_statement"}),
    )
