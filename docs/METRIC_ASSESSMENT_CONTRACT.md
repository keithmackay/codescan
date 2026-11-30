# Metric assessment contract v1.0

This document defines how CodeScan may summarize evidence for one metric. The machine-readable JSON Schema is [`schemas/metric-assessment-v1.schema.json`](../schemas/metric-assessment-v1.schema.json). Version 1 is deliberately score-free: descriptive analyzer evidence does not yet have validated thresholds for 0–4 grades.

## Required behavior

- Emit one assessment per metric and scope, including when evidence is unavailable. Do not omit unavailable metrics in a way that implies a favorable result.
- Keep the assessment status separate from analyzer execution status and evidence coverage. `partial` analyzer execution is not an assessment status.
- Link each interpretation to stable evidence references already present in the scan output. Do not add source excerpts, secrets, raw developer identities, or unsupported claims.
- Report a coverage numerator and denominator only when both are known and measure the same population. Include a unit and scope. Otherwise use `unknown` and explain why.
- Use `recommendation` only for analyst inference. Clearly label it as a recommendation, not an analyzer fact.
- Do not infer a score from status, severity, finding counts, tool presence, file counts, or absent findings. A future score contract needs a metric-specific construct, formula, applicable population, thresholds, provenance, validation evidence, and explicit unknown behavior.
- `not_applicable` is permitted only when scope establishes that the metric does not apply. A scanner's lack of support means `not_assessed`.

## Assessment statuses

| Status | Meaning | Example |
|---|---|---|
| `positive_evidence` | Evidence supports a limited positive statement under the metric definition. | A supported coverage artifact reports a measured percentage for its stated scope. This does not establish test effectiveness. |
| `mixed_evidence` | Relevant evidence points in more than one direction or varies materially within scope. | Some supported files have complexity review candidates while others do not. |
| `attention_candidate` | A rule found evidence that merits human review; it does not assert confirmed impact. | A source pattern matches a potentially unsafe API use. |
| `insufficient_evidence` | The metric was attempted, but available evidence cannot support a useful conclusion. | A manifest was found but could not be parsed, leaving dependency coverage incomplete. |
| `not_assessed` | No applicable assessment was performed, including unsupported language or unavailable analyzer. | Current source security rules cover selected Python syntax only. |
| `not_applicable` | The metric is demonstrably outside the declared assessment scope. | A user-interface accessibility metric for a repository confirmed to have no user interface. |

These are evidence interpretations, not the 0–4 score scale in [`REPORT_SCORING.md`](REPORT_SCORING.md). In particular, `positive_evidence` is not a grade of 3 or 4, and no status should be colored or worded as a pass/fail gate.

## Contract fields

| Field | Requirement |
|---|---|
| `contract_version` | Exact schema contract version, initially `1.0`. |
| `metric_id` | Stable lowercase identifier. IDs are not reused for a different construct. |
| `status` | One of the six evidence statuses above. |
| `confidence` | Confidence in the evidence interpretation, not confidence that the system is good or bad. `unknown` is valid. |
| `coverage` | Coverage status, optional known numerator/denominator, unit, scope, and reason for partial/unknown coverage. |
| `evidence_refs` | Unique IDs or paths resolving to evidence in the same scan artifact set. Current prefixes are `finding:<id>`, `analyzer:<name>`, and `vulnerability:<advisory_id>`. Empty is valid for `not_assessed` and `not_applicable`. |
| `limitations` | Metric-specific constraints, including language, framework, parsing, history, or artifact boundaries. |
| `interpretation` | Optional concise account of what the evidence supports. Avoid causal claims. |
| `recommendation` | Optional, explicitly inferential next action; never represented as a scan fact. |

## Initial analyzer-to-metric map

The current report groups are presentation buckets. This table names the smaller evidence concepts that can be tied to today's analyzer outputs. “Descriptive only” means evidence can be shown, but the evidence does not support a positive/mixed/attention judgment consistently across the metric's population. All rows remain unscored.

| Metric ID | Report group | Current analyzer/evidence | v1 capability | Coverage boundary / next work |
|---|---|---|---|---|
| `inventory.loc` | Maintainability | `inventory`, per-file language/LOC | Descriptive only | Physical LOC is size context, not quality; count is limited to discovered, readable text files. |
| `inventory.languages` | Maintainability | `inventory`, detected language totals | Descriptive only | Extension rules do not identify generated code, runtime role, or all languages. |
| `repository.structure` | Maintainability | `repository_hygiene`, root/config/vendor clues | Descriptive only | Filename and directory conventions are heuristics; no organization grade. |
| `code.complexity.python` | Maintainability | `complexity`, Python AST function measures and parse failures | Attention candidates only | Python only; disclosed function set and threshold require validation before any score. |
| `code.security.python` | Security & privacy | `source_security`, selected Python AST pattern candidates | Attention candidates only | Not a vulnerability proof; supported rules and Python coverage are narrow. |
| `dependencies.inventory` | Dependency sustainability | `dependency_inventory`, supported manifests | Descriptive only | Only supported manifests and parseable declarations; transitive resolution may be absent. |
| `dependencies.advisories` | Security; dependency sustainability | `vulnerability_lookup`, standard-profile OSV-Scanner | Attention candidates only | Network/tool availability, database freshness, ecosystem coverage, and manifest resolution affect completeness. |
| `dependencies.licenses` | Dependency sustainability | `project_license_files`, `declared_package_licenses`, `package_license_lookup` | Descriptive only | Sources differ in authority and completeness; legal interpretation is out of scope. |
| `tests.presence` | Verification & testability | `tests_docs_discovery`, test-file candidates | Descriptive only | Naming/layout candidates do not prove tests run, pass, or provide meaningful coverage. |
| `tests.coverage_artifacts` | Verification & testability | `tests_docs_discovery`, supported coverage reports/config | Descriptive only | Artifact recency, branch coverage, and source-population reconciliation are not yet guaranteed. |
| `documentation.presence` | Maintainability | `tests_docs_discovery`, documentation files | Descriptive only | Presence and LOC do not measure correctness, completeness, or user usefulness. |
| `repository.security_hygiene` | Security & privacy | `repository_hygiene`, likely secret filenames/config clues | Attention candidates only | Candidate names do not inspect or confirm secret exposure; no source-content secret disclosure. |
| `history.coverage` | Delivery governance; team continuity | `git_history`, shallow/limited/time-window evidence | Descriptive only | History may be partial, rewritten, or missing; identity aliases affect attribution. |
| `contributors.concentration` | Team continuity | `git_history`, pseudonymous contributor counts/distribution | Descriptive only | Activity concentration is not productivity, bus factor, or key-person certainty. |
| `contributors.activity` | Team continuity | `developer_activity`, standard-profile pseudonymous summaries | Descriptive only | Commit activity omits non-commit work and must not be treated as individual performance. |
| `delivery.process_artifacts` | Delivery governance; operability | `process_artifacts`, CI/CD/review/policy clues | Descriptive only | Configuration presence does not establish use, enforcement, effectiveness, or deployment outcomes. |
| `architecture.application_layers` | Maintainability; verification | `application_layer_context`, confidence-labeled path classification | Descriptive only | Path rules only; framework/content-aware classification and quality denominators remain incomplete. |
| `accessibility.static_html_candidates` | Interaction capability | `frontend_accessibility`, selected static HTML rule candidates | Attention candidates only | Limited HTML rules; rendered behavior, JSX/templates, full WCAG conformance, and human review are not covered. |
| `accessibility.tooling_evidence` | Interaction capability; verification | `frontend_accessibility`, tool/test/CI and usability artifact clues | Descriptive only | Tool/config presence is not a result or evidence of user outcomes. |
| `observability.instrumentation_clues` | Operability & observability | `observability_standards`, selected dependencies/config/call names | Descriptive only | Call/config clues do not establish runtime coverage, alerting, audit completeness, or response capability. |
| `standards.protocol_artifacts` | Compatibility & interoperability | `observability_standards`, API/schema/protocol artifacts | Descriptive only | Artifact/dependency presence does not prove conformance or interoperability. |
| `data.storage_technology` | Data integrity & architecture fit | `data_layer`, dependencies/config/migration names | Descriptive only | Clues may not reflect deployed topology or actual use. |
| `data.tenancy_candidates` | Data integrity & architecture fit; security | `data_layer`, tenant identifier/filter/RLS candidates | Descriptive only | Candidate names and syntax do not establish tenant isolation or leakage risk. |
| `data.type_and_shape_candidates` | Data integrity & architecture fit | `data_layer`, ORM/SQL shape and monetary type candidates | Attention candidates only | Language/dialect subset; type intent, constraints, scale, and query workload need review. |
| `repository.integration_evidence` | Delivery governance | Opt-in Git/issue tracker adapters | Descriptive only | Provider scope, permissions, API availability, and selected time windows limit completeness. |
| `product.functional_suitability` | Functional suitability | No direct analyzer | Not assessed | Requires intended behavior, domain requirements, and user/business validation. |
| `runtime.performance_efficiency` | Performance efficiency | No local runtime measurement | Not assessed | Requires representative workload and environment; future web tool is separate and frontend-only. |
| `product.reliability_resilience` | Reliability & resilience | No direct runtime outcome analyzer | Not assessed | Tests/config clues cannot establish availability, recovery, or fault tolerance. |
| `product.flexibility_scalability` | Flexibility, scalability & adaptability | No validated measure | Not assessed | Requires architecture, workload, deployment, and change context. |
| `product.safety_assurance` | Safety & regulatory assurance | No general analyzer | Not assessed | Applicability and evidence are domain-specific; no compliance conclusion. |

### Status assignment guardrails for current data

- A detected finding may become `attention_candidate` only when the rule has explicit scope and the finding evidence resolves in the output. A severity label by itself is insufficient.
- A result with incomplete analyzer coverage should normally be `insufficient_evidence` or `not_assessed`, even if some in-scope evidence is favorable.
- A clean result from a narrow rule set must not become `positive_evidence` for a broad concept such as “secure,” “accessible,” or “reliable.” Phrase the claim at the rule's narrow level.
- The runtime currently emits four narrowly scoped records: Python complexity, selected Python source-security rules, selected static HTML accessibility naming rules, and OSV dependency advisories. Other catalog entries remain descriptive or unassessed and are not synthesized into scores. The records are included in `results.json` and shown in their relevant HTML detail group. Coverage is marked unknown when an analyzer does not expose a matching denominator. The report continues to show `Not scored` for all groups.
