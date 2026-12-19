"""Privacy-safe values shared by every language and metric implementation."""

from dataclasses import dataclass
from typing import Literal

MetricState = Literal["completed", "partial", "failed", "unsupported", "not_applicable"]


class SourceNotMeasured(ValueError):
    """Valid source this pack deliberately does not measure (for example an unrendered template)."""


@dataclass(frozen=True)
class MetricValue:
    metric_id: str
    status: MetricState
    value: int | None
    unit: str = "count"
    reason: str | None = None
    line: int | None = None

    def __post_init__(self) -> None:
        if self.status not in {"completed", "partial", "failed", "unsupported", "not_applicable"}:
            raise ValueError("invalid metric status")
        if self.value is not None and (type(self.value) is not int or self.value < 0):
            raise ValueError("metric counts must be nonnegative integers")
        if self.status == "completed" and self.value is None:
            raise ValueError("completed metric requires a value")
        if self.status in {"failed", "unsupported", "not_applicable"} and self.value is not None:
            raise ValueError("unavailable metric must use null")
        if self.status != "completed" and not self.reason:
            raise ValueError("unavailable or partial metric requires a reason")
        if self.line is not None and (type(self.line) is not int or self.line < 1):
            raise ValueError("metric line must be positive")


@dataclass(frozen=True)
class FunctionMetric:
    line: int
    end_line: int
    cyclomatic: int
    nesting: int

    @property
    def physical_lines(self) -> int:
        return self.end_line - self.line + 1


@dataclass(frozen=True)
class SecuritySignal:
    rule_id: str
    line: int


@dataclass(frozen=True)
class SecurityRule:
    id: str
    title: str
    summary: str
    reference: str
    limitation: str
    severity: str = "medium"
    confidence: str = "medium"
