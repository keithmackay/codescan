"""Versioned capability profiles and shared applicability/status rules."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, TypedDict, cast

from codespyglass.languages.base import FunctionMetric, MetricState, MetricValue, SecuritySignal

CALLABLE_METRICS = (
    "complexity.functions.count",
    "complexity.cyclomatic.syntax",
    "complexity.function.physical_lines",
    "complexity.nesting.syntax",
)
BASELINE_METRICS = (*CALLABLE_METRICS, "security.code.candidates")
SQL_METRICS = (
    "sql.statements.count",
    "sql.query.joins.count",
    "sql.query.subqueries.count",
    "sql.schema.tables.count",
    "sql.schema.constraints.count",
    "sql.routines.count",
)
INFRASTRUCTURE_METRICS = (
    "infrastructure.documents.count",
    "infrastructure.resources.count",
    "infrastructure.commands.count",
    "infrastructure.dependencies.count",
)
PROFILE_METRICS = {
    "syntax-decisions-v1": BASELINE_METRICS,
    "sql-static-v1": (*BASELINE_METRICS, *SQL_METRICS),
    "infrastructure-static-v1": (*BASELINE_METRICS, *INFRASTRUCTURE_METRICS),
}
METRIC_UNITS = {
    "complexity.cyclomatic.syntax": "decisions",
    "complexity.function.physical_lines": "lines",
    "complexity.nesting.syntax": "levels",
}


class MetricSummary(TypedDict):
    metric_id: str
    status: str
    value: int | None
    aggregation: str
    unit: str
    files_measured: int
    files_applicable: int
    files_total: int
    reason: str | None


def declarations(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in config["metrics"]}


def supported(config: dict[str, Any], metric_id: str) -> bool:
    return declarations(config).get(metric_id, {}).get("status") == "supported"


def unavailable_metrics(
    config: dict[str, Any], status: MetricState, reason: str
) -> list[MetricValue]:
    return [
        MetricValue(
            item["id"],
            status if item["status"] == "supported" else cast(MetricState, item["status"]),
            None,
            reason=reason if item["status"] == "supported" else item["reason"],
        )
        for item in config["metrics"]
    ]


def normalize_metrics(
    config: dict[str, Any],
    measured: list[MetricValue],
    functions: list[FunctionMetric] | None,
    signals: list[SecuritySignal] | None,
) -> list[MetricValue]:
    """Apply declarations; never let N/A/unsupported become completed zero."""
    values = list(measured)
    present = {value.metric_id for value in values}
    if functions is not None:
        derived = [MetricValue("complexity.functions.count", "completed", len(functions))]
        for function in functions:
            derived.extend(
                [
                    MetricValue(
                        "complexity.cyclomatic.syntax",
                        "completed",
                        function.cyclomatic,
                        "decisions",
                        line=function.line,
                    ),
                    MetricValue(
                        "complexity.function.physical_lines",
                        "completed",
                        function.physical_lines,
                        "lines",
                        line=function.line,
                    ),
                    MetricValue(
                        "complexity.nesting.syntax",
                        "completed",
                        function.nesting,
                        "levels",
                        line=function.line,
                    ),
                ]
            )
        # Zero callable count does not invent a zero per-function measurement.
        for metric_id in CALLABLE_METRICS[1:]:
            if not functions:
                derived.append(
                    MetricValue(
                        metric_id,
                        "not_applicable",
                        None,
                        reason="No executable callable body in this file.",
                    )
                )
        values.extend(value for value in derived if value.metric_id not in present)
    if signals is not None and "security.code.candidates" not in present:
        values.append(MetricValue("security.code.candidates", "completed", len(signals)))
    if signals is not None and any(
        value.metric_id == "security.code.candidates"
        and value.status == "completed"
        and value.value != len(signals)
        for value in values
    ):
        raise ValueError("security count disagrees with signal records")
    by_id = declarations(config)
    unknown = {value.metric_id for value in values} - set(by_id)
    if unknown:
        raise ValueError("implementation returned undeclared metric")
    output = []
    for metric_id, declaration in by_id.items():
        status = declaration["status"]
        if status != "supported":
            output.append(
                MetricValue(
                    metric_id, cast(MetricState, status), None, reason=declaration["reason"]
                )
            )
            continue
        matches = [value for value in values if value.metric_id == metric_id]
        output.extend(
            matches
            or [
                MetricValue(
                    metric_id, "partial", None, reason="Supported metric returned no measurement."
                )
            ]
        )
    return output


def summarize_metrics(
    config: dict[str, Any], per_file: Sequence[list[MetricValue]]
) -> list[MetricSummary]:
    """Aggregate counts or per-callable maxima with applicability and file coverage."""
    rows: list[MetricSummary] = []
    for metric_id, declaration in declarations(config).items():
        groups = [[item for item in values if item.metric_id == metric_id] for values in per_file]
        records = [item for group in groups for item in group]
        applicable = [
            group
            for group in groups
            if not group or any(item.status != "not_applicable" for item in group)
        ]
        measured = [
            group
            for group in applicable
            if group and all(item.status == "completed" for item in group)
        ]
        known = [item.value for item in records if item.value is not None]
        aggregate = "max" if metric_id in CALLABLE_METRICS[1:] else "sum"
        capability = declaration["status"]
        status = (
            capability
            if capability != "supported"
            else "not_assessed"
            if not groups
            else "not_applicable"
            if records and all(item.status == "not_applicable" for item in records)
            else "unsupported"
            if records and all(item.status == "unsupported" for item in records)
            else "completed"
            if len(measured) == len(applicable)
            else "partial"
        )
        value = (max(known) if aggregate == "max" else sum(known)) if known else None
        rows.append(
            {
                "metric_id": metric_id,
                "status": status,
                "value": value,
                "aggregation": aggregate,
                # N/A/partial records have no measured unit and may precede valid
                # callable measurements. Unit must never depend on file order.
                "unit": METRIC_UNITS.get(metric_id, "count"),
                "files_measured": len(measured),
                "files_applicable": len(applicable),
                "files_total": len(groups),
                "reason": declaration.get("reason")
                if capability != "supported"
                else records[0].reason
                if status == "unsupported" and records
                else "No in-scope source files."
                if not groups
                else "Some applicable files or metrics are unavailable; numeric values are measured subsets."
                if status == "partial"
                else None,
            }
        )
    return rows


def summary_value(row: Mapping[str, object], field: str) -> str:
    value = row.get(field)
    if value is not None:
        return str(value)
    metric_id = (
        "security.code.candidates"
        if field == "security_candidates"
        else "complexity.functions.count"
    )
    capabilities = row.get("capabilities", {})
    status = capabilities.get(metric_id) if isinstance(capabilities, dict) else None
    if status == "supported":
        metrics = row.get("metrics", [])
        if isinstance(metrics, list):
            status = next(
                (
                    metric.get("status")
                    for metric in metrics
                    if isinstance(metric, dict) and metric.get("metric_id") == metric_id
                ),
                status,
            )
    if (
        field == "hotspots"
        and isinstance(capabilities, dict)
        and any(capabilities.get(key) == "unsupported" for key in CALLABLE_METRICS[1:])
    ):
        status = "unsupported"
    return (
        "not applicable"
        if status == "not_applicable"
        else "unsupported"
        if status == "unsupported"
        else "unknown"
    )
