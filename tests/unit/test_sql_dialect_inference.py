"""SQL dialect inference: use only a clearly dominant dialect, say why, never override a choice."""

import json
from pathlib import Path

from codespyglass.analyzers.inventory import FileInventory
from codespyglass.cli import main
from codespyglass.insights.brief import build_brief
from codespyglass.sql_dialect_inference import (
    brief_coverage_gaps,
    infer_sql_dialect,
    select_sql_dialect,
    selection_findings,
)

POSTGRES_MIGRATION = """\
CREATE TABLE accounts (id BIGSERIAL PRIMARY KEY, profile jsonb NOT NULL);
CREATE INDEX CONCURRENTLY accounts_profile ON accounts USING gin (profile);
"""
POSTGRES_QUERY = "SELECT id FROM accounts WHERE id = $1 AND created::date > now()::date;\n"


def _write(root: Path, files: dict[str, str]) -> list[FileInventory]:
    items = []
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        items.append(FileInventory(relative, "", 1, 0, 1, len(text.encode())))
    return items


def _scan(project: Path, output: Path, *options: str) -> dict:
    assert main(["scan", str(project), "--minimal", "--output", str(output), *options]) == 0
    return json.loads((output / "results.json").read_text(encoding="utf-8"))


def test_dominant_postgres_signals_are_inferred_with_their_basis(tmp_path):
    items = _write(
        tmp_path,
        {
            "requirements.txt": "psycopg2-binary==2.9.9\nflask\n",
            "package.json": json.dumps({"dependencies": {"pg": "^8.11.0"}}),
            "docker-compose.yml": "services:\n  db:\n    image: postgres:16-alpine\n",
            "db/001_init.sql": POSTGRES_MIGRATION,
            "db/queries.sql": POSTGRES_QUERY,
        },
    )
    selection = infer_sql_dialect(tmp_path, items)
    assert selection.basis == "inferred"
    assert selection.dialect == "postgres"
    joined = " | ".join(selection.evidence)
    assert "driver psycopg2-binary in requirements.txt" in joined
    assert "driver pg in package.json" in joined
    assert "postgres image in docker-compose.yml" in joined
    assert "CREATE INDEX CONCURRENTLY" in joined and "jsonb type" in joined
    assert "inferred (not selected)" in selection.describe()
    assert "--sql-dialect" in selection.describe()
    (finding,) = selection_findings(selection)
    assert finding.id == "SQL-DIALECT-INFERRED-001"
    assert finding.evidence


def test_other_dialects_and_ecosystems_are_recognised(tmp_path):
    cases = {
        "mysql": {"go.mod": "module x\n\nrequire github.com/go-sql-driver/mysql v1.8.1\n"},
        "tsql": {
            "app/App.csproj": '<Project><PackageReference Include="Microsoft.Data.SqlClient" '
            'Version="5.2.0" /></Project>'
        },
        "sqlite": {
            "Cargo.toml": '[dependencies]\nsqlx = { version = "0.7", features = '
            '["runtime-tokio", "sqlite"] }\n'
        },
        "oracle": {"Dockerfile": "FROM gvenzl/oracle-xe:21-slim\n"},
    }
    for dialect, files in cases.items():
        root = tmp_path / dialect
        root.mkdir()
        items = _write(root, {**files, "schema.sql": "SELECT 1;\n"})
        selection = infer_sql_dialect(root, items)
        assert (selection.basis, selection.dialect) == ("inferred", dialect), selection


def test_ambiguous_signals_leave_sql_unparsed_and_name_the_candidates(tmp_path):
    items = _write(
        tmp_path,
        {
            "requirements.txt": "psycopg2==2.9.9\nPyMySQL==1.1.0\n",
            "schema.sql": "CREATE TABLE t (id INT);\n",
        },
    )
    selection = select_sql_dialect(tmp_path, items, explicit=None)
    assert selection.basis == "ambiguous"
    assert selection.dialect is None
    assert dict(selection.candidates) == {"postgres": 3, "mysql": 3}
    message = selection.describe()
    assert "1 of 1 SQL file(s) not parsed" in message
    assert "postgres (score 3)" in message and "mysql (score 3)" in message
    assert "--sql-dialect NAME" in message
    (finding,) = selection_findings(selection)
    assert finding.id == "SQL-DIALECT-UNSELECTED-001"
    assert finding.category == "code_quality"


def test_weak_signals_do_not_infer_and_comments_are_ignored(tmp_path):
    items = _write(
        tmp_path,
        {
            # One file of syntax is below the inference threshold; comments never count.
            "a.sql": "-- jsonb and AUTO_INCREMENT mentioned only in a comment\nSELECT 1;\n",
            "b.sql": "SELECT payload FROM t WHERE id = $1;\n",
        },
    )
    selection = select_sql_dialect(tmp_path, items, explicit=None)
    assert selection.basis == "ambiguous"
    assert dict(selection.candidates) == {"postgres": 1}


def test_explicit_dialect_and_full_overrides_win_over_inference(tmp_path):
    items = _write(
        tmp_path,
        {"requirements.txt": "psycopg==3.1.0\n", "migrations/001.sql": POSTGRES_MIGRATION},
    )
    explicit = select_sql_dialect(tmp_path, items, explicit="tsql")
    assert (explicit.basis, explicit.dialect, explicit.evidence) == ("explicit", "tsql", ())
    covered = select_sql_dialect(
        tmp_path, items, explicit=None, overrides=(("migrations/*.sql", "mysql"),)
    )
    assert (covered.basis, covered.dialect) == ("explicit", None)
    assert selection_findings(explicit) == selection_findings(covered) == []


def test_no_sql_files_needs_no_dialect(tmp_path):
    items = _write(tmp_path, {"requirements.txt": "psycopg==3.1.0\n"})
    selection = select_sql_dialect(tmp_path, items, explicit=None)
    assert selection.basis == "not_applicable"
    assert selection_findings(selection) == []


def test_scan_uses_an_inferred_dialect_and_labels_it(tmp_path):
    project = tmp_path / "project"
    _write(
        project,
        {
            "requirements.txt": "asyncpg==0.29.0\n",
            "db/001.sql": "CREATE TABLE t (id INT, body jsonb);\n",
        },
    )
    payload = _scan(project, tmp_path / "out")
    record = next(r for r in payload["language_analysis"]["files"] if r["path"] == "db/001.sql")
    assert record["dialect"] == "postgres"
    assert record["dialect_basis"] == "inferred"
    assert record["status"] == "completed"
    scope = payload["scope"]
    assert scope["sql_dialect"] == "postgres"
    assert scope["sql_dialect_basis"] == "inferred"
    assert any("asyncpg" in note for note in scope["sql_dialect_evidence"])
    sql_status = next(a for a in payload["analyzers"] if a["name"] == "language.sql")
    assert "inferred (not selected)" in sql_status["message"]
    assert "SQL-DIALECT-INFERRED-001" in {f["id"] for f in payload["findings"]}
    markdown = (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert "SQL dialect: postgres (inferred from:" in markdown


def test_scan_explicit_dialect_overrides_inference(tmp_path):
    project = tmp_path / "project"
    _write(
        project,
        {"requirements.txt": "asyncpg==0.29.0\n", "db/001.sql": "SELECT 1;\n"},
    )
    payload = _scan(project, tmp_path / "out", "--sql-dialect", "mysql")
    record = next(r for r in payload["language_analysis"]["files"] if r["path"] == "db/001.sql")
    assert (record["dialect"], record["dialect_basis"]) == ("mysql", "explicit")
    assert payload["scope"]["sql_dialect_basis"] == "explicit"
    assert "SQL-DIALECT-INFERRED-001" not in {f["id"] for f in payload["findings"]}


def test_scan_ambiguous_dialect_reports_the_flag_and_candidates(tmp_path):
    project = tmp_path / "project"
    _write(
        project,
        {
            "package.json": json.dumps({"dependencies": {"pg": "8", "mysql2": "3"}}),
            "db/001.sql": "SELECT 1;\n",
        },
    )
    payload = _scan(project, tmp_path / "out")
    record = next(r for r in payload["language_analysis"]["files"] if r["path"] == "db/001.sql")
    assert record["status"] == "partial" and record["dialect"] is None
    assert "candidates seen: mysql (score 3), postgres (score 3)" in record["reason"]
    assert payload["scope"]["sql_dialect_basis"] == "ambiguous"
    finding = next(f for f in payload["findings"] if f["id"] == "SQL-DIALECT-UNSELECTED-001")
    assert "--sql-dialect" in finding["summary"]
    gaps = brief_coverage_gaps(payload["scope"])
    assert [gap["area"] for gap in gaps] == ["code"]
    brief = build_brief([], coverage_gaps=gaps)
    code = next(area for area in brief["areas"] if area["id"] == "code")
    assert any(step["title"] == "SQL was not analysed" for step in code["to_reach_a"]["steps"])
    assert any("--sql-dialect" in note for note in brief["unmeasured"])
