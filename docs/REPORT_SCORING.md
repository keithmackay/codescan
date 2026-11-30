# Report taxonomy and scoring rubric

## Why this taxonomy

CodeScan should describe specific software and engineering properties rather than assign one vague “quality” grade. ISO/IEC 25010:2023 offers a nine-characteristic product-quality model; OWASP SAMM organizes security assurance practices across governance, design, implementation, verification, and operations. SonarQube's product taxonomy similarly separates security, reliability, and maintainability. These are useful organizing references, not proof that repository files can measure each construct.

Academic reviews find that quality constructs and commonly used measures are not interchangeable, and that validity evidence for familiar metrics is uneven. CodeScan therefore keeps each metric's operational definition, scope, evidence, and limitations visible. The report must not treat missing evidence as a defect or turn code volume, smell counts, commits, or tool presence into an outcome score.

## Metric groups

The report presents product/system characteristics separately from delivery-process and organizational evidence. “Robustness” is a facet of reliability/resilience. To follow ISO/IEC 25010:2023, scalability is grouped under flexibility/adaptability, while performance efficiency covers time behavior, resource utilization, and capacity. These are not repeated as independent buckets.

| Group | Question | Current CodeScan evidence | Important boundary |
|---|---|---|---|
| Functional suitability and domain behavior | Does observed behavior appear to meet intended user and business needs? | Not assessed from repository contents alone. Tests, API contracts, and feature artifacts may supply context. | Requires requirements, domain context, and behavioral validation; source inventory cannot establish fitness. |
| Reliability and resilience | Does the system handle faults, invalid conditions, and recovery needs? | Selected test/coverage evidence, static reliability-related rules when available, architecture and process clues. | Test presence is not correctness; repository evidence cannot establish uptime, fault tolerance, recovery objectives, or production behavior. Robustness and recoverability are subtopics here. |
| Security and privacy | How much evidence exists for secure implementation and protection of data? | Initial Python source rules, standard-profile OSV vulnerability results, selected tenant/security clues, and privacy-relevant evidence. | A pattern match is not exploitability; a clean scan is not proof of security. Legal/privacy compliance is not inferred. |
| Performance efficiency | Is there evidence about response time, resource use, throughput, and capacity under stated conditions? | Repository scan: limited architecture/query clues. Standalone web scan: lab and optional field measurements. | Static code does not establish runtime performance; report conditions and environment for measured results. |
| Flexibility, scalability, and adaptability | Can the product accommodate growth, changed requirements/environments, installation changes, or component replacement? | Current scan: limited architecture and dependency evidence; future external/load analysis may measure selected capacity behavior. | Scalability requires workload and environment context. Do not infer adaptation capability from a framework, cloud manifest, or directory name alone. |
| Maintainability and changeability | How understandable and safely modifiable is the code? | Supported-language complexity, repository structure, documentation, and selected code findings. | LOC, comments, and smells are signals, not a maintainability grade. Language coverage and denominators must be shown. |
| Verification and testability | What evidence exists that behavior is checked and defects can be found? | Test discovery, supported coverage artifacts, accessibility test patterns, CI command candidates. | Artifact presence does not establish test quality, freshness, effectiveness, or passing results. |
| Interaction capability, accessibility, and usability | Can users with differing needs understand, learn, access, and operate interfaces and complete tasks? | Static HTML candidates, tool/test evidence, usability-research artifact clues; future standalone URL audits. | Automated checks cannot establish conformance or user outcomes. Manual review and user research remain necessary. |
| Data integrity and architecture fit | Are data types, tenancy boundaries, storage, and access patterns understood and appropriate? | Database technology clues, schema/query/tenant signals, ORM field-shape and type review candidates. | “Right database” and tenancy conclusions require workload, threat model, and runtime/config evidence. |
| Operability and observability | Can operators understand, monitor, audit, and respond to system behavior? | Logging, tracing, audit, telemetry, CI/CD, and selected operational artifact clues. | Instrumentation names do not prove production coverage, alert quality, incident readiness, or retention. |
| Compatibility and interoperability | Does the system communicate through understood interfaces and standards? | API/schema/protocol artifacts and selected dependency/configuration evidence. | Presence does not establish standards conformance, compatibility, or consumer support. |
| Dependency sustainability and licensing | Are dependencies supportable, exposed to known advisories, and accompanied by reviewable license evidence? | Offline dependency inventory, standard-profile OSV results, optional latest-version work, and declared/registry license evidence. | Advisory data can be incomplete or stale; license evidence is not a legal conclusion. |
| Delivery governance and collaboration | Is there evidence of controlled change, review, and repeatable delivery? | Git history, PR/review/issue adapters, CI/CD, branch-policy and code-owner artifacts. | Event counts and config presence do not prove effective review, deployment performance, or team maturity. |
| Team continuity and concentration | Is ownership/activity concentrated or dependent on a small number of contributors? | Optional pseudonymous developer activity, account concentration, and history coverage. | Contribution counts are not productivity or performance; partial history and aliases can distort concentration. |
| Safety and regulatory assurance | Are hazards, safety constraints, and applicable regulatory obligations addressed? | Not generally assessed. Specific artifacts may be described if a supported rule is added. | Applicability is domain-specific; artifact presence cannot establish hazard control or compliance. |

## Metric-level score scale

Scores are ordinal summaries of a specific, reviewed metric rule. A score is allowed only when the rule documents its construct, formula, direction, applicable population, denominator, thresholds, evidence provenance, language/product coverage, and unknown behavior. A score cannot be inferred from a finding count or whether an analyzer ran.

| Metric score | 0–100 display | Label | Interpretation |
|---:|---:|---|---|
| 0 | 0 | Critical concern | Confirmed, high-consequence adverse evidence meets the rule's critical threshold. |
| 1 | 25 | Material concern | The rule identifies substantial adverse evidence. |
| 2 | 50 | Mixed | Evidence is mixed, close to a threshold, or materially uneven. |
| 3 | 75 | Generally positive | Available evidence meets most documented expectations with limited exceptions. |
| 4 | 100 | Strong evidence | Adequate, representative evidence consistently meets the metric's documented expectations. |

The metric 0–100 display is `score × 25`; these points communicate an ordinal category and are not empirically calibrated probabilities. For an averaged group score, use bands `[0,20)` critical, `[20,40)` material concern, `[40,60)` mixed, `[60,80)` generally positive, and `[80,100]` strong evidence. A score of 0 or 4 requires strong rule-specific evidence. Heuristic source candidates, unsupported languages, parse failures, missing artifacts, and unassessed outcomes do not receive numeric scores.

## Group scores and coverage

- Never produce a single overall CodeScan score. A company or system profile may value dimensions differently, and unlike dimensions are not meaningfully interchangeable.
- A group score may be shown only after its constituent metrics each have approved score contracts and the group has enough independent rated metrics under a documented, group-specific coverage rule.
- For an approved group, use the arithmetic mean of its included metric scores, with equal weights by default. Any alternative weights must be explicitly selected, documented, and shown. Round the display to an integer on the 0–100 scale; retain underlying metric values in detail.
- Always show the count of rated metrics, the applicable metric denominator, analyzer/file coverage where relevant, and a visible `provisional` label until the grouping and thresholds are calibrated against representative systems.
- Correlated measures (for example, complexity and long-method counts) must not be counted as independent evidence without a documented rationale.
- Show `Not scored` with a reason when a score contract, coverage, applicability, or required evidence is missing. Distinguish this from `Not assessed`, `Insufficient evidence`, and `Not applicable`.

## Visual treatment

For a scored metric/group, show a 0–4 ordinal label, a 0–100 value, a five-segment scale with the active segment, and rated/applicable coverage. Pair color with text and a numeric label; never rely on red/green or color alone. For unscored groups, show a neutral patterned/gray `Not scored` state rather than a zero-length bar or failure color. Link every summary group to its method and underlying evidence.

The HTML report renders all groups as unscored. It now shows a small set of v1.0 metric evidence states for selected Python complexity/security rules, static HTML accessibility candidates, and OSV advisories. These states are not numeric grades, and other metrics remain descriptive or unassessed.

The score-free evidence-status contract and the initial analyzer-to-metric map are documented in [`METRIC_ASSESSMENT_CONTRACT.md`](METRIC_ASSESSMENT_CONTRACT.md). Its JSON Schema is [`schemas/metric-assessment-v1.schema.json`](../schemas/metric-assessment-v1.schema.json). The records are emitted in `results.json` and shown in their relevant HTML detail groups; metric-specific denominator and validation work remains open.

## Research and competitor practice

- ISO/IEC 25010:2023 is used as the product-quality vocabulary and coverage check, not as a repository-only scoring recipe. It names functional suitability, performance efficiency, compatibility, interaction capability, reliability, security, maintainability, flexibility, and safety: [ISO record](https://www.iso.org/standard/78176.html).
- OWASP SAMM informs the separate delivery/security-assurance view across governance, design, implementation, verification, and operations: [SAMM model](https://owaspsamm.org/model/).
- SonarQube groups findings around security, reliability, and maintainability and supports rule-based quality gates. This demonstrates practical issue taxonomy and threshold configuration, not universal metric validity: [software qualities](https://docs.sonarsource.com/sonarqube-server/2025.1/user-guide/rules/software-qualities), [quality gates](https://docs.sonarsource.com/sonarqube-server/user-guide/quality-standards-administration/managing-quality-gates/introduction-to-quality-gates).
- The tertiary review *Qualities of Quality* identifies multiple ways of conceptualizing quality and validity concerns in common measures: [arXiv:2107.13687](https://arxiv.org/abs/2107.13687).
- CodeScan's metric-specific cautions and maintainability research are summarized in [software quality and maintainability](research/SOFTWARE_QUALITY_AND_MAINTAINABILITY.md) and [delivery and review](research/DELIVERY_AND_REVIEW.md).
