"""TypeScript syntax security candidates with separate language attribution."""

from tree_sitter import Node

from codespyglass.languages.base import SecuritySignal
from codespyglass.languages.javascript.security import rules, signals

RULES = rules("TS")


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    return signals(root, source, "TS")
