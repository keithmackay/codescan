"""Bounded syntax-only infrastructure parsing, without loaders or templating."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import PurePosixPath
from typing import Any, NoReturn

from tree_sitter import Node

from codespyglass.languages.base import SourceNotMeasured
from codespyglass.languages.treesitter import CLEAN, ParseRecovery, parse_source_tolerant

MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_NODES = 50_000
MAX_DEPTH = 100
# `ARG NAME=` (an empty default) is valid Dockerfile syntax that the pinned
# grammar rejects. Rewriting the `=` to a space keeps every byte offset and line,
# and `ARG NAME` declares the same build argument.
_EMPTY_DOCKERFILE_ARG = re.compile(rb"(?im)^([ \t]*ARG[ \t]+[A-Za-z_][A-Za-z0-9_]*)=(?=[ \t]*\r?$)")
HELM_TEMPLATE_REASON = (
    "Helm template: templates are not rendered, so this file is not measured (it is not malformed)."
)
_STANDARD_TAGS = frozenset(
    {
        "tag:yaml.org,2002:" + name
        for name in ("map", "seq", "str", "null", "bool", "int", "float", "timestamp")
    }
)
_CFN_TAGS = frozenset(
    "!" + name
    for name in (
        "Ref",
        "Sub",
        "GetAtt",
        "Join",
        "FindInMap",
        "ImportValue",
        "Select",
        "Split",
        "If",
        "Equals",
        "Not",
        "And",
        "Or",
        "Condition",
        "Base64",
        "Cidr",
        "GetAZs",
        "Transform",
        "Length",
        "ToJsonString",
    )
)


@dataclass(frozen=True)
class ConfigNode:
    kind: str
    line: int
    tag: str = ""
    scalar: str | None = field(default=None, repr=False)
    mapping: tuple[tuple[str, ConfigNode], ...] = field(default=(), repr=False)
    sequence: tuple[ConfigNode, ...] = field(default=(), repr=False)

    def get(self, key: str) -> ConfigNode | None:
        return next((value for name, value in self.mapping if name == key), None)


@dataclass(frozen=True)
class InfrastructureDocument:
    pack: str
    path: str = field(repr=False)
    documents: tuple[ConfigNode, ...] = field(default=(), repr=False)
    tree: Node | None = field(default=None, repr=False)
    recovery: ParseRecovery = field(default=CLEAN, repr=False)


def literal(node: ConfigNode | None) -> str | None:
    if node is None or node.kind != "scalar" or node.tag.startswith("!"):
        return None
    return node.scalar


def truthy(node: ConfigNode | None) -> bool:
    return (
        node is not None
        and node.tag == "tag:yaml.org,2002:bool"
        and node.scalar is not None
        and node.scalar.lower() in {"true", "yes", "on"}
    )


def walk_config(root: ConfigNode) -> list[ConfigNode]:
    result = []
    pending = [root]
    while pending:
        node = pending.pop()
        result.append(node)
        pending.extend(value for _, value in reversed(node.mapping))
        pending.extend(reversed(node.sequence))
    return result


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _constant(value: str) -> NoReturn:
    raise ValueError("non-finite JSON value")


def parse_yaml(
    source: bytes, *, cloudformation: bool = False, json_only: bool = False
) -> tuple[ConfigNode, ...]:
    """Compose inert nodes; never construct tagged objects or evaluate intrinsics."""
    if len(source) > MAX_SOURCE_BYTES or b"\x00" in source:
        raise ValueError("configuration source is binary or oversized")
    try:
        content = source.decode("utf-8-sig")
        if json_only:
            json.loads(content, object_pairs_hook=_pairs, parse_constant=_constant)
        yaml = import_module("yaml")
        roots = list(yaml.compose_all(content, Loader=yaml.SafeLoader))
        seen: set[int] = set()
        count = 0

        def convert(node: Any, depth: int = 0) -> ConfigNode:
            nonlocal count
            if depth > MAX_DEPTH or id(node) in seen:
                raise ValueError("configuration aliases or nesting exceed the profile")
            seen.add(id(node))
            count += 1
            if count > MAX_NODES:
                raise ValueError("configuration node limit exceeded")
            tag = str(node.tag)
            if tag not in _STANDARD_TAGS and not (cloudformation and tag in _CFN_TAGS):
                raise ValueError("configuration tag is unsupported")
            line = int(node.start_mark.line) + 1
            if node.id == "scalar":
                return ConfigNode("scalar", line, tag, scalar=str(node.value))
            if node.id == "sequence":
                return ConfigNode(
                    "sequence",
                    line,
                    tag,
                    sequence=tuple(convert(value, depth + 1) for value in node.value),
                )
            if node.id != "mapping":
                raise ValueError("configuration node kind is unsupported")
            pairs = []
            keys: set[str] = set()
            for key, value in node.value:
                if key.id != "scalar" or key.tag not in _STANDARD_TAGS or key.value in keys:
                    raise ValueError("duplicate or non-scalar configuration key")
                keys.add(str(key.value))
                pairs.append((str(key.value), convert(value, depth + 1)))
            return ConfigNode("mapping", line, tag, mapping=tuple(pairs))

        return tuple(convert(root) for root in roots if root is not None)
    except Exception:  # noqa: BLE001 - YAML/JSON diagnostics can contain sensitive source values
        raise ValueError("configuration syntax is unavailable or exceeds profile limits") from None


def parse_document(
    pack: str, source: bytes, suffix: str = "", path: str = ""
) -> InfrastructureDocument:
    if len(source) > MAX_SOURCE_BYTES or b"\x00" in source:
        raise ValueError("configuration source is binary or oversized")
    content = source.decode("utf-8-sig")
    filename = PurePosixPath(path).name.lower()
    if pack in {"terraform", "bicep", "dockerfile"}:
        if pack == "terraform" and (path.lower().endswith(".tf.json") or suffix.lower() == ".json"):
            documents = parse_yaml(source, json_only=True)
            if len(documents) != 1 or documents[0].kind != "mapping":
                raise ValueError("Terraform JSON requires an object")
            return InfrastructureDocument(pack, path, documents)
        # The pinned Dockerfile grammar requires a final newline even though a
        # valid Dockerfile need not have one. Append it for parsing only: existing
        # byte offsets/lines are unchanged, and metrics still use original bytes.
        parse_bytes = source
        if pack == "dockerfile":
            parse_bytes = _EMPTY_DOCKERFILE_ARG.sub(rb"\1 ", parse_bytes)
            if source and not source.endswith(b"\n"):
                parse_bytes += b"\n"
        tree, recovery = parse_source_tolerant(pack, parse_bytes, suffix)
        return InfrastructureDocument(pack, path, tree=tree, recovery=recovery)
    if pack == "helm" and any(marker in content for marker in ("{{", "{%", "{#")):
        raise SourceNotMeasured(HELM_TEMPLATE_REASON)
    if pack == "ci" and filename.startswith("jenkinsfile"):
        raise ValueError("Jenkinsfile Groovy execution and parsing are not provided")
    documents = parse_yaml(
        source, cloudformation=pack == "cloudformation", json_only=suffix.lower() == ".json"
    )
    if any(document.kind != "mapping" for document in documents):
        raise ValueError("infrastructure document requires a mapping")
    if pack == "kubernetes" and any(
        literal(document.get("apiVersion")) is None or literal(document.get("kind")) is None
        for document in documents
    ):
        raise ValueError("Kubernetes requires apiVersion and kind")
    if pack == "cloudformation" and any(
        document.get("Resources") is None or document.get("Resources").kind != "mapping"  # type: ignore[union-attr]
        for document in documents
    ):
        raise ValueError("CloudFormation resource mapping is unavailable")
    return InfrastructureDocument(pack, path, documents)


def require_document(root: object) -> InfrastructureDocument:
    if not isinstance(root, InfrastructureDocument):
        raise TypeError("infrastructure metric requires its parsed document")
    return root
