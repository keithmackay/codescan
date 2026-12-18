"""Data-layer declaration identities, unknowns, and privacy boundaries."""

import pytest

from codespyglass.analyzers.data_layer import analyze_data_layer
from codespyglass.analyzers.dependencies import Dependency, discover_dependencies


def _database_evidence(root, dependencies):
    findings, status, _ = analyze_data_layer(root, dependencies)
    assert status == "completed"
    return [
        evidence
        for finding in findings
        if finding.id == "DATA-DATABASE-EVIDENCE-001"
        for evidence in finding.evidence
    ]


@pytest.mark.parametrize(
    ("package", "technology"),
    [
        ("Microsoft.EntityFrameworkCore.Sqlite", "SQLite / EF Core provider"),
        ("Microsoft.EntityFrameworkCore.Sqlite.Core", "SQLite / EF Core provider"),
        ("MICROSOFT.ENTITYFRAMEWORKCORE.SQLSERVER", "SQL Server / Azure SQL / EF Core provider"),
        ("Npgsql.EntityFrameworkCore.PostgreSQL", "PostgreSQL / EF Core provider"),
        ("Pomelo.EntityFrameworkCore.MySql", "MySQL or MariaDB / EF Core provider"),
        ("Microsoft.EntityFrameworkCore.Cosmos", "Azure Cosmos DB / EF Core provider"),
    ],
)
def test_nuget_provider_identity_maps_to_declared_engine(tmp_path, package, technology):
    evidence = _database_evidence(
        tmp_path, [Dependency("nuget", package, "1.0.0", "project.csproj", "declared")]
    )
    assert len(evidence) == 1
    assert evidence[0].kind == "database_dependency"
    assert evidence[0].path == "project.csproj"
    assert f"related technology: {technology}" in evidence[0].detail
    assert "declared nuget package" in evidence[0].detail


@pytest.mark.parametrize(
    "package",
    ["Microsoft.EntityFrameworkCore", "Microsoft.EntityFrameworkCore.Relational"],
)
def test_generic_ef_core_does_not_invent_database_engine(tmp_path, package):
    evidence = _database_evidence(
        tmp_path, [Dependency("nuget", package, "1.0.0", "project.csproj")]
    )
    assert len(evidence) == 1
    assert "database engine not established" in evidence[0].detail
    assert "SQLite" not in evidence[0].detail
    assert "PostgreSQL" not in evidence[0].detail
    assert "SQL Server" not in evidence[0].detail


def test_inmemory_provider_does_not_imply_persistent_database(tmp_path):
    evidence = _database_evidence(
        tmp_path,
        [Dependency("nuget", "Microsoft.EntityFrameworkCore.InMemory", "1.0.0", "tests.csproj")],
    )
    assert "persistent database not established" in evidence[0].detail


@pytest.mark.parametrize(
    ("ecosystem", "package", "technology"),
    [
        ("npm", "pg", "PostgreSQL"),
        ("npm", "@prisma/client", "Prisma ORM (database engine not established)"),
        ("maven", "org.postgresql:postgresql", "PostgreSQL / JDBC driver"),
        ("maven", "com.mysql:mysql-connector-j", "MySQL / JDBC driver"),
        ("maven", "org.xerial:sqlite-jdbc", "SQLite / JDBC driver"),
        ("composer", "doctrine/dbal", "Doctrine DBAL (database engine not established)"),
        ("composer", "doctrine/orm", "Doctrine ORM (database engine not established)"),
        ("pypi", "PSYCOPG2_binary", "PostgreSQL"),
    ],
)
def test_database_packages_are_ecosystem_scoped(tmp_path, ecosystem, package, technology):
    evidence = _database_evidence(
        tmp_path, [Dependency(ecosystem, package, "1.0.0", "manifest.lock")]
    )
    assert len(evidence) == 1
    assert f"related technology: {technology}" in evidence[0].detail


def test_wrong_ecosystem_substrings_and_unknown_names_stay_unknown(tmp_path):
    dependencies = [
        Dependency("npm", "Microsoft.EntityFrameworkCore.Sqlite", "1.0.0", "manifest.lock"),
        Dependency("pypi", "pg", "1.0.0", "manifest.lock"),
        Dependency("nuget", "Fake.Microsoft.EntityFrameworkCore.Sqlite", "1.0.0", "manifest.lock"),
        Dependency(
            "nuget", "Microsoft.EntityFrameworkCore.Sqlite.Example", "1.0.0", "manifest.lock"
        ),
        Dependency("maven", "example:postgresql", "1.0.0", "manifest.lock"),
        Dependency("npm", "pg-fake", "1.0.0", "manifest.lock"),
        Dependency("composer", "fake/doctrine", "1.0.0", "manifest.lock"),
        Dependency("unsupported", "redis", "1.0.0", "manifest.lock"),
    ]
    assert _database_evidence(tmp_path, dependencies) == []


def test_real_manifest_path_detects_ef_core_without_reading_configuration(tmp_path):
    (tmp_path / "project.csproj").write_text(
        '<Project><ItemGroup><PackageReference Include="Microsoft.EntityFrameworkCore.Sqlite" '
        'Version="1.0.0" /></ItemGroup></Project>',
        encoding="utf-8",
    )
    (tmp_path / "appsettings.json").write_text(
        '{"ConnectionStrings":{"Default":"private-connection-value"}}', encoding="utf-8"
    )
    evidence = _database_evidence(tmp_path, discover_dependencies(tmp_path))
    assert len(evidence) == 1
    assert evidence[0].path == "project.csproj"
    assert "SQLite" in evidence[0].detail
    assert "private-connection-value" not in repr(evidence)


def test_python_import_identifiers_distinguish_distribution_names(tmp_path):
    (tmp_path / "models.py").write_text(
        "import sqlite3\nimport cassandra\nimport opensearchpy\nimport pg\n", encoding="utf-8"
    )
    evidence = _database_evidence(tmp_path, [])
    assert {item.detail for item in evidence} == {
        "Python import indicates SQLite",
        "Python import indicates Apache Cassandra",
        "Python import indicates OpenSearch",
    }


def test_data_layer_source_candidates_and_parse_unknowns_are_distinct(tmp_path):
    (tmp_path / "models.py").write_text(
        "class Model:\n"
        "    amount = fields.FloatField(default=123)\n"
        "    payload = fields.JSONField(default='private-marker')\n"
        "    tenant_id = 1\n"
        "rows.filter(tenant_id=current)\n",
        encoding="utf-8",
    )
    (tmp_path / "broken.py").write_text("private_marker = 'hidden'\ndef broken(:", encoding="utf-8")
    findings, status, message = analyze_data_layer(tmp_path, [])
    assert status == "partial"
    assert {finding.id for finding in findings} == {
        "DATA-TENANCY-EVIDENCE-001",
        "DATA-STORAGE-SHAPE-EVIDENCE-001",
        "DATA-TYPE-REVIEW-001",
        "DATA-PY-PARSE-001",
    }
    assert "1 Python or SQL file(s)" in message
    assert "private-marker" not in repr(findings)
    assert "private_marker" not in repr(findings)
    assert "hidden" not in repr(findings)


def test_data_layer_excludes_apply_to_artifacts_and_source(tmp_path):
    (tmp_path / "alembic.ini").write_text("private-configuration-value", encoding="utf-8")
    (tmp_path / "models.py").write_text("import sqlite3", encoding="utf-8")
    findings, status, _ = analyze_data_layer(tmp_path, [], excludes=("*.ini", "*.py"))
    assert status == "completed"
    assert findings == []
