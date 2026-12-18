"""Direct PowerShell dynamic-evaluation command-name candidates."""

from tree_sitter import Node

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.treesitter import text, walk

RULES = (
    SecurityRule(
        "SEC-POWERSHELL-INVOKE-EXPRESSION-001",
        "PowerShell Invoke-Expression command candidate",
        "A direct Invoke-Expression or iex command was parsed.",
        "https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.utility/invoke-expression",
        "Aliases/functions may be redefined. Syntax does not establish input control, reachability, injection or runtime behavior; dynamic invocation names are unsupported.",
    ),
)


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    signals = []
    for node in walk(root):
        if node.type != "command":
            continue
        name = node.child_by_field_name("command_name")
        if name is not None and text(name, source).casefold() in {
            "invoke-expression",
            "iex",
            "microsoft.powershell.utility\\invoke-expression",
        }:
            signals.append(SecuritySignal(RULES[0].id, node.start_point.row + 1))
    return sorted(signals, key=lambda value: (value.line, value.rule_id))
