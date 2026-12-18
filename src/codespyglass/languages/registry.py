"""Explicit reviewed-pack registry, shared by discovery, execution and validation."""

from __future__ import annotations

import json
from functools import cache
from importlib import resources
from typing import Any

LEGACY_PACK_IDS = ("python", "javascript", "java", "csharp", "typescript", "php")
LANGUAGE_PACK_IDS = (
    *LEGACY_PACK_IDS,
    "go",
    "ruby",
    "cpp",
    "c",
    "kotlin",
    "bash",
    "powershell",
    "rust",
    "scala",
    "sql",
)
INFRASTRUCTURE_PACK_IDS = (
    "terraform",
    "kubernetes",
    "helm",
    "dockerfile",
    "cloudformation",
    "bicep",
    "ci",
)
PACK_IDS = (*LANGUAGE_PACK_IDS, *INFRASTRUCTURE_PACK_IDS)
METRIC_IDS = (
    "complexity.functions.count",
    "complexity.cyclomatic.syntax",
    "complexity.function.physical_lines",
    "complexity.nesting.syntax",
    "security.code.candidates",
)


@cache
def manifest(language_id: str) -> dict[str, Any]:
    if language_id not in PACK_IDS:
        raise ValueError("unknown language pack")
    path = resources.files("codespyglass.languages").joinpath(language_id, "bundle.json")
    result: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return result


def language_for_suffix(suffix: str) -> str | None:
    if suffix == ".C" and "cpp" in PACK_IDS:
        return "cpp"
    return next(
        (
            key
            for key in PACK_IDS
            if manifest(key)["detection"] == "filename_extension"
            and suffix.lower() in manifest(key)["extensions"]
        ),
        None,
    )
