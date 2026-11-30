"""Authored SQL fixtures assert AST metrics independently of generated output."""

from dataclasses import asdict
from pathlib import Path

import pytest

from codescan.languages.sql.metrics import PROCEDURAL_REASON, measure
from codescan.languages.sql.parser import DIALECTS, MAX_SOURCE_BYTES, canonical_dialect, parse
from codescan.languages.sql.security import find_signals

FIXTURES = Path(__file__).parents[1] / "fixtures" / "languages" / "sql"
SUPPORTED = tuple(key for key, value in DIALECTS.items() if value["status"] == "supported")


@pytest.mark.parametrize("dialect", SUPPORTED)
def test_portable_sql_shape_is_identical_in_all_supported_dialects(dialect):
    source = (FIXTURES / "portable.sql").read_bytes()
    document = parse(source, dialect)
    assert {value.metric_id: value.value for value in measure(document, source)} == {
        "sql.statements.count": 2,
        "sql.query.joins.count": 1,
        "sql.query.subqueries.count": 1,
        "sql.schema.tables.count": 1,
        "sql.schema.constraints.count": 2,
        "sql.routines.count": 0,
    }
    assert all(value.status == "completed" for value in measure(document, source))
    assert find_signals(document, source) == []


def test_rule_locations_are_numeric_without_source_or_identifier_output():
    source = (FIXTURES / "positive.sql").read_bytes()
    document = parse(source, "postgres")
    assert [asdict(signal) for signal in find_signals(document, source)] == [
        {"rule_id": "SEC-SQL-WRITE-NO-WHERE-001", "line": 1},
        {"rule_id": "SEC-SQL-WRITE-NO-WHERE-001", "line": 2},
        {"rule_id": "SEC-SQL-GRANT-PUBLIC-001", "line": 3},
    ]
    values = repr(measure(document, source)) + repr(find_signals(document, source)) + repr(document)
    assert "records" not in values
    assert "owner_id" not in values
    assert "DELETE FROM" not in values


def test_comments_literals_scoped_writes_and_private_roles_are_negative():
    source = (FIXTURES / "negative.sql").read_bytes()
    assert find_signals(parse(source, "postgres"), source) == []


@pytest.mark.parametrize("dialect", [None, "", "unknown", "hana", "sybase"])
def test_dialect_must_be_explicit_and_have_a_reviewed_parser(dialect):
    with pytest.raises(ValueError):
        parse(b"SELECT 1;", dialect)


@pytest.mark.parametrize("dialect", SUPPORTED)
def test_malformed_source_never_becomes_measured_zero(dialect):
    with pytest.raises(ValueError):
        parse((FIXTURES / "malformed.sql").read_bytes(), dialect)


@pytest.mark.parametrize("dialect", SUPPORTED)
def test_selected_write_rule_is_supported_in_every_dialect(dialect):
    source = b"DELETE FROM records;\nUPDATE records SET id = 1;"
    assert [signal.rule_id for signal in find_signals(parse(source, dialect), source)] == [
        "SEC-SQL-WRITE-NO-WHERE-001",
        "SEC-SQL-WRITE-NO-WHERE-001",
    ]
    source = b"DELETE FROM records WHERE id = 1;\nUPDATE records SET id = 1 WHERE id = 2;"
    assert find_signals(parse(source, dialect), source) == []


@pytest.mark.parametrize(
    "dialect,filename",
    [
        ("postgres", "postgres_routine.sql"),
        ("oracle", "oracle_routine.sql"),
        ("tsql", "tsql_routine.sql"),
    ],
)
def test_procedural_envelopes_do_not_claim_body_analysis(dialect, filename):
    source = (FIXTURES / filename).read_bytes()
    document = parse(source, dialect)
    values = {value.metric_id: value for value in measure(document, source)}
    assert values["sql.statements.count"].value == 1
    assert values["sql.routines.count"].value == 1
    assert values["sql.query.joins.count"].status == "partial"
    assert values["sql.query.joins.count"].value is None
    assert values["security.code.candidates"].status == "partial"
    assert values["security.code.candidates"].reason == PROCEDURAL_REASON
    assert find_signals(document, source) == []


@pytest.mark.parametrize(
    "source",
    [
        b"SELECT '{{ execute_private_code() }}';",
        b"{% dangerous %} SELECT 1;",
        b"{# comment #} SELECT 1;",
        b"SELECT '\xff';",
        b"SELECT '\x00';",
        b" " * (MAX_SOURCE_BYTES + 1),
    ],
)
def test_templates_invalid_encoding_binary_and_oversize_are_unavailable(source):
    with pytest.raises(ValueError):
        parse(source, "postgres")


def test_empty_and_comment_only_files_are_completed_zero_measurements():
    for source in (b"", b"-- no SQL\n", b"/* DELETE FROM records; */"):
        assert all(value.value == 0 for value in measure(parse(source, "postgres"), source))
        assert find_signals(parse(source, "postgres"), source) == []


def test_raw_parser_does_not_discover_target_configuration(monkeypatch, tmp_path):
    from sqlfluff.core import FluffConfig

    def unexpected_discovery(*_args, **_kwargs):
        raise AssertionError("target config discovery must not run")

    (tmp_path / ".sqlfluff").write_text("[sqlfluff]\ntemplater = python\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(FluffConfig, "from_root", unexpected_discovery)
    monkeypatch.setattr(FluffConfig, "from_path", unexpected_discovery)
    assert measure(parse(b"SELECT 1;", "postgres"), b"")[0].value == 1


def test_parser_failures_do_not_echo_private_literals(capsys, caplog):
    source = b"SELECT (PRIVATE_SQL_FIXTURE_MARKER;"
    with pytest.raises(ValueError) as error:
        parse(source, "postgres")
    assert "PRIVATE_SQL_FIXTURE_MARKER" not in str(error.value)
    output = capsys.readouterr()
    assert "PRIVATE_SQL_FIXTURE_MARKER" not in output.out + output.err + caplog.text


def test_dialect_aliases_are_explicitly_canonicalized():
    assert canonical_dialect("PostgreSQL") == "postgres"
    assert canonical_dialect("PLPGSQL") == "postgres"
    assert canonical_dialect("mssql") == "tsql"
    assert canonical_dialect("plsql") == "oracle"
    assert canonical_dialect("spark") == "sparksql"


def test_query_nesting_counts_bracketed_queries_not_arithmetic_or_string_keywords():
    source = (
        b"WITH q AS (SELECT 1 AS id) SELECT (1 + 2) FROM q WHERE EXISTS (SELECT 'JOIN (SELECT 2)');"
    )
    values = {value.metric_id: value.value for value in measure(parse(source, "postgres"), source)}
    assert values["sql.statements.count"] == 1
    assert values["sql.query.subqueries.count"] == 2
    assert values["sql.query.joins.count"] == 0


@pytest.mark.parametrize(
    "dialect,source",
    [
        ("tsql", "SELECT TOP (1) [id] FROM [records];"),
        ("postgres", "SELECT '1'::integer;"),
        ("mysql", "SELECT `id` FROM `records` LIMIT 1;"),
        ("mariadb", "SELECT `id` FROM `records` LIMIT 1;"),
        ("oracle", "SELECT NVL(id, 0) FROM records FETCH FIRST 1 ROWS ONLY;"),
        ("sqlite", "PRAGMA table_info(records);"),
        ("snowflake", "SELECT id FROM records QUALIFY ROW_NUMBER() OVER (ORDER BY id)=1;"),
        ("bigquery", "SELECT id FROM `dataset.records` QUALIFY ROW_NUMBER() OVER (ORDER BY id)=1;"),
        ("databricks", "SELECT * EXCEPT (id) FROM records;"),
        ("sparksql", "SELECT id FROM records DISTRIBUTE BY id;"),
        ("redshift", "SELECT id FROM records LIMIT 1;"),
        ("db2", "SELECT id FROM records FETCH FIRST 1 ROW ONLY;"),
        ("teradata", "SELECT TOP 1 id FROM records;"),
    ],
)
def test_selected_dialect_syntax_is_accepted_without_generic_fallback(dialect, source):
    data = source.encode()
    document = parse(data, dialect)
    assert document.dialect == dialect
    assert measure(document, data)[0].value == 1
    assert find_signals(document, data) == []


@pytest.mark.parametrize("dialect", SUPPORTED)
def test_default_and_nullability_clauses_are_normalized_between_dialects(dialect):
    source = b"CREATE TABLE records (id INT DEFAULT 1, owner_id INT NOT NULL);"
    values = {value.metric_id: value.value for value in measure(parse(source, dialect), source)}
    assert values["sql.schema.constraints.count"] == 2
