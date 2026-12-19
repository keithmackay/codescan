"""Choose a SQL dialect for the SQL pack: explicit selection, or a clearly dominant inference.

``.sql`` alone proves nothing about the dialect. This module looks only for strong,
local signals and reads no more than a bounded prefix of a bounded number of files:

* a database driver declared in a dependency manifest (``psycopg``, ``mysql2`` ...);
* a database server image in a compose file, Dockerfile or chart values file;
* dialect-only syntax in ``.sql`` files (``CREATE INDEX CONCURRENTLY``, ``AUTO_INCREMENT`` ...);
* a dialect-specific SQL file suffix (``.pgsql``, ``.tsql``, ``.plsql`` ...).

A dialect is used only when it clearly dominates every other candidate. Otherwise SQL is
left unparsed and the candidates are reported so the person can choose with
``--sql-dialect``. Nothing here runs project code or connects to a database.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from codespyglass.analyzers.inventory import FileInventory
from codespyglass.discovery import is_excluded_path
from codespyglass.languages.registry import PACK_IDS, language_for_suffix
from codespyglass.languages.source_origin import classify_source_origin
from codespyglass.models import Evidence, Finding

DialectBasis = Literal["explicit", "inferred", "ambiguous", "unselected", "not_applicable"]

# Signal weights. A single driver or server image is a strong signal on its own; one file
# of dialect-only syntax is weaker, so syntax needs several files to match one dependency.
DEPENDENCY_WEIGHT = 3
IMAGE_WEIGHT = 3
SUFFIX_WEIGHT = 3
SYNTAX_FILE_WEIGHT = 1
MAX_SYNTAX_POINTS = 6
# The leader must reach this score and at least this multiple of the runner-up.
MIN_INFERRED_SCORE = 3
DOMINANCE_RATIO = 2

MAX_SQL_FILES_READ = 400
MAX_SQL_BYTES_READ = 256 * 1024
MAX_CONFIG_BYTES = 1024 * 1024
MAX_EVIDENCE_PER_DIALECT = 6

FLAG_HINT = "--sql-dialect NAME (or --sql-dialect-for 'GLOB=NAME' per path)"

# Package names are compared case-insensitively, with "_" and "." folded to "-".
_DRIVERS: dict[str, tuple[str, ...]] = {
    "postgres": (
        "pg",
        "postgres",
        "node-postgres",
        "pg-promise",
        "pg-pool",
        "@neondatabase/serverless",
        "@vercel/postgres",
        "psycopg",
        "psycopg2",
        "psycopg2-binary",
        "psycopg-binary",
        "psycopg-pool",
        "asyncpg",
        "pg8000",
        "github.com/jackc/pgx",
        "github.com/jackc/pgx/v4",
        "github.com/jackc/pgx/v5",
        "github.com/lib/pq",
        "tokio-postgres",
        "npgsql",
        "npgsql.entityframeworkcore.postgresql",
        "org.postgresql:postgresql",
        "org.postgresql:r2dbc-postgresql",
    ),
    "mysql": (
        "mysql",
        "mysql2",
        "mysqlclient",
        "pymysql",
        "mysql-connector-python",
        "aiomysql",
        "github.com/go-sql-driver/mysql",
        "mysql-async",
        "mysql-data",
        "mysqlconnector",
        "pomelo-entityframeworkcore-mysql",
        "mysql:mysql-connector-java",
        "com.mysql:mysql-connector-j",
    ),
    "mariadb": ("mariadb", "org.mariadb.jdbc:mariadb-java-client"),
    "sqlite": (
        "sqlite3",
        "better-sqlite3",
        "aiosqlite",
        "rusqlite",
        "github.com/mattn/go-sqlite3",
        "modernc.org/sqlite",
        "microsoft-data-sqlite",
        "org.xerial:sqlite-jdbc",
    ),
    "tsql": (
        "mssql",
        "tedious",
        "pymssql",
        "github.com/denisenkom/go-mssqldb",
        "github.com/microsoft/go-mssqldb",
        "tiberius",
        "microsoft-data-sqlclient",
        "system-data-sqlclient",
        "microsoft-entityframeworkcore-sqlserver",
        "com.microsoft.sqlserver:mssql-jdbc",
        "tiny-tds",
    ),
    "oracle": (
        "oracledb",
        "cx-oracle",
        "github.com/godror/godror",
        "github.com/sijms/go-ora",
        "github.com/sijms/go-ora/v2",
        "oracle-manageddataaccess",
        "oracle-manageddataaccess-core",
        "com.oracle.database.jdbc:ojdbc8",
        "com.oracle.database.jdbc:ojdbc11",
        "ruby-oci8",
    ),
    "bigquery": (
        "google-cloud-bigquery",
        "@google-cloud/bigquery",
        "cloud.google.com/go/bigquery",
        "gcp-bigquery-client",
    ),
    "snowflake": (
        "snowflake-connector-python",
        "snowflake-sdk",
        "snowflake-sqlalchemy",
        "github.com/snowflakedb/gosnowflake",
        "net.snowflake:snowflake-jdbc",
    ),
    "redshift": (
        "redshift-connector",
        "sqlalchemy-redshift",
        "com.amazon.redshift:redshift-jdbc42",
    ),
    "databricks": (
        "databricks-sql-connector",
        "@databricks/sql",
        "github.com/databricks/databricks-sql-go",
    ),
    "sparksql": ("pyspark",),
    "teradata": ("teradatasql", "teradatasqlalchemy"),
    "db2": ("ibm-db", "ibm-db-sa", "com.ibm.db2:jcc"),
}
# Multi-database crates whose dialect is chosen by a Cargo feature.
_FEATURE_CRATES = frozenset({"sqlx", "diesel", "sea-orm", "sea-query"})
_FEATURE_DIALECTS = {
    "postgres": "postgres",
    "postgresql": "postgres",
    "sqlx-postgres": "postgres",
    "mysql": "mysql",
    "sqlx-mysql": "mysql",
    "sqlite": "sqlite",
    "sqlx-sqlite": "sqlite",
    "mssql": "tsql",
}


def _fold(name: str) -> str:
    return re.sub(r"[_.]+", "-", name.strip().lower()) if ":" not in name else name.lower()


_DRIVER_INDEX = {_fold(name): dialect for dialect, names in _DRIVERS.items() for name in names}

# Server images: matched against the repository part of an image reference.
_IMAGES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("postgres", re.compile(r"(?:^|/)(?:postgres|postgresql|postgis|timescaledb[\w-]*)$")),
    ("mysql", re.compile(r"(?:^|/)(?:mysql|mysql-server|percona(?:-server)?)$")),
    ("mariadb", re.compile(r"(?:^|/)mariadb$")),
    ("tsql", re.compile(r"(?:^|/)(?:mssql/server|mssql-server[\w-]*|azure-sql-edge)$")),
    (
        "oracle",
        re.compile(r"(?:^|/)(?:oracle-xe|oracle-free|database/(?:free|express|enterprise))$"),
    ),
    ("db2", re.compile(r"(?:^|/)db2(?:-community)?$")),
)
_IMAGE_REFERENCE = re.compile(
    r"""(?:^\s*FROM\s+(?:--platform=\S+\s+)?|\bimage:\s*|\brepository:\s*)["']?([\w./-]+)""",
    re.IGNORECASE | re.MULTILINE,
)

# Dialect-only syntax. Each pattern should be rare or invalid in the other dialects.
_SYNTAX: dict[str, tuple[tuple[str, re.Pattern[str]], ...]] = {
    "postgres": (
        ("CREATE INDEX CONCURRENTLY", re.compile(r"\bINDEX\s+CONCURRENTLY\b", re.IGNORECASE)),
        ("jsonb type", re.compile(r"\bjsonb\b", re.IGNORECASE)),
        ("$n placeholders", re.compile(r"(?<![\w$])\$[1-9]\d*\b")),
        ("DO $$ block", re.compile(r"\bDO\s+\$\$", re.IGNORECASE)),
        ("LANGUAGE plpgsql", re.compile(r"\bLANGUAGE\s+'?plpgsql\b", re.IGNORECASE)),
        (
            "::type casts",
            re.compile(
                r"\w::(?:int|integer|bigint|text|uuid|jsonb?|date|"
                r"timestamptz|timestamp|numeric|regclass|boolean)\b",
                re.IGNORECASE,
            ),
        ),
        (
            "SERIAL column type",
            re.compile(
                r"\w\s+(?:BIG|SMALL)?SERIAL\b\s*(?:,|\)|PRIMARY\b|NOT\b|UNIQUE\b)", re.IGNORECASE
            ),
        ),
        ("CREATE EXTENSION", re.compile(r"\bCREATE\s+EXTENSION\b", re.IGNORECASE)),
    ),
    "mysql": (
        ("ENGINE=InnoDB", re.compile(r"\bENGINE\s*=\s*(?:InnoDB|MyISAM)\b", re.IGNORECASE)),
        ("AUTO_INCREMENT", re.compile(r"\bAUTO_INCREMENT\b", re.IGNORECASE)),
        (
            "UNSIGNED integers",
            re.compile(r"\b(?:INT|INTEGER|BIGINT|TINYINT)\b[^,;]*\bUNSIGNED\b", re.IGNORECASE),
        ),
    ),
    "sqlite": (
        ("AUTOINCREMENT", re.compile(r"\bAUTOINCREMENT\b", re.IGNORECASE)),
        ("PRAGMA", re.compile(r"^\s*PRAGMA\s+\w+", re.IGNORECASE | re.MULTILINE)),
        ("WITHOUT ROWID", re.compile(r"\bWITHOUT\s+ROWID\b", re.IGNORECASE)),
    ),
    "tsql": (
        ("GO batch separator", re.compile(r"^\s*GO\s*;?\s*$", re.IGNORECASE | re.MULTILINE)),
        ("NVARCHAR(MAX)", re.compile(r"\bN?VARCHAR\s*\(\s*MAX\s*\)", re.IGNORECASE)),
        ("IDENTITY(1,1)", re.compile(r"\bIDENTITY\s*\(\s*\d+\s*,\s*\d+\s*\)", re.IGNORECASE)),
        ("SET NOCOUNT ON", re.compile(r"\bSET\s+NOCOUNT\s+ON\b", re.IGNORECASE)),
        ("[dbo] schema", re.compile(r"\[dbo\]", re.IGNORECASE)),
    ),
    "oracle": (
        ("VARCHAR2", re.compile(r"\bN?VARCHAR2\b", re.IGNORECASE)),
        ("FROM DUAL", re.compile(r"\bFROM\s+DUAL\b", re.IGNORECASE)),
        ("CREATE PACKAGE", re.compile(r"\bCREATE\s+(?:OR\s+REPLACE\s+)?PACKAGE\b", re.IGNORECASE)),
        ("SYSDATE", re.compile(r"\bSYSDATE\b", re.IGNORECASE)),
    ),
    "bigquery": (
        ("SAFE_CAST", re.compile(r"\bSAFE_CAST\s*\(", re.IGNORECASE)),
        ("`project.dataset.table`", re.compile(r"`[\w-]+\.[\w-]+\.[\w-]+`")),
    ),
    "snowflake": (
        (
            "CREATE WAREHOUSE",
            re.compile(r"\bCREATE\s+(?:OR\s+REPLACE\s+)?WAREHOUSE\b", re.IGNORECASE),
        ),
        (
            "COPY INTO from stage",
            re.compile(r"\bCOPY\s+INTO\b[^;]*\bFROM\s+@", re.IGNORECASE | re.DOTALL),
        ),
        ("VARIANT type", re.compile(r"\w\s+VARIANT\s*(?:,|\)|NOT\b|NULL\b)", re.IGNORECASE)),
    ),
    "redshift": (
        ("DISTKEY/SORTKEY", re.compile(r"\b(?:DISTKEY|SORTKEY|DISTSTYLE)\b", re.IGNORECASE)),
    ),
    "databricks": (
        ("USING DELTA", re.compile(r"\bUSING\s+DELTA\b", re.IGNORECASE)),
        ("ZORDER BY", re.compile(r"\bZORDER\s+BY\b", re.IGNORECASE)),
    ),
    "teradata": (("MULTISET TABLE", re.compile(r"\bMULTISET\s+TABLE\b", re.IGNORECASE)),),
}
_SUFFIX_DIALECTS = {
    ".pgsql": "postgres",
    ".psql": "postgres",
    ".tsql": "tsql",
    ".pls": "oracle",
    ".plsql": "oracle",
    ".pks": "oracle",
    ".pkb": "oracle",
}


@dataclass(frozen=True)
class SqlDialectSelection:
    """The dialect handed to the SQL pack, and why."""

    dialect: str | None
    basis: DialectBasis
    evidence: tuple[str, ...] = ()
    candidates: tuple[tuple[str, int], ...] = ()
    sql_files: int = 0
    unselected_files: int = 0

    def describe(self) -> str:
        """One sentence for analyzer messages and reports."""
        if self.basis == "explicit":
            return (
                f"SQL dialect {self.dialect} selected explicitly."
                if self.dialect
                else "SQL dialect selected per path with --sql-dialect-for."
            )
        if self.basis == "inferred":
            return (
                f"SQL dialect {self.dialect} inferred (not selected) from: "
                + "; ".join(self.evidence)
                + f". Override with {FLAG_HINT}."
            )
        if self.basis == "not_applicable":
            return "No SQL files in scope; no dialect needed."
        unparsed = f"{self.unselected_files} of {self.sql_files} SQL file(s) not parsed"
        if self.basis == "ambiguous":
            seen = ", ".join(f"{dialect} (score {score})" for dialect, score in self.candidates)
            return (
                f"{unparsed}: no SQL dialect selected and the signals are too weak or do not single one out "
                f"(candidates seen: {seen}). Set {FLAG_HINT}."
            )
        return (
            f"{unparsed}: no SQL dialect selected and no driver, server image or dialect-only "
            f"syntax was found to infer one. Set {FLAG_HINT}."
        )


@dataclass
class _Tally:
    scores: dict[str, int] = field(default_factory=dict)
    evidence: dict[str, list[str]] = field(default_factory=dict)
    syntax_files: dict[str, int] = field(default_factory=dict)

    def add(self, dialect: str, weight: int, detail: str) -> None:
        notes = self.evidence.setdefault(dialect, [])
        if detail in notes:
            return
        notes.append(detail)
        self.scores[dialect] = self.scores.get(dialect, 0) + weight


def _is_sql(path: str) -> bool:
    return "sql" in PACK_IDS and language_for_suffix(PurePosixPath(path).suffix) == "sql"


def _project_owned(path: str) -> bool:
    origin, _ = classify_source_origin(path)
    return origin not in {"generated", "vendor"}


def _read_text(root: Path, relative: str, limit: int) -> str | None:
    from codespyglass.languages.runner import _read_source  # shared safe, no-symlink reader

    try:
        return _read_source(root, relative)[:limit].decode("utf-8", errors="replace")
    except OSError:
        return None


def _requirement_names(lines: Iterable[str]) -> list[str]:
    names = []
    for line in lines:
        match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9_.-]*)", line.split("#", 1)[0])
        if match:
            names.append(match.group(1))
    return names


def _package_json(text: str) -> list[str]:
    data = json.loads(text)
    if not isinstance(data, dict):
        return []
    names: list[str] = []
    for section in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        block = data.get(section)
        if isinstance(block, dict):
            names.extend(key for key in block if isinstance(key, str))
    return names


def _toml_tables(data: Mapping[str, Any], *paths: tuple[str, ...]) -> list[Any]:
    found = []
    for path in paths:
        node: Any = data
        for key in path:
            node = node.get(key) if isinstance(node, Mapping) else None
        if node is not None:
            found.append(node)
    return found


def _pyproject(text: str) -> list[str]:
    data = tomllib.loads(text)
    names: list[str] = []
    for node in _toml_tables(data, ("project", "dependencies")):
        names.extend(_requirement_names(item for item in node if isinstance(item, str)))
    for table in _toml_tables(data, ("project", "optional-dependencies"), ("dependency-groups",)):
        if isinstance(table, Mapping):
            for group in table.values():
                if isinstance(group, list):
                    names.extend(_requirement_names(i for i in group if isinstance(i, str)))
    for table in _toml_tables(
        data,
        ("tool", "poetry", "dependencies"),
        ("tool", "poetry", "dev-dependencies"),
    ):
        if isinstance(table, Mapping):
            names.extend(str(key) for key in table)
    groups = _toml_tables(data, ("tool", "poetry", "group"))
    for group_table in groups:
        if isinstance(group_table, Mapping):
            for group in group_table.values():
                deps = group.get("dependencies") if isinstance(group, Mapping) else None
                if isinstance(deps, Mapping):
                    names.extend(str(key) for key in deps)
    return names


def _pipfile(text: str) -> list[str]:
    data = tomllib.loads(text)
    return [
        str(key)
        for table in _toml_tables(data, ("packages",), ("dev-packages",))
        if isinstance(table, Mapping)
        for key in table
    ]


def _cargo(text: str) -> list[str]:
    data = tomllib.loads(text)
    names: list[str] = []
    for table in _toml_tables(
        data, ("dependencies",), ("dev-dependencies",), ("workspace", "dependencies")
    ):
        if not isinstance(table, Mapping):
            continue
        for crate, spec in table.items():
            names.append(str(crate))
            features = spec.get("features") if isinstance(spec, Mapping) else None
            if str(crate) in _FEATURE_CRATES and isinstance(features, list):
                names.extend(
                    f"{crate}[{feature}]" for feature in features if isinstance(feature, str)
                )
    return names


def _go_mod(text: str) -> list[str]:
    return re.findall(r"^\s*(?:require\s+)?([\w.-]+\.[\w./-]+)\s+v\S+", text, re.MULTILINE)


def _gemfile(text: str) -> list[str]:
    return re.findall(r"""^\s*gem\s+["']([\w.-]+)["']""", text, re.MULTILINE)


def _csproj(text: str) -> list[str]:
    return re.findall(r"""<PackageReference\s+(?:Include|Update)=["']([^"']+)["']""", text)


def _maven(text: str) -> list[str]:
    pairs = re.findall(
        r"<groupId>\s*([\w.-]+)\s*</groupId>\s*<artifactId>\s*([\w.-]+)\s*</artifactId>", text
    )
    return [f"{group}:{artifact}" for group, artifact in pairs]


def _gradle(text: str) -> list[str]:
    pairs = re.findall(r"""["']([\w.-]+):([\w.-]+)(?::[^"']*)?["']""", text)
    return [f"{group}:{artifact}" for group, artifact in pairs]


_MANIFESTS: tuple[tuple[Callable[[str], bool], Callable[[str], list[str]]], ...] = (
    (lambda name: name == "package.json", _package_json),
    (lambda name: name == "pyproject.toml", _pyproject),
    (lambda name: name == "pipfile", _pipfile),
    (
        lambda name: name.startswith("requirements") and name.endswith(".txt"),
        lambda text: _requirement_names(text.splitlines()),
    ),
    (lambda name: name == "cargo.toml", _cargo),
    (lambda name: name == "go.mod", _go_mod),
    (lambda name: name == "gemfile", _gemfile),
    (lambda name: name.endswith((".csproj", ".fsproj", ".vbproj")), _csproj),
    (lambda name: name == "pom.xml", _maven),
    (lambda name: name in {"build.gradle", "build.gradle.kts"}, _gradle),
)


def _driver_dialect(name: str) -> str | None:
    feature = re.fullmatch(r"([\w-]+)\[([\w-]+)\]", name)
    if feature:
        return _FEATURE_DIALECTS.get(feature.group(2).lower())
    folded = _fold(name)
    if folded in _DRIVER_INDEX:
        return _DRIVER_INDEX[folded]
    # Java coordinates with a versioned artifact suffix (ojdbc10, mssql-jdbc ...).
    return next(
        (
            dialect
            for key, dialect in _DRIVER_INDEX.items()
            if ":" in key and folded.startswith(key)
        ),
        None,
    )


def _dependency_signals(root: Path, paths: Sequence[str], tally: _Tally) -> None:
    for path in paths:
        name = PurePosixPath(path).name.lower()
        parser = next((parse for match, parse in _MANIFESTS if match(name)), None)
        if parser is None:
            continue
        text = _read_text(root, path, MAX_CONFIG_BYTES)
        if text is None:
            continue
        try:
            names = parser(text)
        except (ValueError, TypeError, tomllib.TOMLDecodeError):
            continue
        for package in names:
            dialect = _driver_dialect(package)
            if dialect:
                tally.add(dialect, DEPENDENCY_WEIGHT, f"driver {package} in {path}")


def _is_image_file(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    suffix = PurePosixPath(path).suffix.lower()
    return (
        name.startswith("dockerfile")
        or suffix == ".dockerfile"
        or suffix in {".yaml", ".yml"}
        and any(word in name for word in ("compose", "values", "docker"))
    )


def _image_signals(root: Path, paths: Sequence[str], tally: _Tally) -> None:
    for path in paths:
        if not _is_image_file(path):
            continue
        text = _read_text(root, path, MAX_CONFIG_BYTES)
        if text is None:
            continue
        for reference in _IMAGE_REFERENCE.findall(text):
            head, _, last = reference.split("@", 1)[0].rpartition("/")
            repository = (f"{head}/" if head else "") + last.split(":", 1)[0]
            repository = repository.lower()
            for dialect, pattern in _IMAGES:
                if pattern.search(repository):
                    tally.add(dialect, IMAGE_WEIGHT, f"{repository} image in {path}")


_SQL_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)


def _syntax_signals(root: Path, sql_paths: Sequence[str], tally: _Tally) -> None:
    labels: dict[str, dict[str, int]] = {}
    files: dict[str, int] = {}
    for path in sql_paths[:MAX_SQL_FILES_READ]:
        suffix = PurePosixPath(path).suffix.lower()
        if suffix in _SUFFIX_DIALECTS:
            tally.add(_SUFFIX_DIALECTS[suffix], SUFFIX_WEIGHT, f"{suffix} file suffix")
        text = _read_text(root, path, MAX_SQL_BYTES_READ)
        if text is None:
            continue
        text = _SQL_COMMENT.sub(" ", text)
        for dialect, patterns in _SYNTAX.items():
            matched = [label for label, pattern in patterns if pattern.search(text)]
            if not matched:
                continue
            files[dialect] = files.get(dialect, 0) + 1
            counts = labels.setdefault(dialect, {})
            for label in matched:
                counts[label] = counts.get(label, 0) + 1
    for dialect, count in files.items():
        tally.scores[dialect] = tally.scores.get(dialect, 0) + min(
            MAX_SYNTAX_POINTS, count * SYNTAX_FILE_WEIGHT
        )
        ordered = sorted(labels[dialect].items(), key=lambda item: (-item[1], item[0]))
        tally.evidence.setdefault(dialect, []).append(
            f"dialect-only SQL syntax in {count} file(s): "
            + ", ".join(f"{label} ({hits})" for label, hits in ordered)
        )


def infer_sql_dialect(root: Path, items: Sequence[FileInventory]) -> SqlDialectSelection:
    """Score every strong signal; return the dominant dialect or the candidates."""
    paths = [item.path for item in items if not item.is_binary and _project_owned(item.path)]
    sql_paths = sorted(path for path in paths if _is_sql(path))
    tally = _Tally()
    _dependency_signals(root, paths, tally)
    _image_signals(root, paths, tally)
    _syntax_signals(root, sql_paths, tally)
    ranked = sorted(tally.scores.items(), key=lambda item: (-item[1], item[0]))
    total_sql = sum(_is_sql(item.path) for item in items)
    if not ranked:
        return SqlDialectSelection(None, "unselected", (), (), total_sql, total_sql)
    leader, score = ranked[0]
    runner_up = ranked[1][1] if len(ranked) > 1 else 0
    if score >= MIN_INFERRED_SCORE and score >= DOMINANCE_RATIO * runner_up:
        evidence = tuple(tally.evidence[leader][:MAX_EVIDENCE_PER_DIALECT])
        return SqlDialectSelection(leader, "inferred", evidence, tuple(ranked), total_sql, 0)
    evidence = tuple(
        f"{dialect}: {note}" for dialect, _ in ranked for note in tally.evidence[dialect][:2]
    )
    return SqlDialectSelection(None, "ambiguous", evidence, tuple(ranked), total_sql, total_sql)


def select_sql_dialect(
    root: Path,
    items: Sequence[FileInventory],
    *,
    explicit: str | None,
    overrides: tuple[tuple[str, str], ...] = (),
) -> SqlDialectSelection:
    """An explicit dialect always wins; inference runs only for SQL nothing else covers."""
    sql_paths = [item.path for item in items if _is_sql(item.path)]
    if not sql_paths:
        return SqlDialectSelection(explicit, "explicit" if explicit else "not_applicable")
    if explicit:
        return SqlDialectSelection(explicit, "explicit", sql_files=len(sql_paths))
    uncovered = [
        path
        for path in sql_paths
        if not any(is_excluded_path(path, (pattern,)) for pattern, _ in overrides)
    ]
    if not uncovered:
        return SqlDialectSelection(None, "explicit", sql_files=len(sql_paths))
    inferred = infer_sql_dialect(root, items)
    unselected = 0 if inferred.basis == "inferred" else len(uncovered)
    return SqlDialectSelection(
        inferred.dialect,
        inferred.basis,
        inferred.evidence,
        inferred.candidates,
        len(sql_paths),
        unselected,
    )


def selection_findings(selection: SqlDialectSelection) -> list[Finding]:
    """A reviewable record of an inferred dialect, or of SQL left unparsed and why."""
    if selection.basis == "inferred":
        return [
            Finding(
                "SQL-DIALECT-INFERRED-001",
                "code_quality",
                f"SQL dialect inferred as {selection.dialect}",
                selection.describe(),
                confidence="medium",
                evidence=[
                    Evidence("sql_dialect_signal", None, note) for note in selection.evidence
                ],
                limitations=[
                    (
                        "Inferred from drivers, server images, file suffixes and dialect-only syntax; "
                        "a file written for another dialect may fail to parse and is reported as "
                        "unparsed, never measured under the wrong grammar."
                    )
                ],
            )
        ]
    if selection.basis in {"ambiguous", "unselected"} and selection.unselected_files:
        return [
            Finding(
                "SQL-DIALECT-UNSELECTED-001",
                "code_quality",
                "SQL was not analysed: no dialect selected",
                selection.describe(),
                severity="low",
                confidence="high",
                evidence=[
                    Evidence("sql_dialect_signal", None, note) for note in selection.evidence
                ],
                limitations=[
                    (
                        "SQL statement, schema and SQL security metrics are unavailable for the "
                        "unparsed files; their absence is not evidence of clean SQL."
                    )
                ],
            )
        ]
    return []


def scope_dialect_text(
    dialect: str | None,
    basis: str,
    evidence: Sequence[str] = (),
    candidates: Sequence[Sequence[Any]] = (),
) -> str:
    """The scan-scope line for reports: the dialect, how it was chosen, and its basis."""
    if basis == "inferred":
        return f"{dialect} (inferred from: {'; '.join(evidence)})"
    if basis == "explicit":
        return f"{dialect} (explicit)" if dialect else "per-path overrides only (explicit)"
    if basis == "ambiguous":
        seen = ", ".join(f"{row[0]} (score {row[1]})" for row in candidates)
        return f"not selected; signals were ambiguous ({seen}); set {FLAG_HINT}"
    if basis == "unselected":
        return f"not selected; no signal to infer one; set {FLAG_HINT}"
    return "not needed (no SQL files)"


def brief_coverage_gaps(scope: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Code-health notes for the executive brief when SQL was left unparsed."""
    basis = str(scope.get("sql_dialect_basis") or "")
    if basis not in {"ambiguous", "unselected"}:
        return []
    return [
        {
            "area": "code",
            "title": "SQL was not analysed",
            "current": "SQL files were not parsed because no SQL dialect was selected: "
            + scope_dialect_text(
                None,
                basis,
                scope.get("sql_dialect_evidence") or (),
                scope.get("sql_dialect_candidates") or (),
            )
            + ".",
            "target": "Every SQL file parses under an explicitly selected or clearly inferred "
            "dialect, so SQL statement, schema and security checks can run.",
        }
    ]
