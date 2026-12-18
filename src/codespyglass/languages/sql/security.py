"""Narrow parsed SQL review candidates; no taint or execution inference."""

from codespyglass.languages.base import SecurityRule, SecuritySignal
from codespyglass.languages.sql.parser import require_document, walk

RULES = (
    SecurityRule(
        "SEC-SQL-WRITE-NO-WHERE-001",
        "SQL write statement has no WHERE clause",
        "A parsed UPDATE or DELETE statement has no direct WHERE clause.",
        "https://www.postgresql.org/docs/current/sql-delete.html",
        "Table-wide writes can be intentional. Joins, partitions, policies, transaction context, "
        "data volume and reachability are unresolved; this does not establish unsafe deletion or injection.",
        confidence="high",
    ),
    SecurityRule(
        "SEC-SQL-GRANT-PUBLIC-001",
        "SQL privilege granted to PUBLIC",
        "A parsed GRANT statement names the unquoted PUBLIC role as a target.",
        "https://www.postgresql.org/docs/current/sql-grant.html",
        "PUBLIC grants can be intentional. Effective privileges, object sensitivity, inherited roles, "
        "deployment state and each database's semantics require review; no exposure is established.",
    ),
)


def find_signals(root: object, source: bytes) -> list[SecuritySignal]:
    document = require_document(root)
    if document.root is None or document.procedural:
        return []  # metrics.measure marks security unavailable for procedural files.
    signals = []
    for node in walk(document.root):
        if node.pos_marker is None:
            continue
        line = node.pos_marker.working_line_no
        if node.is_type("update_statement", "delete_statement") and not any(
            child.is_type("where_clause") for child in node.segments
        ):
            signals.append(SecuritySignal("SEC-SQL-WRITE-NO-WHERE-001", line))
        if node.is_type("grant_statement"):
            for target in node.segments:
                if target.is_type("access_target") and any(
                    child.is_type("naked_identifier", "keyword") and child.raw.upper() == "PUBLIC"
                    for child in walk(target)
                ):
                    signals.append(SecuritySignal("SEC-SQL-GRANT-PUBLIC-001", line))
                    break
    return sorted(signals, key=lambda value: (value.line, value.rule_id))
