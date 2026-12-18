"""Parse SQL with an explicit dialect and a raw, configuration-isolated lexer."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache

from sqlfluff.core import FluffConfig, Lexer, Parser
from sqlfluff.core.dialects import load_raw_dialect
from sqlfluff.core.parser.segments.base import BaseSegment

MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_SEGMENTS = 150_000
MAX_STATEMENTS = 10_000

_NAMES = {
    "tsql": "SQL Server / Azure SQL T-SQL",
    "postgres": "PostgreSQL / PL/pgSQL envelopes",
    "mysql": "MySQL",
    "mariadb": "MariaDB",
    "oracle": "Oracle SQL / PL/SQL envelopes",
    "sqlite": "SQLite",
    "snowflake": "Snowflake",
    "bigquery": "Google BigQuery",
    "databricks": "Databricks SQL",
    "sparksql": "Apache Spark SQL",
    "redshift": "Amazon Redshift",
    "db2": "IBM Db2",
    "teradata": "Teradata",
}
DIALECTS = {
    key: {
        "name": name,
        "status": "supported",
        "scope": "SQLFluff-accepted static statement AST; not database validation.",
        "procedural_scope": "Declaration envelopes only; routine bodies make shape/security coverage partial.",
    }
    for key, name in _NAMES.items()
}
DIALECTS.update(
    {
        "hana": {
            "name": "SAP HANA",
            "status": "unsupported",
            "reason": "No reviewed SAP HANA grammar is bundled; a generic dialect is not substituted.",
        },
        "sybase": {
            "name": "Sybase / SAP ASE",
            "status": "unsupported",
            "reason": "No reviewed Sybase/ASE grammar is bundled; T-SQL is not substituted.",
        },
    }
)
ALIASES = {
    "mssql": "tsql",
    "sqlserver": "tsql",
    "azure_sql": "tsql",
    "postgresql": "postgres",
    "plpgsql": "postgres",
    "plsql": "oracle",
    "spark": "sparksql",
    "spark_sql": "sparksql",
    "sap_hana": "hana",
    "ase": "sybase",
}
ROUTINE_TYPES = frozenset({"create_function_statement", "create_procedure_statement"})
# Top-level T-SQL IF/BEGIN blocks have a parsed statement AST and are measurable
# syntactically across all branches. Stored routine/trigger bodies may instead
# be opaque strings or dialect-specific procedural nodes, so remain partial.
_PROCEDURAL_TYPES = ROUTINE_TYPES | {
    "create_trigger_statement",
    "do_statement",
    "execute_script_statement",
    "execute_immediate_statement",
    "execute_statement",
}


@dataclass(frozen=True)
class SqlDocument:
    dialect: str
    root: BaseSegment | None = field(repr=False)
    statements: tuple[BaseSegment, ...] = field(repr=False)
    routines: tuple[BaseSegment, ...] = field(repr=False)
    procedural: bool = False


def dialect_names() -> tuple[str, ...]:
    return tuple(DIALECTS)


def canonical_dialect(dialect: str | None) -> str:
    if not isinstance(dialect, str) or not dialect.strip():
        raise ValueError("SQL dialect must be selected explicitly")
    selected = ALIASES.get(dialect.lower(), dialect.lower())
    if selected not in DIALECTS or DIALECTS[selected]["status"] != "supported":
        raise ValueError("SQL dialect has no reviewed parser")
    return selected


def walk(root: BaseSegment) -> list[BaseSegment]:
    """A bounded iterative traversal avoids recursive source-shaped Python walks."""
    nodes: list[BaseSegment] = []
    pending = [root]
    while pending:
        node = pending.pop()
        nodes.append(node)
        if len(nodes) > MAX_SEGMENTS:
            raise ValueError("SQL syntax tree exceeds the segment limit")
        pending.extend(reversed(node.segments))
    return nodes


@cache
def _config(dialect: str) -> FluffConfig:
    # Constructor-only defaults plus explicit overrides: never from_root/from_path,
    # and never invoke a templater, dbt project, config file, or external process.
    config = FluffConfig(
        overrides={"dialect": dialect, "templater": "raw"}, ignore_local_config=True
    )
    if dialect == "tsql":
        # SQLFluff 4.5.0 incorrectly reserves DEFINITION, although SQL Server's
        # sys.sql_modules exposes this unquoted column. Correct only our copied
        # dialect; never modify source text, offsets or SQLFluff's global sets.
        # https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-sql-modules-transact-sql
        local_dialect = load_raw_dialect("tsql").copy_as("codespyglass_tsql")
        local_dialect.sets("reserved_keywords").discard("DEFINITION")
        local_dialect.sets("unreserved_keywords").add("DEFINITION")
        config.get_section("core")["dialect_obj"] = local_dialect.expand()
    return config


def parse(source: bytes, dialect: str | None = None) -> SqlDocument:
    selected = canonical_dialect(dialect)
    if len(source) > MAX_SOURCE_BYTES or b"\x00" in source:
        raise ValueError("SQL source is oversized or binary")
    try:
        content = source.decode("utf-8-sig")
        # Reject template source without rendering it; even benign unknown template
        # text cannot establish complete SQL measurements.
        if any(marker in content for marker in ("{{", "{%", "{#")):
            raise ValueError("SQL templates are not rendered")
        config = _config(selected)
        tokens, violations = Lexer(config=config).lex(content)
        if violations or len(tokens) > MAX_SEGMENTS:
            raise ValueError("SQL lexical coverage is unavailable")
        tree = Parser(config=config).parse(tokens)
        if tree is None:
            if not content.strip():
                return SqlDocument(selected, None, (), ())
            raise ValueError("SQL syntax coverage is unavailable")
        nodes = walk(tree)
        if any(node.is_type("unparsable", "unlexable") for node in nodes):
            raise ValueError("SQL contains unsupported or malformed syntax")
        # Statement wrappers can be nested in routines. Only the outer wrappers
        # count as statements; routine body syntax is explicitly not assessed.
        statements: list[BaseSegment] = []
        pending = [tree]
        while pending:
            node = pending.pop()
            if node.is_type("statement"):
                statements.append(node)
                continue
            pending.extend(reversed(node.segments))
        if len(statements) > MAX_STATEMENTS:
            raise ValueError("SQL statement count exceeds the limit")
        if any(node.is_code for node in nodes) and not statements:
            raise ValueError("SQL has no supported statement AST")
        routines = tuple(node for node in nodes if node.is_type(*ROUTINE_TYPES))
        return SqlDocument(
            selected,
            tree,
            tuple(statements),
            routines,
            any(
                node.is_type(*_PROCEDURAL_TYPES)
                or (selected != "tsql" and node.is_type("begin_end_block"))
                for node in nodes
            ),
        )
    except (UnicodeError, ValueError, RecursionError):
        raise ValueError("SQL source could not be assessed") from None
    except Exception:  # noqa: BLE001 - SQLFluff errors may contain source/connection literals
        raise ValueError("SQL parser could not assess the selected syntax") from None


def require_document(root: object) -> SqlDocument:
    if not isinstance(root, SqlDocument):
        raise TypeError("SQL metric requires a parsed SQL document")
    return root
