"""Rust unsafe/foreign-boundary review evidence, not vulnerability detection."""

from tree_sitter import Node

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.treesitter import walk

RULES = (
    SecurityRule(
        id="SEC-RUST-UNSAFE-001",
        title="Rust explicit unsafe boundary review candidate",
        summary="An unsafe block or unsafe function boundary is present.",
        reference="https://doc.rust-lang.org/reference/unsafe-keyword.html",
        limitation="Unsafe syntax creates or discharges safety proof obligations and is often correct and necessary. This is an audit-location candidate, not a defect, vulnerability or unsafe-operation count. Safety comments, invariants, macro expansion and compiler reasoning are not analyzed.",
        severity="low",
        confidence="high",
    ),
    SecurityRule(
        id="SEC-RUST-FFI-001",
        title="Rust external ABI declaration review candidate",
        summary="A foreign external block is present in parsed Rust syntax.",
        reference="https://doc.rust-lang.org/reference/items/external-blocks.html",
        limitation="An external declaration establishes neither invocation nor a vulnerability. ABI correctness, linked library behavior, safety obligations, build configuration and target platform are unresolved; declarations are counted as review boundaries only.",
        severity="low",
        confidence="high",
    ),
)


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    signals = []
    for node in walk(root):
        if node.type == "unsafe_block":
            signals.append(SecuritySignal("SEC-RUST-UNSAFE-001", node.start_point.row + 1))
        elif node.type == "function_item":
            modifiers = next(
                (child for child in node.named_children if child.type == "function_modifiers"), None
            )
            if modifiers is not None and any(
                child.type == "unsafe" for child in modifiers.children
            ):
                signals.append(SecuritySignal("SEC-RUST-UNSAFE-001", node.start_point.row + 1))
        elif node.type == "foreign_mod_item":
            signals.append(SecuritySignal("SEC-RUST-FFI-001", node.start_point.row + 1))
    return sorted(signals, key=lambda value: (value.line, value.rule_id))
