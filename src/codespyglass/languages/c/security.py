"""Concrete C library-call review candidates, without buffer or taint inference."""

from tree_sitter import Node

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.treesitter import text, walk

_STRING_REFERENCE = "https://cmu-sei.github.io/secure-coding-standards/sei-cert-c-coding-standard/rules/characters-and-strings-str/str31-c/"
_SHELL_REFERENCE = "https://cmu-sei.github.io/secure-coding-standards/sei-cert-c-coding-standard/rules/environment-env/env33-c/"


def rules_for(prefix: str, language: str) -> tuple[SecurityRule, ...]:
    """C++ shares these C-library API shapes while keeping its own rule IDs."""
    return (
        SecurityRule(
            id=f"SEC-{prefix}-GETS-001",
            title=f"{language} unbounded gets input API candidate",
            summary="A concrete gets() call is present in parsed syntax.",
            reference=_STRING_REFERENCE,
            limitation="The standard-library gets function was removed from C11; a parsed call does not establish binding, compilation, reachability, input provenance or a buffer overwrite. Shadowing, macros and custom wrappers are unresolved.",
        ),
        SecurityRule(
            id=f"SEC-{prefix}-STRCPY-001",
            title=f"{language} unbounded string-copy API candidate",
            summary="A concrete strcpy() or strcat() call is present in parsed syntax.",
            reference=_STRING_REFERENCE,
            limitation="The analyzer does not resolve buffer lengths, allocation, string size, runtime binding or exploitability. Correctly sized destinations are legitimate; this is a manual buffer-bounds review prompt only.",
        ),
        SecurityRule(
            id=f"SEC-{prefix}-SYSTEM-001",
            title=f"{language} command-processor API candidate",
            summary="A concrete system() call with a non-null literal argument shape is present.",
            reference=_SHELL_REFERENCE,
            limitation="No command construction, input trust, environment, reachability or injection is established. Literal null probes (0, NULL and nullptr) are excluded; computed null values, shadowing and macros are unresolved.",
        ),
    )


RULES = rules_for("C", "C")


def signals_for(root: Node, source: bytes, prefix: str, cpp: bool = False) -> list[SecuritySignal]:
    signals = []
    names = {"gets": "GETS", "strcpy": "STRCPY", "strcat": "STRCPY", "system": "SYSTEM"}
    for node in walk(root):
        if node.type != "call_expression":
            continue
        function = node.child_by_field_name("function")
        if function is None or function.type not in {"identifier", "qualified_identifier"}:
            continue
        name = "".join(text(function, source).split())
        if cpp:
            name = name.removeprefix("::").removeprefix("std::")
        elif function.type != "identifier":
            continue
        rule = names.get(name)
        if rule is None:
            continue
        arguments = node.child_by_field_name("arguments")
        if rule == "SYSTEM" and arguments is not None and arguments.named_children:
            first = arguments.named_children[0]
            if text(first, source) in {"0", "NULL", "nullptr"}:
                continue
        signals.append(SecuritySignal(f"SEC-{prefix}-{rule}-001", node.start_point.row + 1))
    return signals


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    return signals_for(root, source, "C")
