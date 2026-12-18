# Enterprise diligence pack coverage — 2026-11-30

The ten recommended additions are implemented as nine imperative packs plus one SQL family. Existing Python, JavaScript, TypeScript, Java, C# and PHP packs remain available. Seven static infrastructure packs run alongside them. Code is organized under `src/codespyglass/languages/<id>/` by language/provider and metric family, with manifest, primary references, README and authored fixtures.

| New family | Delivered scope / principal limits |
|---|---|
| SQL | Thirteen explicitly selected dialects and six query/schema/routine-envelope metrics; body-dependent procedural analysis remains partial |
| Go | Callable syntax metrics and selected security candidates; no build/type resolution |
| Ruby | Methods/blocks/lambdas under the documented profile and dynamic-evaluation candidates; runtime binding unresolved |
| C++ | Separate grammar, callable syntax metrics and selected C-library API candidates; macros/templates/preprocessor configurations are not fully resolved |
| C | Separate grammar and selected API candidates; `.h` requires explicit selection to join either native pack |
| Kotlin | JVM/script callable metrics and a selected weak-hash API rule; pinned grammar scope explicit |
| Bash/POSIX shell | Callable metrics and direct eval candidates; top-level scripts are not invented functions and commands never run |
| PowerShell | Callable/script-block metrics and direct expression-execution candidates; no interpreter/provider execution |
| Rust | Callable metrics, unsafe/extern review evidence; unsafe/FFI presence is not a defect and macro expansion/type analysis is unavailable |
| Scala | Callable/JVM syntax metrics and a selected weak-hash API rule; no compiler/sbt/Gradle execution |

## SQL dialects

Tested static dialect IDs are `tsql`, `postgres`, `mysql`, `mariadb`, `oracle`, `sqlite`, `snowflake`, `bigquery`, `databricks`, `sparksql`, `redshift`, `db2`, `teradata`. SQLFluff's raw Lexer/Parser is constructed without project-config discovery or a templater. Dialect support means the documented accepted AST subset; it does not certify all engine versions or validate queries against a database/schema.

SAP HANA (`hana`) and Sybase/SAP ASE (`sybase`) are explicit **unsupported** entries. No generic grammar or T-SQL substitution is made. PL/pgSQL, PL/SQL and T-SQL routine envelopes are identified where supported, while query/schema/security evidence inside procedural bodies is partial/null. Complete procedural control-flow analysis remains open.

The common SQL example independently measures two statements, one join, one subquery, one table declaration, two constraint clauses and zero routine envelopes across all thirteen supported dialects. Shape counts are separate from callable complexity. Direct UPDATE/DELETE without WHERE and parsed GRANT TO PUBLIC are narrow syntax review candidates, not vulnerability/performance/tenant-isolation conclusions.

## Static infrastructure packs

| Pack ID | Evidence / explicit gaps |
|---|---|
| `terraform` | HCL/Terraform JSON resource/provider/module declarations and selected direct-literal candidates; no plan/apply or computed-value evaluation |
| `kubernetes` | Recognized static manifests, resource/container-image declarations and selected literal pod-security candidates; no admission/controller/runtime assessment |
| `helm` | Chart metadata/dependency evidence and static values/context; templates remain unrendered/partial |
| `dockerfile` | FROM image references and RUN/CMD/ENTRYPOINT declarations; build stages are not called cloud resources; no build/run |
| `cloudformation` | Static resource declarations and selected properties; intrinsics are inert, dependency analysis explicitly unsupported |
| `bicep` | Static resource/module declarations and selected direct-literal candidates; no compilation/deployment or computed-value evaluation |
| `ci` | Recognized GitHub/GitLab/Azure YAML workflow configuration, declared commands/dependencies and selected permission candidates; Jenkins/Groovy semantics remain partial |

Document/resource/command/dependency metrics have explicit applicability per pack. They count authored declarations, not effective/deployed state. Configuration/source values are not emitted. Read the per-pack README before comparing evidence from different providers.

## Contributor and verification path

The [capability contract](CAPABILITY_PROFILES.md) defines supported/unsupported/not-applicable declarations and per-file unknowns. [CONTRIBUTING.md](../CONTRIBUTING.md) defines the PR checklist. Run `codespyglass packs validate` before submitting; the existing `codespyglass languages validate` command remains supported. Public contribution licensing, Linux/Windows release acceptance, worker/resource isolation and the wider [review backlog](PROJECT_REVIEW_2026-11-29.md) remain open. Swift, VB.NET, Groovy, Dart, Apex and other target-driven application packs have not been added by this roadmap.

## Local verification

On 2026-11-30, macOS/Python 3.15 verification passed: **665 tests**, Ruff lint/format, strict mypy across 136 source files, and **23 packs / 132 exact conformance cases**. All 17 v2 manifests also passed independent Draft 2020-12 schema validation. A wheel with all23 manifests installs into a clean virtual environment and runs the catalog, full contributor gate and an offline scan covering all23 packs from outside the checkout. One pinned Docker grammar emits a non-fatal integer-binding deprecation warning. Linux/Windows acceptance and broader semantic/runtime coverage remain open. Codex usage remained above20% throughout (last check96% remaining).
