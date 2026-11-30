"""TypeScript syntax security candidates with separate language attribution."""

from tree_sitter import Node

from codescan.languages.base import SecuritySignal
from codescan.languages.javascript.security import rules, signals

RULES = rules("TS")


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    return signals(root, source, "TS")
