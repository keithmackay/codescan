"""Explicit reviewed-pack registry, shared by discovery, execution and validation."""

from __future__ import annotations

import json
from functools import cache
from importlib import resources
from typing import Any

PACK_IDS = ("python", "javascript", "java", "csharp", "typescript", "php")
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
    path = resources.files("codescan.languages").joinpath(language_id, "bundle.json")
    result: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return result


def language_for_suffix(suffix: str) -> str | None:
    return next((key for key in PACK_IDS if suffix.lower() in manifest(key)["extensions"]), None)
