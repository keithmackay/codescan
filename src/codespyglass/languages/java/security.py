"""Narrow Java API review candidates; no type, data-flow, or reachability claims."""

from tree_sitter import Node

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.treesitter import text, walk

RULES = (
    SecurityRule(
        id="SEC-JAVA-HASH-WEAK-001",
        title="Java weak digest API candidate detected",
        summary="A MessageDigest factory explicitly requests an MD5 or SHA-1 digest.",
        reference="https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/security/MessageDigest.html",
        limitation="Only literal MD5/SHA-1 names on the standard short or fully qualified class name are recognized. Imports, shadowing, aliases, runtime providers, purpose, and exploitability are not resolved.",
    ),
    SecurityRule(
        id="SEC-JAVA-RUNTIME-EXEC-001",
        title="Java Runtime process execution API candidate detected",
        summary="A Runtime.getRuntime().exec() call is present in parsed Java syntax.",
        reference="https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/lang/Runtime.html",
        limitation="This is a process-launch API candidate, not proof of command injection. Command data, shell use, reachability, name shadowing, and runtime types are not analyzed; aliases and ProcessBuilder are outside this rule.",
    ),
    SecurityRule(
        id="SEC-JAVA-OBJECTINPUTSTREAM-001",
        title="Java object deserialization stream construction candidate detected",
        summary="An ObjectInputStream constructor is present in parsed Java syntax.",
        reference="https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/io/ObjectInputStream.html",
        limitation="Construction does not establish a readObject call, untrusted input, missing serialization filters, or exploitability. Only the standard short and fully qualified type names are recognized; imports and shadowing are not resolved.",
    ),
)


def _name(node: Node | None, source: bytes) -> str:
    return "" if node is None else "".join(text(node, source).split())


def _weak_digest(node: Node, source: bytes) -> bool:
    arguments = node.child_by_field_name("arguments")
    if arguments is None or not arguments.named_children:
        return False
    argument = arguments.named_children[0]
    if argument.type != "string_literal":
        return False
    # Escape decoding and expression evaluation are deliberately outside this rule.
    return text(argument, source).upper() in {'"MD5"', '"SHA1"', '"SHA-1"'}


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    signals: list[SecuritySignal] = []
    for node in walk(root):
        rule_id: str | None = None
        if node.type == "object_creation_expression":
            if _name(node.child_by_field_name("type"), source) in {
                "ObjectInputStream",
                "java.io.ObjectInputStream",
            }:
                rule_id = "SEC-JAVA-OBJECTINPUTSTREAM-001"
        elif node.type == "method_invocation":
            method = _name(node.child_by_field_name("name"), source)
            receiver = node.child_by_field_name("object")
            if (
                method == "getInstance"
                and _name(receiver, source) in {"MessageDigest", "java.security.MessageDigest"}
                and _weak_digest(node, source)
            ):
                rule_id = "SEC-JAVA-HASH-WEAK-001"
            elif method == "exec" and receiver is not None and receiver.type == "method_invocation":
                args = receiver.child_by_field_name("arguments")
                if (
                    _name(receiver.child_by_field_name("name"), source) == "getRuntime"
                    and _name(receiver.child_by_field_name("object"), source)
                    in {"Runtime", "java.lang.Runtime"}
                    and args is not None
                    and not args.named_children
                ):
                    rule_id = "SEC-JAVA-RUNTIME-EXEC-001"
        if rule_id is not None:
            signals.append(SecuritySignal(rule_id=rule_id, line=node.start_point.row + 1))
    return signals
