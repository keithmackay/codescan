"""Narrow Ruby dynamic evaluation call shapes, without resolving runtime binding."""

from tree_sitter import Node

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.treesitter import text, walk

RULES = (
    SecurityRule(
        "SEC-RUBY-EVAL-001",
        "Ruby dynamic evaluation API candidate",
        "A direct eval, Kernel.eval, instance_eval or class_eval call was parsed.",
        "https://docs.ruby-lang.org/en/master/Kernel.html#method-i-eval",
        "Syntax-only matching; names may be shadowed and input trust, reachability and block-vs-string behavior are unresolved.",
    ),
)


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    signals = []
    for node in walk(root):
        if node.type != "call":
            continue
        method = node.child_by_field_name("method")
        receiver = node.child_by_field_name("receiver")
        arguments = node.child_by_field_name("arguments")
        if method is None or arguments is None:
            continue
        name = text(method, source)
        matched = name == "eval" and (receiver is None or text(receiver, source) == "Kernel")
        matched = matched or name in {"instance_eval", "class_eval", "module_eval"}
        if matched:
            signals.append(SecuritySignal(RULES[0].id, node.start_point.row + 1))
    return sorted(signals, key=lambda value: (value.line, value.rule_id))
