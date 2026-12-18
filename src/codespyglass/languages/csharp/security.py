"""Narrow C# API review candidates; no compiler/type or data-flow analysis."""

from tree_sitter import Node

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.treesitter import text, walk

RULES = (
    SecurityRule(
        id="SEC-CSHARP-HASH-WEAK-001",
        title="C# weak digest API candidate detected",
        summary="A recognized MD5 or SHA-1 factory, hash API, or concrete hash constructor is present.",
        reference="https://learn.microsoft.com/en-us/dotnet/fundamentals/code-analysis/quality-rules/ca5351",
        limitation="Only standard short or fully qualified class names are recognized. Using aliases, static imports, shadowing, purpose, and runtime types are not resolved; this does not establish a security defect or exploitability.",
    ),
    SecurityRule(
        id="SEC-CSHARP-BINARYFORMATTER-001",
        title="C# BinaryFormatter construction candidate detected",
        summary="A BinaryFormatter constructor is present in parsed C# syntax.",
        reference="https://learn.microsoft.com/en-us/dotnet/standard/serialization/binaryformatter-security-guide",
        limitation="Construction alone does not establish deserialization, untrusted input, runtime availability, or exploitability. Only the standard short or fully qualified type name is recognized. .NET 9 and later in-box behavior differs from legacy runtimes.",
    ),
    SecurityRule(
        id="SEC-CSHARP-PROCESS-START-001",
        title="C# process execution API candidate detected",
        summary="A Process.Start() call is present in parsed C# syntax.",
        reference="https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.process.start",
        limitation="This is a process-launch API candidate, not proof of command injection. Arguments, UseShellExecute, reachability, aliases, name shadowing, and runtime types are not analyzed; instance Start calls are outside this rule.",
    ),
)

_WEAK_HASH_TYPES = {"MD5", "SHA1"}
_WEAK_CONSTRUCTORS = {"MD5CryptoServiceProvider", "SHA1Managed", "SHA1CryptoServiceProvider"}


def _name(node: Node | None, source: bytes) -> str:
    name = "" if node is None else "".join(text(node, source).split())
    return name.removeprefix("global::")


def _standard_name(name: str, short_names: set[str], namespace: str) -> bool:
    return name in short_names or name in {namespace + "." + short for short in short_names}


def find_signals(root: Node, source: bytes) -> list[SecuritySignal]:
    signals: list[SecuritySignal] = []
    for node in walk(root):
        rule_id: str | None = None
        if node.type == "object_creation_expression":
            target = _name(node.child_by_field_name("type"), source)
            if _standard_name(
                target, {"BinaryFormatter"}, "System.Runtime.Serialization.Formatters.Binary"
            ):
                rule_id = "SEC-CSHARP-BINARYFORMATTER-001"
            elif _standard_name(target, _WEAK_CONSTRUCTORS, "System.Security.Cryptography"):
                rule_id = "SEC-CSHARP-HASH-WEAK-001"
        elif node.type == "invocation_expression":
            function = node.child_by_field_name("function")
            if function is None or function.type != "member_access_expression":
                continue
            method = _name(function.child_by_field_name("name"), source)
            target = _name(function.child_by_field_name("expression"), source)
            if method in {"Create", "HashData"} and _standard_name(
                target, _WEAK_HASH_TYPES, "System.Security.Cryptography"
            ):
                rule_id = "SEC-CSHARP-HASH-WEAK-001"
            elif method == "Start" and _standard_name(target, {"Process"}, "System.Diagnostics"):
                rule_id = "SEC-CSHARP-PROCESS-START-001"
        if rule_id is not None:
            signals.append(SecuritySignal(rule_id=rule_id, line=node.start_point.row + 1))
    return signals
