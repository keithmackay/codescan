"""Narrow literal configuration review candidates; no deployment assessment."""

from __future__ import annotations

from pathlib import PurePosixPath

from tree_sitter import Node

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.infrastructure.metrics import containers, resources
from codespyglass.languages.infrastructure.parser import (
    ConfigNode,
    InfrastructureDocument,
    literal,
    require_document,
    truthy,
    walk_config,
)
from codespyglass.languages.treesitter import text, walk

_NETWORK_REFERENCE = "https://docs.aws.amazon.com/vpc/latest/userguide/security-group-rules.html"
_NETWORK_LIMIT = "This literal is a broad-address review candidate, not proof of Internet exposure. Ports, direction, routing, deployment activation, effective policies, conditions and compensating controls are unresolved. Computed/interpolated values are not evaluated."

RULES_BY_PACK = {
    "terraform": (
        SecurityRule(
            "SEC-TERRAFORM-PUBLIC-CIDR-001",
            "Terraform broad CIDR review candidate",
            "A resource contains a recognized CIDR attribute with a literal all-address range.",
            _NETWORK_REFERENCE,
            _NETWORK_LIMIT,
        ),
    ),
    "kubernetes": (
        SecurityRule(
            "SEC-KUBERNETES-PRIVILEGED-001",
            "Kubernetes privileged-container candidate",
            "A declared container securityContext explicitly sets privileged: true.",
            "https://kubernetes.io/docs/concepts/security/pod-security-standards/",
            "This is source configuration evidence, not proof that a pod runs privileged. Admission policy, overlays, deployment activation, workload necessity and effective cluster settings are unknown.",
        ),
    ),
    "helm": (
        SecurityRule(
            "SEC-HELM-HTTP-REPOSITORY-001",
            "Helm cleartext chart repository candidate",
            "A Chart.yaml dependency declares an http:// repository URL.",
            "https://helm.sh/docs/topics/charts/",
            "Only literal dependency repository strings are recognized. Repository reachability, actual downloads, provenance verification, trust policy and deployment use are not established; no URL is emitted.",
        ),
    ),
    "dockerfile": (
        SecurityRule(
            "SEC-DOCKERFILE-LATEST-001",
            "Dockerfile floating latest base-image candidate",
            "A FROM image explicitly uses the latest tag without a digest.",
            "https://docs.docker.com/reference/dockerfile/#from",
            "Only an explicit literal latest tag is recognized. Base-image availability, resolved digest, registry controls and production use are unknown; implicit tags, variables and build-platform behavior are not evaluated.",
        ),
        SecurityRule(
            "SEC-DOCKERFILE-ROOT-001",
            "Dockerfile explicit root-user candidate",
            "A USER instruction explicitly selects root or UID 0.",
            "https://docs.docker.com/reference/dockerfile/#user",
            "A build-stage user instruction does not establish the final runtime user, deployed stage, user necessity or a vulnerability. Inherited users and variable values are unknown.",
        ),
    ),
    "cloudformation": (
        SecurityRule(
            "SEC-CLOUDFORMATION-PUBLIC-INGRESS-001",
            "CloudFormation broad ingress candidate",
            "An EC2 security-group ingress declaration has a literal all-address CIDR.",
            _NETWORK_REFERENCE,
            _NETWORK_LIMIT,
        ),
    ),
    "bicep": (
        SecurityRule(
            "SEC-BICEP-PUBLIC-SOURCE-001",
            "Bicep broad network source candidate",
            "A Microsoft.Network resource has a literal all-address sourceAddressPrefix value.",
            "https://learn.microsoft.com/en-us/azure/virtual-network/network-security-groups-overview",
            _NETWORK_LIMIT,
        ),
    ),
    "ci": (
        SecurityRule(
            "SEC-CI-GITHUB-WRITEALL-001",
            "GitHub Actions write-all token permission candidate",
            "A GitHub Actions workflow or job explicitly requests permissions: write-all.",
            "https://docs.github.com/en/actions/tutorials/authenticate-with-github_token",
            "A literal permission declaration does not establish effective token permissions, trigger exposure or malicious actions. Required release/admin workflows may legitimately need elevated permissions. GitLab/Azure/Jenkins permission semantics are not covered.",
        ),
    ),
}


def _literal_range(node: ConfigNode | None) -> bool:
    if node is None:
        return False
    return literal(node) in {"0.0.0.0/0", "::/0"} or any(
        literal(item) in {"0.0.0.0/0", "::/0"} for item in node.sequence
    )


def _hcl_range(node: Node, source: bytes) -> bool:
    """Only direct scalar/tuple literals, never literals inside arbitrary expressions."""
    wrappers = {"expression", "literal_value", "collection_value"}

    def unwrap(value: Node) -> Node:
        while value.type in wrappers and len(value.named_children) == 1:
            value = value.named_children[0]
        return value

    value = unwrap(node)
    if value.type == "string_lit":
        return text(value, source) in {'"0.0.0.0/0"', '"::/0"'}
    if value.type != "tuple":
        return False
    return any(
        (literal_node := unwrap(item)).type == "string_lit"
        and text(literal_node, source) in {'"0.0.0.0/0"', '"::/0"'}
        for item in value.named_children
        if item.type == "expression"
    )


def _bicep_range(node: Node, source: bytes) -> bool:
    if node.type == "string":
        return text(node, source) in {"'0.0.0.0/0'", "'::/0'"}
    return node.type == "array" and any(
        item.type == "string" and text(item, source) in {"'0.0.0.0/0'", "'::/0'"}
        for item in node.named_children
    )


def find_document_signals(root: object, source: bytes) -> list[SecuritySignal]:
    document = require_document(root)
    pack = document.pack
    signals = []
    if document.tree is not None:
        nodes = list(walk(document.tree))
        if pack == "terraform":
            resource_blocks = [
                node
                for node in nodes
                if node.type == "block"
                and node.named_children
                and text(node.named_children[0], source) == "resource"
            ]
            for resource in resource_blocks:
                for node in walk(resource):
                    if node.type != "attribute" or len(node.named_children) < 2:
                        continue
                    if text(node.named_children[0], source) not in {
                        "cidr_blocks",
                        "ipv6_cidr_blocks",
                        "cidr_ipv4",
                        "cidr_ipv6",
                    }:
                        continue
                    if _hcl_range(node.named_children[1], source):
                        signals.append(
                            SecuritySignal(
                                "SEC-TERRAFORM-PUBLIC-CIDR-001", node.start_point.row + 1
                            )
                        )
        elif pack == "bicep":
            for resource in (node for node in nodes if node.type == "resource_declaration"):
                resource_type = next(
                    (child for child in resource.named_children if child.type == "string"), None
                )
                if resource_type is None or not text(resource_type, source).lower().startswith(
                    "'microsoft.network/"
                ):
                    continue
                for node in walk(resource):
                    if node.type != "object_property" or len(node.named_children) < 2:
                        continue
                    if text(node.named_children[0], source).strip("'\"") not in {
                        "sourceAddressPrefix",
                        "sourceAddressPrefixes",
                    }:
                        continue
                    if _bicep_range(node.named_children[1], source):
                        signals.append(
                            SecuritySignal("SEC-BICEP-PUBLIC-SOURCE-001", node.start_point.row + 1)
                        )
        elif pack == "dockerfile":
            for node in nodes:
                if node.type == "from_instruction":
                    image = next(
                        (child for child in node.named_children if child.type == "image_spec"), None
                    )
                    if image is not None:
                        value = text(image, source)
                        if value.endswith(":latest") and "@" not in value:
                            signals.append(
                                SecuritySignal(
                                    "SEC-DOCKERFILE-LATEST-001", node.start_point.row + 1
                                )
                            )
                elif node.type == "user_instruction":
                    user = node.child_by_field_name("user")
                    if user is not None and text(user, source).split(":", 1)[0] in {"root", "0"}:
                        signals.append(
                            SecuritySignal("SEC-DOCKERFILE-ROOT-001", node.start_point.row + 1)
                        )
    signals.extend(_config_signals(document))
    return sorted(set(signals), key=lambda value: (value.line, value.rule_id))


def _config_signals(document: InfrastructureDocument) -> list[SecuritySignal]:
    pack = document.pack
    signals = []
    for config in document.documents:
        if pack == "terraform":
            resources_node = config.get("resource")
            for _, terraform_resource_type in (
                resources_node.mapping if resources_node is not None else ()
            ):
                for _, resource in terraform_resource_type.mapping:
                    for node in walk_config(resource):
                        for name, value in node.mapping:
                            if name in {
                                "cidr_blocks",
                                "ipv6_cidr_blocks",
                                "cidr_ipv4",
                                "cidr_ipv6",
                            } and _literal_range(value):
                                signals.append(
                                    SecuritySignal("SEC-TERRAFORM-PUBLIC-CIDR-001", value.line)
                                )
        elif pack == "kubernetes":
            for resource in resources(config):
                for container in containers(resource):
                    context = container.get("securityContext")
                    privileged = context.get("privileged") if context is not None else None
                    if privileged is not None and truthy(privileged):
                        signals.append(
                            SecuritySignal("SEC-KUBERNETES-PRIVILEGED-001", privileged.line)
                        )
        elif pack == "helm" and PurePosixPath(document.path).name.lower() == "chart.yaml":
            dependencies = config.get("dependencies")
            for dependency in dependencies.sequence if dependencies is not None else ():
                repository = dependency.get("repository")
                repository_url = literal(repository)
                if (
                    repository is not None
                    and repository_url is not None
                    and repository_url.startswith("http://")
                ):
                    signals.append(SecuritySignal("SEC-HELM-HTTP-REPOSITORY-001", repository.line))
        elif pack == "cloudformation":
            declared_resources = config.get("Resources")
            for _, resource in declared_resources.mapping if declared_resources is not None else ():
                resource_type = literal(resource.get("Type"))
                properties = resource.get("Properties")
                if properties is None:
                    continue
                candidates = (
                    [properties] if resource_type == "AWS::EC2::SecurityGroupIngress" else []
                )
                if resource_type == "AWS::EC2::SecurityGroup":
                    ingress = properties.get("SecurityGroupIngress")
                    candidates.extend(ingress.sequence if ingress is not None else ())
                for candidate in candidates:
                    for name in ("CidrIp", "CidrIpv6"):
                        cidr_value = candidate.get(name)
                        if cidr_value is not None and _literal_range(cidr_value):
                            signals.append(
                                SecuritySignal(
                                    "SEC-CLOUDFORMATION-PUBLIC-INGRESS-001", cidr_value.line
                                )
                            )
        elif (
            pack == "ci"
            and config.get("jobs") is not None
            and (config.get("on") is not None or ".github/workflows/" in document.path)
        ):
            candidates = [config]
            jobs = config.get("jobs")
            candidates.extend(
                value
                for _, value in (jobs.mapping if jobs is not None else ())
                if value.kind == "mapping"
            )
            for candidate in candidates:
                permission = candidate.get("permissions")
                if permission is not None and literal(permission) == "write-all":
                    signals.append(SecuritySignal("SEC-CI-GITHUB-WRITEALL-001", permission.line))
    return sorted(set(signals), key=lambda value: (value.line, value.rule_id))
