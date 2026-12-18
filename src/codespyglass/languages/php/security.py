"""Narrow PHP syntax-only API candidates; no flow analysis or target execution."""

from tree_sitter import Node

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.treesitter import text, walk

RULES = (
    SecurityRule(
        id="SEC-PHP-DYNAMIC-EXEC-001",
        title="PHP dynamic code execution construct detected",
        summary="An eval() construct was detected in PHP source.",
        reference="https://www.php.net/manual/en/function.eval.php",
        limitation=(
            "Syntax only; input trust, validation, reachability, and exploitability are not assessed."
        ),
    ),
    SecurityRule(
        id="SEC-PHP-UNSERIALIZE-001",
        title="PHP deserialization API candidate detected",
        summary="An unqualified or explicitly global unserialize() call was detected.",
        reference="https://www.php.net/manual/en/function.unserialize.php",
        limitation=(
            "Syntax only; namespace fallback, user-defined functions, imported function aliases, "
            "input trust, reachability, and exploitability are not resolved. "
            "allowed_classes options do not establish that untrusted input is safe."
        ),
    ),
    SecurityRule(
        id="SEC-PHP-SHELL-EXEC-001",
        title="PHP shell execution API or operator detected",
        summary="A shell_exec() call candidate or backtick execution expression was detected.",
        reference="https://www.php.net/manual/en/language.operators.execution.php",
        limitation=(
            "Syntax only; namespace fallback, user-defined functions, aliases, command "
            "construction, input trust, reachability, and exploitability are not resolved. "
            "Other process APIs are outside this rule."
        ),
    ),
)


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    """Match AST call targets rather than strings, comments, members, or dynamic calls."""
    signals: list[SecuritySignal] = []
    for node in walk(root):
        rule_id: str | None = None
        if node.type == "shell_command_expression":
            rule_id = "SEC-PHP-SHELL-EXEC-001"
        elif node.type == "function_call_expression":
            function = node.child_by_field_name("function")
            arguments = node.child_by_field_name("arguments")
            if function is None or arguments is None:
                continue
            # PHP 8.1's foo(...) creates a callable; it does not invoke foo.
            if any(child.type == "variadic_placeholder" for child in arguments.named_children):
                continue
            if function.type not in {"name", "qualified_name"}:
                continue
            target = text(function, source).lower()
            if target == "eval" and function.type == "name":
                rule_id = "SEC-PHP-DYNAMIC-EXEC-001"
            elif target in {"unserialize", "\\unserialize"}:
                rule_id = "SEC-PHP-UNSERIALIZE-001"
            elif target in {"shell_exec", "\\shell_exec"}:
                rule_id = "SEC-PHP-SHELL-EXEC-001"
        if rule_id is not None:
            signals.append(SecuritySignal(rule_id=rule_id, line=node.start_point.row + 1))
    return signals
