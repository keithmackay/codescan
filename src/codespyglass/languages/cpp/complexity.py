"""C++ function/lambda syntax decisions under the shared callable profile."""

from tree_sitter import Node

from codespyglass.languages.base import FunctionMetric
from codespyglass.languages.c.complexity import DECISION_TYPES
from codespyglass.languages.treesitter import measure

FUNCTION_TYPES = frozenset({"function_definition", "lambda_expression"})
_DECISIONS = DECISION_TYPES | {"for_range_loop", "catch_clause"}


def measure_functions(root: Node, source: bytes) -> list[FunctionMetric]:
    return measure(
        root,
        source,
        function_types=FUNCTION_TYPES,
        decision_types=_DECISIONS,
        nesting_types=_DECISIONS | {"switch_statement"},
        boolean_types=frozenset({"binary_expression"}),
        case_types=frozenset({"case_statement"}),
    )
