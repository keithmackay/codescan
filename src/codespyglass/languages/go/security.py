"""Go package-bound syntax rules; runtime aliases, dataflow and types unresolved."""

from tree_sitter import Node

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.treesitter import text, walk

RULES = (
    SecurityRule(
        id="SEC-GO-HASH-WEAK-001",
        title="Go MD5/SHA-1 digest API candidate",
        summary="A package-bound crypto/md5 or crypto/sha1 New/Sum call is present.",
        reference="https://pkg.go.dev/crypto/md5",
        limitation="These algorithms can be legitimate non-security checksums. The syntax rule does not infer purpose, runtime binding, reachability or exploitability. Static named import aliases are recognized; dot imports and shadowing/reassignment are unresolved.",
    ),
    SecurityRule(
        id="SEC-GO-SHELL-001",
        title="Go explicit command-shell invocation candidate",
        summary="An os/exec Command or CommandContext call explicitly selects sh/bash with -c.",
        reference="https://pkg.go.dev/os/exec",
        limitation="os/exec normally avoids a shell; this rule only recognizes a literal sh/bash executable and literal -c. No command data or input trust is analyzed. Other shells, computed arguments, wrappers and runtime shadowing are outside coverage.",
    ),
)


def _literal(node: Node, source: bytes) -> str | None:
    if node.type not in {"interpreted_string_literal", "raw_string_literal"}:
        return None
    value = text(node, source)
    if len(value) < 2 or "\\" in value:
        return None
    return value[1:-1]


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    imports: dict[str, str] = {}
    for node in walk(root):
        if node.type != "import_spec":
            continue
        path = node.child_by_field_name("path")
        if path is None:
            continue
        module = _literal(path, source)
        if module not in {"crypto/md5", "crypto/sha1", "os/exec"}:
            continue
        alias = node.child_by_field_name("name")
        name = text(alias, source) if alias is not None else module.rsplit("/", 1)[-1]
        if name not in {".", "_"}:
            imports[name] = module
    signals = []
    for node in walk(root):
        if node.type != "call_expression":
            continue
        function = node.child_by_field_name("function")
        if function is None or function.type != "selector_expression":
            continue
        operand = function.child_by_field_name("operand")
        field = function.child_by_field_name("field")
        if operand is None or operand.type != "identifier" or field is None:
            continue
        module = imports.get(text(operand, source))
        method = text(field, source)
        rule_id = None
        if module in {"crypto/md5", "crypto/sha1"} and method in {"New", "Sum"}:
            rule_id = "SEC-GO-HASH-WEAK-001"
        elif module == "os/exec" and method in {"Command", "CommandContext"}:
            arguments = node.child_by_field_name("arguments")
            args = arguments.named_children if arguments is not None else []
            offset = 1 if method == "CommandContext" else 0
            if (
                len(args) >= offset + 2
                and _literal(args[offset], source)
                in {"sh", "bash", "/bin/sh", "/bin/bash", "/usr/bin/sh", "/usr/bin/bash"}
                and _literal(args[offset + 1], source) == "-c"
            ):
                rule_id = "SEC-GO-SHELL-001"
        if rule_id:
            signals.append(SecuritySignal(rule_id, node.start_point.row + 1))
    return signals
