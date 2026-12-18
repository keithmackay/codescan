"""Kotlin JVM digest-constructor syntax candidates; no type/dataflow inference."""

from tree_sitter import Node

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.treesitter import text, walk

RULES = (
    SecurityRule(
        "SEC-KOTLIN-HASH-WEAK-001",
        "Legacy MD5 or SHA-1 digest API candidate",
        "A literal MD5 or SHA-1 MessageDigest.getInstance call was parsed.",
        "https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/security/MessageDigest.html",
        "Only direct short/qualified Java MessageDigest syntax with a literal first argument is checked. Type imports, aliases, shadowing, runtime binding and security purpose are unresolved; non-security checksums can be legitimate.",
    ),
)


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    signals = []
    for node in walk(root):
        if node.type != "call_expression":
            continue
        function = node.named_children[0] if node.named_children else None
        arguments = next(
            (child for child in node.named_children if child.type == "value_arguments"), None
        )
        if function is None or arguments is None or not arguments.named_children:
            continue
        if text(function, source) not in {
            "MessageDigest.getInstance",
            "java.security.MessageDigest.getInstance",
        }:
            continue
        first = (
            arguments.named_children[0].named_children[-1]
            if arguments.named_children[0].named_children
            else None
        )
        if first is None:
            continue
        if text(first, source).casefold() in {'"md5"', '"sha1"', '"sha-1"'}:
            signals.append(SecuritySignal(RULES[0].id, node.start_point.row + 1))
    return sorted(signals, key=lambda value: (value.line, value.rule_id))
