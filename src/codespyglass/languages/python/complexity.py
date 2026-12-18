"""Shared syntax-decision metrics for Python, separate from legacy AST metrics."""

from __future__ import annotations

import ast

from codespyglass.languages.base import FunctionMetric

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_BOUNDARIES = (*_FUNCTIONS, ast.ClassDef)
_DECISIONS = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp)
_NESTING = (*_DECISIONS, ast.Match)


def measure_functions(root: ast.AST, source: bytes) -> list[FunctionMetric]:
    values: list[FunctionMetric] = []
    for function in ast.walk(root):
        if not isinstance(function, _FUNCTIONS):
            continue
        body = [function.body] if isinstance(function, ast.Lambda) else function.body
        pending: list[tuple[ast.AST, int, bool]] = [(node, 0, False) for node in body]
        decisions, nesting = 1, 0
        while pending:
            node, depth, is_elif = pending.pop()
            if isinstance(
                node, (*_BOUNDARIES, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
            ):
                continue
            if isinstance(node, _DECISIONS):
                decisions += 1
            if isinstance(node, ast.BoolOp):
                decisions += len(node.values) - 1
            if isinstance(node, ast.Match):
                decisions += sum(
                    case.guard is not None
                    or not (isinstance(case.pattern, ast.MatchAs) and case.pattern.pattern is None)
                    for case in node.cases
                )
            if isinstance(node, _NESTING) and not is_elif:
                depth += 1
                nesting = max(nesting, depth)
            for child in ast.iter_child_nodes(node):
                if isinstance(node, ast.match_case) and child == node.guard:
                    continue
                pending.append(
                    (
                        child,
                        depth,
                        isinstance(node, ast.If)
                        and child in node.orelse
                        and isinstance(child, ast.If),
                    )
                )
        values.append(
            FunctionMetric(
                function.lineno, function.end_lineno or function.lineno, decisions, nesting
            )
        )
    return sorted(values, key=lambda item: (item.line, item.end_line))
