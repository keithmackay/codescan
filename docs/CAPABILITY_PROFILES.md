# Capability profiles and contributor contract 2.0

CodeSpyglass now has **16 language families and seven infrastructure packs**. Contract 2.0 separates the applicability of a metric from whether a particular file was measured. Existing version 1.0 packs and their historical metric definitions remain supported.

## Profiles and stable IDs

| Profile | Required declarations | Scope |
|---|---|---|
| `syntax-decisions-v1` | Four callable metrics plus `security.code.candidates` | Python, JavaScript, Java, C#, TypeScript, PHP, Go, Ruby, C++, C, Kotlin, Bash/POSIX shell, PowerShell, Rust, Scala |
| `sql-static-v1` | The five baseline declarations plus six SQL metrics | An explicitly selected, reviewed SQL dialect; callable metrics are not applicable |
| `infrastructure-static-v1` | The five baseline declarations plus four infrastructure metrics | Terraform/HCL, Kubernetes, Helm, Dockerfile, CloudFormation, Bicep, CI; callable metrics are not applicable |

The baseline IDs remain `complexity.functions.count`, `complexity.cyclomatic.syntax`, `complexity.function.physical_lines`, `complexity.nesting.syntax`, `security.code.candidates`. SQL adds `sql.statements.count`, `sql.query.joins.count`, `sql.query.subqueries.count`, `sql.schema.tables.count`, `sql.schema.constraints.count`, `sql.routines.count`. Infrastructure adds `infrastructure.documents.count`, `infrastructure.resources.count`, `infrastructure.commands.count`, `infrastructure.dependencies.count`.

These are static facts/candidates under named definitions. A resource declaration is not a deployed resource; a command declaration is not an executed command. Security rules differ by language/provider and their totals cannot rank overall risk. SQL joins/subqueries are not callable cyclomatic complexity. Parser support is not compiler/database validity, conformance, performance or effective security.

## Declaration versus measurement

A v2 `bundle.json` declares every ID required by its profile exactly once:

```json
{"id":"sql.query.joins.count","status":"supported","implementation":"codespyglass.languages.sql.metrics"}
```

An unsupported or inapplicable metric requires a reason and must omit the implementation:

```json
{"id":"complexity.cyclomatic.syntax","status":"not_applicable","reason":"Declarative SQL uses query/schema metrics; procedural control flow is outside this profile."}
```

`supported` means a reviewed implementation exists. `unsupported` means the measurement is relevant but no validated implementation is supplied. `not_applicable` means the measurement does not apply to the declared profile. A contributor cannot substitute zero for either unavailable state.

Per-file `MetricValue` records contain `metric_id`, `status`, integer-or-null `value`, `unit`, nullable `reason` and optional numeric `line`. Runtime states are:

| State | Value | Meaning |
|---|---|---|
| `completed` | Nonnegative integer | The defined measurement completed; zero is valid |
| `partial` | Integer or null, with reason | Only a measured subset is available, or necessary input/context is unavailable |
| `failed` | Null, with reason | Implementation/dependency failure |
| `unsupported` | Null, with reason | No reviewed capability for the selected profile/dialect |
| `not_applicable` | Null, with reason | This measurement does not apply |

For SQL, a missing dialect is partial/unknown; a deliberately selected HANA/Sybase dialect is unsupported. Procedural declaration envelopes may be measured while body-dependent metrics remain partial/null. A valid file with no callable bodies has function count zero and per-callable metrics not applicable. An absent pack has summary state `skipped` and per-metric `not_assessed`, not a clean zero.

## Output and aggregation

`results.json.language_analysis` is independently versioned **2.0**; the outer result schema remains 1.0. It includes the profile catalog, pack manifests, per-file measurements and per-pack summaries. Each source record has `metric_profile`, optional `dialect`, `parsed` and `metrics`, alongside legacy `functions`/`security` arrays. Consumers should use per-metric records for applicability. Legacy callable records are null if they would expose a field declared unsupported; available individual metrics remain in `metrics`.

Summary counts sum measured values. Per-callable complexity, span and nesting use **maxima**, labeled with `aggregation=max`. Every metric reports measured/applicable/total file counts. Not-applicable files are excluded from the applicable denominator, and the numerator never exceeds it. Partial aggregates explicitly identify subset coverage. Parsed files and files with all supported metrics complete are separate fields. HTML and Markdown show the same states, aggregations and denominators.

## Detection and selection

Language extensions select reviewed grammars. `.C` follows the conventional C++ interpretation; `.h` stays ambiguous unless `--c-header-language c|cpp` is supplied. `.sql` does not select a dialect:

```shell
codespyglass scan PROJECT --minimal --sql-dialect postgres
codespyglass scan PROJECT --minimal --sql-dialect postgres --sql-dialect-for 'legacy/**=tsql'
```

Infrastructure uses explicit filename/path or recognized schema context. Generic YAML/JSON is not automatically Kubernetes, CI or CloudFormation. Helm chart context comes from inventoried `Chart.yaml`; raw templates remain partial and are never rendered. Hidden inputs follow scan scope: conventional CI configuration (`.github/workflows`, `.gitlab-ci.yml`, `.circleci` and the other paths listed in [CLI](CLI.md)) is included by default; use `--include-hidden` for other hidden inputs. No target-provided plugin, configuration script or template is loaded as executable code.

## Contributor validation

```shell
python -m codespyglass packs list --format json
python -m codespyglass packs validate
python -m codespyglass packs validate sql --format json
```

`languages` remains an alias. All packs use `tests/fixtures/languages/<id>/conformance.json`; installed wheels can pass an explicit `--fixtures-root` pointing to a trusted source checkout. Exit codes remain 0 pass, 1 validation failure, 2 invalid CLI input.

Every pack supplies positive, negative, malformed, ambiguity and portable cases. Every supported SQL dialect must be exercised. Imperative portable cases independently assert complexity 5/nesting 3; SQL and infrastructure assert their own exact normalized metrics, including unavailable states. Every security rule needs positive coverage plus meaningful negatives. Tests check deterministic output, numeric locations, declared capabilities, parser pins, conditional extension conflicts, malformed/partial behavior and bounded fixture paths. [The v2 JSON Schema](../schemas/language-bundle-v2.schema.json) describes metadata structure; the executable validator performs additional semantic checks.

Validation imports contributor Python code, like pytest; it is not a sandbox or proof of correctness, synthetic authorship, privacy or licensing. Run unfamiliar contributions in isolated PR CI and independently review expected values and primary references. Keep new dependencies, core orchestration, security/privacy boundaries and metric semantics maintainer-reviewed.

## Resources and known limits

Input files are capped at 2 MiB; Tree-sitter parsing has a cooperative deadline that scales with file size (2 s plus 1 s per 256 KiB, capped at 30 s); small bounded grammar gaps are measured as `recovered` ([parse status](LANGUAGE_BUNDLE_SPEC.md#parse-status-and-recovered-files)). Python AST, SQLFluff raw parsing and YAML/JSON composition do not have hard worker-enforced timeouts. Infrastructure composition bounds nesting and rejects duplicate keys, aliases/cycles and unsupported tags; recognized CloudFormation intrinsics remain inert nodes. No database queries, shells, builds, Terraform/Helm commands, dbt/Jinja templates or YAML object constructors execute. Whole-scan worker isolation, aggregate resource budgets and broader source/framework coverage remain open.
