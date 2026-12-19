# SQL dialect family

This pack uses the pinned **SQLFluff 4.5.0** MIT-licensed raw lexer/parser. It never invokes SQLFluff CLI/config discovery, a templater, dbt, a database, project Python, SQL execution or an external process. UTF-8/BOM source is bounded at 2 MiB, 150,000 syntax segments and 10,000 outer statements. There is no hard wall-clock parser deadline; worker-level resource isolation remains separate core work.

A dialect is required. It is selected explicitly, or inferred by `codespyglass.sql_dialect_inference` only when strong local signals (a database driver dependency, a database server image, dialect-only syntax, a dialect-specific suffix) clearly point to one dialect; an inferred dialect is labelled `inferred` with its evidence, and an explicit selection always wins. File suffix `.sql` alone proves no dialect; `.tsql`, `.pgsql`, `.psql`, `.pls`, `.plsql`, `.pks` and `.pkb` are recognized SQL artifacts but still need explicit grammar selection. Aliases such as `mssql`, `postgresql`, `plpgsql`, `plsql` and `spark` canonicalize to declared engines. No generic or nearest-dialect fallback occurs.

## Dialects and scope

Thirteen dialects have a reviewed static AST subset: **T-SQL** (SQL Server/Azure SQL), **PostgreSQL**, **MySQL**, **MariaDB**, **Oracle**, **SQLite**, **Snowflake**, **BigQuery**, **Databricks**, **Spark SQL**, **Redshift**, **Db2** and **Teradata**. Every engine receives the same authored portable fixture, and separate unit tests cover selected dialect syntax. This is a fixture-backed parser subset, not complete version/compiler/database compatibility. Unparsed/unsupported syntax is unavailable.

**SAP HANA and Sybase/SAP ASE remain explicitly unsupported.** No reviewed corresponding grammar is bundled. Selecting either yields unavailable evidence; HANA is never silently treated as generic SQL and Sybase is never silently treated as T-SQL. Their metadata records the remaining roadmap gap.

PostgreSQL PL/pgSQL, Oracle PL/SQL and T-SQL stored routine envelopes have dedicated tests. Routine declarations and outer statements can be counted; **stored routine and trigger bodies are not assessed**. Files containing these declarations or dynamic/procedural execution return partial/null query-shape, schema and security metrics. Fully parsed top-level T-SQL IF/BEGIN blocks count static AST evidence across every branch, without predicting which branch runs; other procedural block profiles remain partial. Dynamic SQL and templated SQL are unavailable; Jinja delimiters are rejected without rendering. Do not interpret a body string or a successful routine declaration parse as procedural coverage.

The local T-SQL dialect corrects SQLFluff 4.5.0's erroneous reservation of `DEFINITION`, allowing ordinary unquoted references to the documented [`sys.sql_modules.definition` column](https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-sql-modules-transact-sql). The correction copies the upstream dialect and changes this single keyword classification; it does not rewrite SQL, discover project configuration or mutate SQLFluff's shared dialect. Malformed or otherwise unsupported syntax still makes the file unavailable.

## Metrics

The `sql-static-v1` profile marks ordinary callable cyclomatic/nesting/length/count metrics **not applicable**. SQL query shape never becomes a conventional function-complexity score.

| Metric | Exact initial measurement |
|---|---|
| `sql.statements.count` | Outer parsed `statement` wrappers; a stored routine counts as one envelope, not its internal statements. |
| `sql.query.joins.count` | Parsed `join_clause` nodes. |
| `sql.query.subqueries.count` | Parenthesized selectable AST groups, including CTE, scalar, derived and existence subqueries; arithmetic parentheses do not count. |
| `sql.schema.tables.count` | Parsed `CREATE TABLE` declarations, not tables referenced by queries. |
| `sql.schema.constraints.count` | Parsed column/table constraint/default clauses, including explicit nullability; direct Databricks/Redshift default and nullability properties are normalized. No enforcement or correctness is inferred. |
| `sql.routines.count` | Parsed function/procedure declaration envelopes; trigger declarations are not included in this count. |

The portable fixture independently asserts **2 statements, 1 join, 1 subquery, 1 table, 2 constraints, 0 routines** for all thirteen supported dialects. Empty/comment-only input measures completed zero for the SQL metrics; unknown/malformed input remains unavailable.

`security.py` supplies `SEC-SQL-WRITE-NO-WHERE-001` for parsed UPDATE/DELETE without a direct WHERE clause, and `SEC-SQL-GRANT-PUBLIC-001` for a parsed GRANT to unquoted PUBLIC. Comments/literals and private roles do not match. These are review candidates: full-table operations/public grants may be intentional; joins, effective roles/policies, reachability, deployed data and injection/tenancy/performance are unresolved. Every signal contains only a stable rule ID and numeric location; matched names, SQL text, literals and credentials are omitted. SQLite has no GRANT grammar, so that rule is inapplicable to its parsed statements rather than evidence of safe grants.

## Provenance

All fixtures and rule implementations were authored for CodeSpyglass. Upstream references: [SQLFluff dialect matrix and MIT license](https://docs.sqlfluff.com/en/stable/reference/dialects/), [SQLFluff API](https://docs.sqlfluff.com/en/stable/reference/api.html), [PostgreSQL DELETE](https://www.postgresql.org/docs/current/sql-delete.html), [PostgreSQL GRANT](https://www.postgresql.org/docs/current/sql-grant.html), [PL/pgSQL](https://www.postgresql.org/docs/current/plpgsql.html), [T-SQL](https://learn.microsoft.com/en-us/sql/t-sql/language-reference), [Oracle PL/SQL](https://docs.oracle.com/en/database/oracle/oracle-database/26/lnpls/overview.html).
