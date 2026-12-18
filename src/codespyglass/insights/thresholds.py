"""Judgement thresholds for the brief, with optional user overrides.

Defaults live in `data/insight-thresholds-v1.json`. An override file is a JSON
object of `{"id": value}`. Validation is strict and its errors never echo file
contents, so a mistyped file cannot leak into a terminal log or report.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from itertools import pairwise
from pathlib import Path
from typing import Any

CATALOG_FILE = "data/insight-thresholds-v1.json"
MAX_OVERRIDE_BYTES = 64 * 1024
_SAFE_ID = re.compile(r"^[a-z][a-z0-9_]{0,40}(\.[a-z0-9_]{1,40}){1,3}$")


class ThresholdsError(ValueError):
    """A sanitized, user-presentable problem with a thresholds file."""


@dataclass(frozen=True)
class ThresholdSpec:
    id: str
    default: float
    integer: bool
    minimum: float
    maximum: float
    unit: str
    description: str
    drives: str


@dataclass(frozen=True)
class Thresholds:
    """Effective values: catalog defaults merged with any user overrides."""

    values: dict[str, float]
    overridden: frozenset[str] = field(default_factory=frozenset)

    def number(self, identifier: str) -> float:
        return self.values[identifier]

    def integer(self, identifier: str) -> int:
        return int(self.values[identifier])

    def report(self) -> dict[str, Any]:
        """The block stored under `insights.thresholds` in results.json."""
        version, specs, _ = _catalog()
        return {
            "version": version,
            "overrides_applied": bool(self.overridden),
            "basis": "Review prompts chosen for readability, not industry benchmarks.",
            "thresholds": [
                {
                    "id": spec.id,
                    "value": _plain(self.values[spec.id], spec.integer),
                    "default": _plain(spec.default, spec.integer),
                    "modified": spec.id in self.overridden,
                    "unit": spec.unit,
                    "description": spec.description,
                    "drives": spec.drives,
                }
                for spec in specs
            ],
        }


def _plain(value: float, integer: bool) -> float | int:
    return int(value) if integer else value


def _text(value: float) -> str:
    return str(int(value)) if value.is_integer() else str(value)


@lru_cache(maxsize=1)
def _catalog() -> tuple[str, tuple[ThresholdSpec, ...], tuple[tuple[tuple[str, ...], bool], ...]]:
    raw = json.loads(resources.files("codespyglass").joinpath(CATALOG_FILE).read_text("utf-8"))
    specs = tuple(
        ThresholdSpec(
            id=str(entry["id"]),
            default=float(entry["default"]),
            integer=entry["type"] == "integer",
            minimum=float(entry["min"]),
            maximum=float(entry["max"]),
            unit=str(entry["unit"]),
            description=str(entry["description"]),
            drives=str(entry["drives"]),
        )
        for entry in raw["thresholds"]
    )
    ordered = tuple((tuple(rule["ids"]), bool(rule["strict"])) for rule in raw["ordered"])
    return str(raw["version"]), specs, ordered


def catalog() -> tuple[ThresholdSpec, ...]:
    return _catalog()[1]


@lru_cache(maxsize=1)
def default_thresholds() -> Thresholds:
    return Thresholds({spec.id: spec.default for spec in catalog()})


def _label(key: object) -> str:
    return f"'{key}'" if isinstance(key, str) and _SAFE_ID.match(key) else "an entry"


def merge_overrides(overrides: object) -> Thresholds:
    """Validate a decoded override object and merge it over the defaults."""
    if not isinstance(overrides, dict):
        raise ThresholdsError("thresholds file must contain a JSON object of id: value pairs")
    specs = {spec.id: spec for spec in catalog()}
    values = dict(default_thresholds().values)
    for key, value in overrides.items():
        spec = specs.get(key) if isinstance(key, str) else None
        if spec is None:
            raise ThresholdsError(f"thresholds file names an unknown threshold id ({_label(key)})")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ThresholdsError(f"threshold {spec.id} must be a number")
        if spec.integer and not isinstance(value, int):
            raise ThresholdsError(f"threshold {spec.id} must be a whole number")
        if isinstance(value, float) and not math.isfinite(value):
            raise ThresholdsError(f"threshold {spec.id} must be a finite number")
        if not spec.minimum <= value <= spec.maximum:
            raise ThresholdsError(
                f"threshold {spec.id} must be between {_text(spec.minimum)} and "
                f"{_text(spec.maximum)}"
            )
        values[spec.id] = float(value)
    for ids, strict in _catalog()[2]:
        for lower, upper in pairwise(ids):
            if values[lower] > values[upper] or (strict and values[lower] == values[upper]):
                relation = "below" if strict else "at or below"
                raise ThresholdsError(f"threshold {lower} must be {relation} {upper}")
    return Thresholds(values, frozenset(key for key in overrides if key in specs))


def load_thresholds(path: Path | None = None) -> Thresholds:
    """Defaults, or defaults merged with the overrides in `path`."""
    if path is None:
        return default_thresholds()
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_OVERRIDE_BYTES + 1)
    except OSError:
        raise ThresholdsError("thresholds file could not be read") from None
    if len(raw) > MAX_OVERRIDE_BYTES:
        raise ThresholdsError(f"thresholds file is larger than {MAX_OVERRIDE_BYTES // 1024} KiB")

    def reject_constant(_: str) -> float:
        raise ValueError("non-finite constant")

    try:
        decoded = json.loads(raw.decode("utf-8"), parse_constant=reject_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ThresholdsError("thresholds file is not valid UTF-8 JSON") from None
    return merge_overrides(decoded)
