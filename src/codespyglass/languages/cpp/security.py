"""C++ namespaced C-library call candidates, separately identified from C."""

from tree_sitter import Node

from codespyglass.languages.base import SecuritySignal
from codespyglass.languages.c.security import rules_for, signals_for

RULES = rules_for("CPP", "C++")


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    return signals_for(root, source, "CPP", cpp=True)
