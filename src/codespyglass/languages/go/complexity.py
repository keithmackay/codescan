"""Go functions, methods and function-literal syntax metrics."""

from tree_sitter import Node

from codespyglass.languages.base import FunctionMetric
from codespyglass.languages.treesitter import measure

FUNCTION_TYPES = frozenset({"function_declaration", "method_declaration", "func_literal"})
_DECISIONS = frozenset({"if_statement", "for_statement"})


def measure_functions(root: Node, source: bytes) -> list[FunctionMetric]:
    return measure(
        root,
        source,
        function_types=FUNCTION_TYPES,
        decision_types=_DECISIONS,
        nesting_types=_DECISIONS | {"expression_switch_statement", "type_switch_statement"},
        boolean_types=frozenset({"binary_expression"}),
        case_types=frozenset({"expression_case", "type_case"}),
    )
