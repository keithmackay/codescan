"""SQL statement/query/schema measurements with explicit procedural gaps."""

from sqlfluff.core.parser.segments.base import BaseSegment

from codespyglass.languages.base import MetricValue
from codespyglass.languages.sql.parser import require_document, walk

PROCEDURAL_REASON = (
    "Stored routine, trigger or dynamic/procedural bodies are outside the SQL static profile; "
    "their query, schema and security evidence is unavailable."
)


def _constraint_count(node: BaseSegment) -> int:
    if node.is_type("column_constraint_segment", "table_constraint"):
        return 1
    if node.is_type("column_properties_segment", "column_attribute_segment"):
        # Databricks leaves DEFAULT/nullability directly in a properties node,
        # whereas other grammars wrap them as column_constraint_segment clauses.
        keywords = [child.raw.upper() for child in node.segments if child.is_type("keyword")]
        return sum(
            keyword == "DEFAULT"
            or (keyword == "NULL" and (index == 0 or keywords[index - 1] != "DEFAULT"))
            for index, keyword in enumerate(keywords)
        )
    return 0


def measure(root: object, source: bytes) -> list[MetricValue]:
    document = require_document(root)
    nodes = walk(document.root) if document.root is not None else []
    counts = {
        "sql.statements.count": len(document.statements),
        "sql.query.joins.count": sum(node.is_type("join_clause") for node in nodes),
        "sql.query.subqueries.count": sum(
            node.is_type("bracketed")
            and any(
                child.is_type("select_statement", "set_expression", "with_compound_statement")
                for child in node.segments
            )
            for node in nodes
        ),
        "sql.schema.tables.count": sum(node.is_type("create_table_statement") for node in nodes),
        "sql.schema.constraints.count": sum(_constraint_count(node) for node in nodes),
        "sql.routines.count": len(document.routines),
    }
    values = []
    for metric_id, count in counts.items():
        if document.procedural and metric_id not in {"sql.statements.count", "sql.routines.count"}:
            values.append(MetricValue(metric_id, "partial", None, reason=PROCEDURAL_REASON))
        else:
            values.append(MetricValue(metric_id, "completed", count))
    if document.procedural:
        values.append(
            MetricValue("security.code.candidates", "partial", None, reason=PROCEDURAL_REASON)
        )
    return values
