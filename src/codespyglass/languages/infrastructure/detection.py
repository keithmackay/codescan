"""Conservative path/schema routing; no project configuration or templates execute."""

from pathlib import PurePosixPath

from codespyglass.file_classification import is_dockerfile_name
from codespyglass.languages.infrastructure.parser import literal, parse_yaml


def detect_pack(path: str, source: bytes) -> str | None:
    normalized = path.replace("\\", "/").lower()
    filename = PurePosixPath(normalized).name
    parts = PurePosixPath(normalized).parts
    if filename.endswith((".tf", ".tf.json")):
        return "terraform"
    if filename.endswith(".hcl") and filename in {"terragrunt.hcl", "terraform.hcl"}:
        return "terraform"
    if filename.endswith(".bicep"):
        return "bicep"
    if is_dockerfile_name(filename):
        return "dockerfile"
    if (
        filename == "chart.yaml"
        or any(part in {"helm", "charts"} for part in parts)
        and (filename.endswith((".yaml", ".yml", ".tpl")) or filename == "chart.lock")
    ):
        return "helm"
    if (
        (
            (normalized.startswith(".github/workflows/") or "/.github/workflows/" in normalized)
            and filename.endswith((".yaml", ".yml"))
        )
        or filename
        in {".gitlab-ci.yml", ".gitlab-ci.yaml", "azure-pipelines.yml", "azure-pipelines.yaml"}
        or filename.startswith("jenkinsfile")
    ):
        return "ci"
    if filename.endswith((".yaml", ".yml", ".json", ".template")):
        if (
            any(part in {"cloudformation", "cfn"} for part in parts)
            or filename in {"cloudformation.yaml", "cloudformation.yml", "cloudformation.json"}
            or ".cfn." in filename
        ):
            return "cloudformation"
        if any(part in {"kubernetes", "k8s"} for part in parts):
            return "kubernetes"
        try:
            documents = parse_yaml(
                source, cloudformation=True, json_only=filename.endswith(".json")
            )
        except ValueError:
            return None
        for document in documents:
            declared_resources = document.get("Resources")
            if declared_resources is not None and (
                document.get("AWSTemplateFormatVersion") is not None
                or any(
                    (value := literal(resource.get("Type"))) is not None
                    and value.startswith("AWS::")
                    for _, resource in declared_resources.mapping
                )
            ):
                return "cloudformation"
            if (
                literal(document.get("apiVersion")) is not None
                and literal(document.get("kind")) is not None
            ):
                return "kubernetes"
    return None
