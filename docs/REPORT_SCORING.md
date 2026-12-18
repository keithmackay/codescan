# Report taxonomy and scoring rubric

## Why this taxonomy

CodeSpyglass should describe specific software and engineering properties rather than assign one vague “quality” grade. ISO/IEC 25010:2023 offers a nine-characteristic product-quality model; OWASP SAMM organizes security assurance practices across governance, design, implementation, verification, and operations. SonarQube's product taxonomy similarly separates security, reliability, and maintainability. These are useful organizing references, not proof that repository files can measure each construct.

Academic reviews find that quality constructs and commonly used measures are not interchangeable, and that validity evidence for familiar metrics is uneven. CodeSpyglass therefore keeps each metric's operational definition, scope, evidence, and limitations visible. The report must not treat missing evidence as a defect or turn code volume, smell counts, commits, or tool presence into an outcome score.

## Metric groups

The report presents product/system characteristics separately from delivery-process and organizational evidence. “Robustness” is a facet of reliability/resilience. To follow ISO/IEC 25010:2023, scalability is grouped under flexibility/adaptability, while performance efficiency covers time behavior, resource utilization, and capacity. These are not repeated as independent buckets.

| Group | Question | Current CodeSpyglass evidence | Important boundary |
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

## Five-point metric priority scale

The user authorized this scale on 2026-11-30. It replaces the earlier proposed 0–4 grades and 0–100 conversion. Lower numbers mean more urgent action; no percentage or probability is implied.

| Priority | Color | Reader label | Meaning within the metric's documented scope |
|---:|---|---|---|
| 1 | Red | Must fix | Evidence meets the metric's urgent-action criterion. Confirm the affected context and address the highest-risk condition first. |
| 2 | Orange | Strongly recommend fixing | Evidence supports a significant improvement that should be planned soon. |
| 3 | Yellow | Fix opportunistically | Evidence supports a bounded improvement to address during related work or when capacity permits. |
| 4 | Light green | Improve for best practice | The measured position is favorable; a specific improvement remains before the metric's best-practice target. |
| 5 | Dark green | Best practice | Available evidence meets this metric's highest stated criterion for the assessed scope. This does not certify the product or unmeasured behavior. |

Each graded metric uses the five explicit criteria in [the priority rubric](PRIORITY_RUBRIC.md). The rubric defines what is measured, which population applies, the thresholds or evidence triggers, coverage requirements, limitations, and how a higher grade could be reached. These are transparent triage rules, not empirically calibrated predictions of incidents, cost or company value.

A grade summarizes the observed metric evidence. A source-rule match can justify reviewing a candidate urgently while its exploitability or runtime effect remains unconfirmed. Keep that distinction in the explanation and next action. Do not describe an entire system as secure, reliable, accessible or best practice because one narrow metric receives grade 5.

## Evidence, applicability and improvement targets

- Grade the specific metric supported by evidence, with its method, affected population and coverage visible. Analyzer execution status and the grade remain separate.
- Unknown, insufficient, unsupported, not-assessed, context-only and not-applicable evidence stays ungraded with a plain-language explanation. An unavailable or unrun analyzer cannot establish a grade. A completed discovery or lookup may grade a measured visibility gap under its named rubric, such as missing conventional CI/docs or returned license identifiers. The action is to confirm or publish the needed evidence; the grade does not establish missing runtime capability, a legal defect or a confirmed product defect.
- Incomplete coverage does not erase an observed adverse condition. State what was found and what remains unchecked; do not extrapolate clean subset measurements to the whole repository. A separately labeled analysis-completeness metric may prioritize a measured coverage gap; that is follow-up on the scan, not a product-defect grade.
- Raw size, language, statement, resource and dependency counts can provide useful context without an inherent better/worse direction. Preserve them without manufacturing a quality grade.
- Modern source-quality priorities use project-origin files. Keep generated and vendor files in raw language measurements with their origin labels and coverage; disclose that exclusion from quality triage. Dependencies remain eligible for advisory/license assessment, including third-party packages.
- Every graded metric explains why it received its grade, what to do next, and a conditional target for improvement. A target describes evidence needed for a better grade; it promises no grade gain until a rerun or further evidence verifies the change.
- Drilldowns may show up to ten relative paths, numeric measurements or package examples. Never include matched source, commands, secrets or raw developer identities. Full normalized evidence remains available under its existing privacy contract.

## No aggregate score

CodeSpyglass does not average priorities or produce a blended group, codebase or company score. Different properties have different consequences, dependencies and evidence coverage. Grade counts describe how many metric actions fall in each band; they are not a total risk grade. Keep correlated measures independently named without treating them as independent votes for an overall result.

## Presentation and contracts

The opening report shows grades 1–3 first, with the metric, evidence-backed reason, next action and a direct drilldown. Grades 4–5, information gaps/context and technical evidence start collapsed. Pair every color with its number and exact reader label; preserve readable contrast and keyboard-accessible navigation. An ungraded metric uses a neutral state and a reason, rather than a zero or an empty red/green bar.

`priority_assessment_contract_version: "1.0"` and `priority_assessments` carry the new independently versioned records. The existing `metric_assessment_contract_version: "1.0"` / `metric_assessments` continue to represent score-free evidence interpretations and retain their schema. Their statuses are not silently converted to priorities. The outer result schema remains 1.0 and language-analysis capabilities remain independently versioned at 2.0. See [the assessment contracts](METRIC_ASSESSMENT_CONTRACT.md), [output fields](OUTPUT_SCHEMA.md), and [presentation contract](REPORT_PRESENTATION.md).

## Research and competitor practice

- ISO/IEC 25010:2023 is used as the product-quality vocabulary and coverage check, not as a repository-only scoring recipe. It names functional suitability, performance efficiency, compatibility, interaction capability, reliability, security, maintainability, flexibility, and safety: [ISO record](https://www.iso.org/standard/78176.html).
- OWASP SAMM informs the separate delivery/security-assurance view across governance, design, implementation, verification, and operations: [SAMM model](https://owaspsamm.org/model/).
- SonarQube groups findings around security, reliability, and maintainability and supports rule-based quality gates. This demonstrates practical issue taxonomy and threshold configuration, not universal metric validity: [software qualities](https://docs.sonarsource.com/sonarqube-server/2025.1/user-guide/rules/software-qualities), [quality gates](https://docs.sonarsource.com/sonarqube-server/user-guide/quality-standards-administration/managing-quality-gates/introduction-to-quality-gates).
- The tertiary review *Qualities of Quality* identifies multiple ways of conceptualizing quality and validity concerns in common measures: [arXiv:2107.13687](https://arxiv.org/abs/2107.13687).
- CodeSpyglass's metric-specific cautions and maintainability research are summarized in [software quality and maintainability](research/SOFTWARE_QUALITY_AND_MAINTAINABILITY.md) and [delivery and review](research/DELIVERY_AND_REVIEW.md).
