"""Conservative file-level application layer classification."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath
from typing import Literal

from codespyglass.analyzers.inventory import FileInventory
from codespyglass.models import AnalyzerState

LayerName = Literal["frontend", "business_logic", "data_access", "infrastructure", "unknown"]
CLASSIFIER_ID = "codespyglass.application_layer.path_rules"
CLASSIFIER_VERSION = "1.0"

_SOURCE_EXTENSIONS = {
    ".cs",
    ".java",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".go",
    ".py",
    ".php",
    ".rb",
    ".sql",
}
_FRONTEND_EXTENSIONS = {
    ".jsx",
    ".tsx",
    ".html",
    ".css",
    ".scss",
    ".sass",
    ".less",
    ".vue",
    ".svelte",
}
_BUSINESS_PATHS = {"domain", "business", "usecase", "usecases", "use_cases"}
_DATA_PATHS = {
    "data",
    "database",
    "databases",
    "db",
    "dao",
    "repository",
    "repositories",
    "persistence",
    "migration",
    "migrations",
}
_INFRA_PATHS = {
    "infra",
    "infrastructure",
    "deployment",
    "deploy",
    "terraform",
    "k8s",
    "kubernetes",
    "helm",
}
_INFRA_FILES = {
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "azure-pipelines.yml",
    "azure-pipelines.yaml",
}


@dataclass(frozen=True)
class LayerClassification:
    path: str
    layer: LayerName
    rule_id: str
    confidence: str | None
    basis: str


def _path_signals(path: str) -> set[LayerName]:
    normalized = path.casefold()
    parsed = PurePosixPath(normalized)
    parts = set(parsed.parts)
    suffix = parsed.suffix
    name = parsed.name
    signals: set[LayerName] = set()
    if suffix in _FRONTEND_EXTENSIONS:
        signals.add("frontend")
    if suffix == ".sql" or parts.intersection(_DATA_PATHS):
        signals.add("data_access")
    if parts.intersection(_BUSINESS_PATHS) and suffix in _SOURCE_EXTENSIONS:
        signals.add("business_logic")
    if (
        name in _INFRA_FILES
        or suffix == ".tf"
        or parts.intersection(_INFRA_PATHS)
        or ".github/workflows" in normalized
    ):
        signals.add("infrastructure")
    return signals


def classify_application_layers(
    items: list[FileInventory],
) -> tuple[list[LayerClassification], AnalyzerState, str]:
    """Classify files from explicit path/extension conventions; leave ambiguity unknown."""
    if not items:
        return (
            [],
            "skipped",
            "No inventoried files are available for application layer classification.",
        )
    result: list[LayerClassification] = []
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        signals = set() if item.is_binary else _path_signals(item.path)
        if len(signals) == 1:
            layer = next(iter(signals))
            parsed_path = PurePosixPath(item.path.casefold())
            high_confidence = (
                parsed_path.suffix in _FRONTEND_EXTENSIONS
                or parsed_path.name in _INFRA_FILES
                or parsed_path.suffix == ".tf"
                or (layer == "data_access" and parsed_path.suffix == ".sql")
            )
            confidence = "high" if high_confidence else "medium"
            basis = (
                "recognized file extension or deployment manifest"
                if high_confidence
                else "recognized directory or path convention"
            )
        else:
            layer = "unknown"
            confidence = None
            basis = (
                "binary file not assessed"
                if item.is_binary
                else (
                    "no unambiguous supported path/extension signal"
                    if not signals
                    else "conflicting path/extension signals"
                )
            )
        result.append(
            LayerClassification(
                path=item.path,
                layer=layer,
                rule_id=f"{CLASSIFIER_ID}.{layer}.v{CLASSIFIER_VERSION}",
                confidence=confidence,
                basis=basis,
            )
        )
        counts[layer] += 1
    classified = len(items) - counts["unknown"]
    return (
        result,
        "completed",
        f"Classified {classified}/{len(items)} inventoried files across {len(counts)} layer label(s); unknown files remain explicit.",
    )


def application_layer_summary(
    items: list[FileInventory], classifications: list[LayerClassification]
) -> dict[str, dict[str, int]]:
    by_path = {item.path: item for item in items}
    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"files": 0, "loc": 0})
    for classification in classifications:
        item = by_path.get(classification.path)
        counts[classification.layer]["files"] += 1
        if item is not None:
            counts[classification.layer]["loc"] += item.loc
    return dict(sorted(counts.items()))


def application_layer_records(
    classifications: list[LayerClassification],
) -> list[dict[str, str | None]]:
    return [asdict(item) for item in classifications]
