"""Narrow JavaScript API candidates; no taint or runtime analysis."""

from tree_sitter import Node

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.treesitter import text, walk

_MODULES = frozenset({"child_process", "node:child_process"})
_SHELL_APIS = frozenset({"exec", "execSync"})


def rules(prefix: str) -> tuple[SecurityRule, ...]:
    language = "TypeScript" if prefix == "TS" else "JavaScript"
    return (
        SecurityRule(
            id=f"SEC-{prefix}-EVAL-001",
            title=f"{language} eval API candidate",
            summary="A direct call using the built-in name eval was detected.",
            reference="https://tc39.es/ecma262/multipage/global-object.html#sec-eval-x",
            limitation="Syntax only; shadowing, input trust, reachability, and exploitability are not established. Indirect, aliased, and property-based eval calls are unsupported.",
        ),
        SecurityRule(
            id=f"SEC-{prefix}-FUNCTION-001",
            title=f"{language} Function constructor candidate",
            summary="A call or construction using the built-in name Function was detected.",
            reference="https://tc39.es/ecma262/multipage/fundamental-objects.html#sec-function-constructor",
            limitation="Syntax only; shadowing, input trust, reachability, and exploitability are not established. Aliases and property-based constructor access are unsupported.",
        ),
        SecurityRule(
            id=f"SEC-{prefix}-SHELL-001",
            title="Node.js shell execution API candidate",
            summary="An exec or execSync call bound by a static child_process import or require was detected.",
            reference="https://nodejs.org/api/child_process.html#child_processexeccommand-options-callback",
            limitation="Static module bindings only; scope shadowing, reassignment, input provenance, command construction, reachability, and exploitability are not resolved. Dynamic imports, re-exports, computed properties, spawn options, and aliases assigned after import are unsupported.",
        ),
    )


RULES = rules("JS")


def _literal(node: Node | None, source: bytes) -> str | None:
    if node is None or node.type != "string":
        return None
    value = text(node, source)
    # Escaped module names are outside the static binding profile.
    if len(value) < 2 or "\\" in value:
        return None
    return value[1:-1]


def _require_module(node: Node | None, source: bytes) -> bool:
    if node is None or node.type != "call_expression":
        return False
    function = node.child_by_field_name("function")
    arguments = node.child_by_field_name("arguments")
    return (
        function is not None
        and function.type == "identifier"
        and text(function, source) == "require"
        and arguments is not None
        and len(arguments.named_children) == 1
        and _literal(arguments.named_children[0], source) in _MODULES
    )


def _bindings(root: Node, source: bytes) -> tuple[set[str], set[str]]:
    namespaces: set[str] = set()
    functions: set[str] = set()
    for node in walk(root):
        if node.type == "import_statement":
            if _literal(node.child_by_field_name("source"), source) not in _MODULES:
                continue
            for clause in node.named_children:
                if clause.type != "import_clause":
                    continue
                for binding in clause.named_children:
                    if binding.type == "identifier":
                        namespaces.add(text(binding, source))
                    elif binding.type == "namespace_import":
                        for child in binding.named_children:
                            if child.type == "identifier":
                                namespaces.add(text(child, source))
                    elif binding.type == "named_imports":
                        for item in binding.named_children:
                            name = item.child_by_field_name("name")
                            alias = item.child_by_field_name("alias")
                            if name is not None and text(name, source) in _SHELL_APIS:
                                functions.add(text(alias or name, source))
        elif node.type == "variable_declarator" and _require_module(
            node.child_by_field_name("value"), source
        ):
            name = node.child_by_field_name("name")
            if name is None:
                continue
            if name.type == "identifier":
                namespaces.add(text(name, source))
            elif name.type == "object_pattern":
                for item in name.named_children:
                    if item.type == "shorthand_property_identifier_pattern":
                        if text(item, source) in _SHELL_APIS:
                            functions.add(text(item, source))
                    elif item.type == "pair_pattern":
                        key = item.child_by_field_name("key")
                        value = item.child_by_field_name("value")
                        if (
                            key is not None
                            and text(key, source) in _SHELL_APIS
                            and value is not None
                            and value.type == "identifier"
                        ):
                            functions.add(text(value, source))
    return namespaces, functions


def signals(root: Node, source: bytes, prefix: str) -> list[SecuritySignal]:
    namespaces, functions = _bindings(root, source)
    found: list[SecuritySignal] = []
    for node in walk(root):
        if node.type not in {"call_expression", "new_expression"}:
            continue
        target = node.child_by_field_name(
            "constructor" if node.type == "new_expression" else "function"
        )
        if target is None:
            continue
        rule: str | None = None
        if target.type == "identifier":
            name = text(target, source)
            if node.type == "call_expression" and name == "eval":
                rule = "EVAL"
            elif name == "Function":
                rule = "FUNCTION"
            elif node.type == "call_expression" and name in functions:
                rule = "SHELL"
        elif node.type == "call_expression" and target.type == "member_expression":
            namespace = target.child_by_field_name("object")
            property_node = target.child_by_field_name("property")
            if (
                namespace is not None
                and namespace.type == "identifier"
                and text(namespace, source) in namespaces
                and property_node is not None
                and property_node.type == "property_identifier"
                and text(property_node, source) in _SHELL_APIS
            ):
                rule = "SHELL"
        if rule is not None:
            found.append(
                SecuritySignal(rule_id=f"SEC-{prefix}-{rule}-001", line=node.start_point.row + 1)
            )
    return found


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    return signals(root, source, "JS")
