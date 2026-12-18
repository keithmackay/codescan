"""Profile-specific configuration counts; no runtime conclusions or source output."""

from __future__ import annotations

from pathlib import PurePosixPath

from codespyglass.languages.base import MetricValue
from codespyglass.languages.infrastructure.parser import (
    ConfigNode,
    literal,
    require_document,
    walk_config,
)
from codespyglass.languages.treesitter import text, walk


def resources(document: ConfigNode) -> list[ConfigNode]:
    if literal(document.get("kind")) == "List":
        items = document.get("items")
        return [
            item
            for item in (items.sequence if items is not None else ())
            if item.kind == "mapping" and literal(item.get("kind")) is not None
        ]
    return [document] if literal(document.get("kind")) is not None else []


def containers(resource: ConfigNode) -> list[ConfigNode]:
    output: list[ConfigNode] = []
    for node in walk_config(resource):
        for name, value in node.mapping:
            if name in {"containers", "initContainers", "ephemeralContainers"}:
                output.extend(item for item in value.sequence if item.kind == "mapping")
    return output


def measure_document(root: object, source: bytes) -> list[MetricValue]:
    document = require_document(root)
    pack = document.pack
    nodes = list(walk(document.tree)) if document.tree is not None else []
    documents = len(document.documents) if document.tree is None else int(bool(source.strip()))
    values = [MetricValue("infrastructure.documents.count", "completed", documents)]
    resource_count = command_count = dependency_count = 0
    if pack == "terraform":
        if document.tree is not None:
            body = next(
                (node for node in document.tree.named_children if node.type == "body"), None
            )
            blocks = [
                node
                for node in (body.named_children if body is not None else [])
                if node.type == "block"
            ]
            labels = [
                text(node.named_children[0], source) for node in blocks if node.named_children
            ]
            resource_count = labels.count("resource")
            dependency_count = labels.count("module")
        else:
            for config in document.documents:
                resources_node = config.get("resource")
                resource_count += sum(
                    len(value.mapping)
                    for _, value in (resources_node.mapping if resources_node is not None else ())
                )
                modules = config.get("module")
                dependency_count += len(modules.mapping) if modules is not None else 0
    elif pack == "bicep":
        resource_count = sum(node.type == "resource_declaration" for node in nodes)
        dependency_count = sum(node.type == "module_declaration" for node in nodes)
    elif pack == "dockerfile":
        resource_count = sum(node.type == "from_instruction" for node in nodes)
        dependency_count = resource_count
        command_count = sum(
            node.type in {"run_instruction", "cmd_instruction", "entrypoint_instruction"}
            for node in nodes
        )
    elif pack == "kubernetes":
        objects = [item for config in document.documents for item in resources(config)]
        resource_count = len(objects)
        dependency_count = sum(
            container.get("image") is not None for item in objects for container in containers(item)
        )
    elif pack == "cloudformation":
        for config in document.documents:
            declared_resources = config.get("Resources")
            resource_count += (
                len(declared_resources.mapping) if declared_resources is not None else 0
            )
    elif pack == "helm":
        if PurePosixPath(document.path).name.lower() == "chart.yaml":
            dependency_count = sum(
                len(dependencies.sequence)
                for item in document.documents
                if (dependencies := item.get("dependencies")) is not None
            )
        else:
            values.append(
                MetricValue(
                    "infrastructure.dependencies.count",
                    "not_applicable",
                    None,
                    reason="Only Chart.yaml declares chart dependencies.",
                )
            )
    elif pack == "ci":
        for config in document.documents:
            for node in walk_config(config):
                for name, value in node.mapping:
                    if name in {"run", "script", "bash", "pwsh", "powershell"}:
                        command_count += (
                            len(value.sequence)
                            if value.kind == "sequence"
                            else int(value.kind == "scalar")
                        )
                    elif name in {"uses", "template"} and value.kind == "scalar":
                        dependency_count += 1
                    elif name == "include":
                        dependency_count += len(value.sequence) if value.kind == "sequence" else 1
    if pack not in {"helm", "ci", "dockerfile"}:
        values.append(MetricValue("infrastructure.resources.count", "completed", resource_count))
    if pack in {"dockerfile", "ci"}:
        values.append(MetricValue("infrastructure.commands.count", "completed", command_count))
    if pack not in {"cloudformation"} and not any(
        value.metric_id == "infrastructure.dependencies.count" for value in values
    ):
        values.append(
            MetricValue("infrastructure.dependencies.count", "completed", dependency_count)
        )
    return values
