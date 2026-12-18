"""Direct shell eval builtin-name candidates; source is never evaluated."""

from tree_sitter import Node

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.treesitter import text, walk

RULES = (
    SecurityRule(
        "SEC-BASH-EVAL-001",
        "Shell eval command candidate",
        "A direct command named eval was parsed.",
        "https://www.gnu.org/software/bash/manual/html_node/Bourne-Shell-Builtins.html",
        "The command may be shadowed and expansion, input trust, reachability or injection are not established. Dynamic command names and wrappers are unsupported.",
    ),
)


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    signals = []
    for node in walk(root):
        if node.type != "command":
            continue
        name = node.child_by_field_name("name")
        if name is not None and text(name, source) == "eval":
            signals.append(SecuritySignal(RULES[0].id, node.start_point.row + 1))
    return sorted(signals, key=lambda value: (value.line, value.rule_id))
