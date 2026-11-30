"""Privacy-safe values shared by every language and metric implementation."""

from dataclasses import dataclass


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
