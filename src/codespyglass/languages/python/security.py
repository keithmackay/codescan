"""Expose established Python rules through the language-pack contract."""

from __future__ import annotations

import ast

from codespyglass.analyzers.security import _RULES, _call_name, _matches
from codespyglass.languages.base import SecurityRule, SecuritySignal

RULES = tuple(
    SecurityRule(
        data["id"],
        data["title"],
        data["summary"],
        data["source"],
        data["limit"],
        data["severity"],
        data["confidence"],
    )
    for data in _RULES.values()
)
_MODULES = {
    "builtins",
    "hashlib",
    "os",
    "pickle",
    "requests",
    "ssl",
    "subprocess",
    "tempfile",
    "urllib3",
    "yaml",
}


def find_signals(root: ast.AST, source: bytes) -> list[SecuritySignal]:
    modules: dict[str, str] = {}
    imported: dict[str, tuple[str, str]] = {}
    for node in ast.walk(root):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in _MODULES:
                    modules[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module in _MODULES:
            for alias in node.names:
                imported[alias.asname or alias.name] = (node.module, alias.name)
    signals = []
    for node in ast.walk(root):
        if isinstance(node, ast.Call):
            name = _call_name(node, modules, imported)
            for key, data in _RULES.items():
                if _matches(key, node, name, modules, imported):
                    signals.append(SecuritySignal(data["id"], node.lineno))
    return sorted(signals, key=lambda item: (item.line, item.rule_id))
