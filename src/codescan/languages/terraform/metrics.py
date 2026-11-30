"""Versioned static infrastructure counts for this pack."""

from codescan.languages.base import MetricValue
from codescan.languages.infrastructure.metrics import measure_document


def measure(root: object, source: bytes) -> list[MetricValue]:
    return measure_document(root, source)
