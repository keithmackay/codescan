# CAST Highlight, Sigrid, and CodeDD: product and report review

**Reviewed:** 2026-11-18
**Purpose:** Capture report and product ideas worth considering for CodeSpyglass, and methodological choices to avoid. This is a desk review of vendor-published material and provided report examples, not an independent evaluation of any vendor or target.

- Provided CodeDD sample report (local reference; not distributed).

## What CAST Highlight provides

CAST Highlight is a portfolio-oriented software intelligence product with local command-line/code-reader analysis and a hosted portfolio portal. Its public material describes several use cases: Software Health, cloud maturity/readiness, software composition and OSS risk, green impact, AI opportunity and agentic readiness. It also offers surveys for business context, portfolio trends and benchmarks, role-based access, exports, APIs, and CI/CD integration. These are vendor-described capabilities, not independently verified outcomes. [Capabilities](https://www.castsoftware.com/highlight/capabilities) [Getting started guide](https://doc.casthighlight.com/gettingstarted/) [FAQ](https://doc.casthighlight.com/faq/)

### Publicly described Health criteria

CAST’s public Health pages describe three legacy factors:

| Factor | Public description | CodeSpyglass relevance |
| --- | --- | --- |
| Resiliency | Technology-specific patterns associated with short-term reliability and security concerns. | Keep reliability/resilience and security as distinct evidence areas; avoid inferring production defect likelihood from a source pattern alone. |
| Agility | Embedded documentation and readability practices intended to help a team understand and maintain an application. | Documentation and maintainability signals are useful, but should be contextual and traceable to evidence. |
| Elegance | Complexity-related measures. | Complexity is worth reporting as a review signal with thresholds and scope visible. |

The published 2020 Health page says its score is the straight average of these three factors and gives red/orange/green cutoffs. Factor pages from 2016 also publish separate cutoffs. These pages are dated and may describe an older implementation; they should not be assumed to explain every current Highlight score. [Software Health](https://doc.casthighlight.com/software-health/) [Resiliency](https://doc.casthighlight.com/software-resiliency/) [Agility](https://doc.casthighlight.com/software-agility/) [Elegance](https://doc.casthighlight.com/software-elegance/)

The FAQ describes a file-level scoring process in which detected patterns reduce a file’s starting points, then files are categorized by points lost. It explicitly calls Code Insights symptoms that may indicate deeper problems, and says a detected insight is not necessarily a problem on its own. This symptom framing is useful; the point-decrement score and proprietary color cutoffs are not sufficiently transparent or context-sensitive models for CodeSpyglass to copy as-is. [FAQ: health factors and Code Insights](https://doc.casthighlight.com/faq/)

### Scope and reporting workflow

The current guide describes scanning on the customer’s machine and uploading result packages to CAST’s portal. CAST says source code does not leave the machine; the result files can include anonymized metric IDs, file names, and cryptographic hashes, and are uploaded over HTTPS. The user guide also describes exclusions for tests, generated files, SCM/build/deployment folders, and separate files for dependencies, binaries, and third-party components. The guide explicitly notes that Health analysis is file-level and does not model logical links or dependencies among files. [Getting started: workflow and scope](https://doc.casthighlight.com/gettingstarted/) [FAQ: data handling](https://doc.casthighlight.com/faq/)

The portal presents portfolio-level views, per-application analysis, trends, benchmarks, code insights, and survey context. Raw exports and a public API are also described. The product combines source-derived scan results with user-provided survey data for some context and estimates. [Capabilities](https://www.castsoftware.com/highlight/capabilities) [FAQ: raw data and benchmarks](https://doc.casthighlight.com/faq/)

### Standards and method claims

CAST’s methodology page refers broadly to community standards and best practices, while the public Health materials reviewed here do not provide an auditable one-to-one mapping from each Health rule to a named external standard. [Indicators & Methodology](https://doc.casthighlight.com/indicators-methodology/)

[ISO/IEC 5055:2021](https://www.iso.org/standard/80623.html) is a published international standard for automated source-code quality measures. CAST materials for other products may mention ISO/IEC 5055; this review found no public basis to claim that the legacy Highlight Health factor scores are directly compliant with, or mapped comprehensively to, ISO/IEC 5055. CodeSpyglass should only claim standards alignment when a specific rule is traceably mapped and its scope and limits are documented.

CAST also describes a maintenance-effort estimate based on COCOMO II and survey inputs such as maintenance effort, change, team skill, and turnover. COCOMO II is an estimation model; these inputs do not turn an effort estimate into an observed code-quality measurement. Any future CodeSpyglass effort estimate would need disclosed assumptions, calibration evidence, and uncertainty. [Software Maintenance Estimates](https://doc.casthighlight.com/software-maintenance-estimates/)

### What the provided CAST report does well for investors

The 22-page November 2026 report opens with a short portfolio narrative, then a findings table with separate summary, impact, level-of-effort, and supporting-detail columns. The next executive page maps risk themes across the target’s applications and describes the value of remediation. It then separates out application-level quality, vulnerability detail, dependency aging, and license exposure. Useful design choices are the two-stage narrative (what matters, then what to do), explicit prioritization and effort, component-level comparisons, and direct supporting detail. The client and target identifiers, precise metrics, estimates, and recommendations in this sample are engagement-specific and must not be transferred to CodeSpyglass.

## Sigrid / Software Improvement Group

### Product and measurement approach

Sigrid is SIG’s portfolio software assurance platform. Current product material describes maintainability, architecture and modernization, security, and open-source health with board-oriented reporting and configurable objectives. SIG currently says its maintainability model is based on ISO/IEC 25010, benchmarked against tens of thousands of systems, and its lab is accredited to ISO/IEC 17025; these are vendor statements and should be evaluated at the scope and version of the model. [Sigrid Core](https://www.softwareimprovementgroup.com/sigrid-core/) [Maintainability Model update](https://www.softwareimprovementgroup.com/blog/maintainability-model-2024-update/)

SIG’s Tech DD interpretation guide describes a 1–5-star maintainability rating relative to its benchmark, and separates open-source exposure into known vulnerabilities, freshness, license usage, activity, stability, and dependency management. It advises deal teams to focus on critical findings, their spread across systems and categories, and the potential effort to address them. The guide emphasizes context: a low star rating is benchmark-relative, and a risk class is not automatically a deal conclusion. [SIG Tech DD interpretation guide](https://docs.sigrid-says.com/workflows/tech-dd-guide-interpretation.html)

SIG’s reporting guidance is especially relevant to CodeSpyglass’s audience: start with deal-relevant red flags and high-risk mitigations, cost implications, and prioritized recommendations; include an executive summary, separate chapters by finding area, and scope/methodology; avoid unsupported absolute language and long code excerpts; and be careful about sharing filenames or snippets. It explicitly cautions against turning code measurements into conclusions about team skills. [SIG Tech DD reporting guide](https://docs.sigrid-says.com/workflows/tech-dd-guide-reporting.html)

SIG’s product material also describes security findings grouped against OWASP Top 10 and mappings to OWASP ASVS, NIST SP 800-53, PCI DSS, CIS/SANS Top 20, and CWE. These are product mapping capabilities, not evidence that a scanned system complies with those standards. CodeSpyglass should only show a standards crosswalk when each rule, version, evidence source, and coverage limitation is documented; it must not imply certification or conformance from a category label. [Sigrid Core](https://www.softwareimprovementgroup.com/sigrid-core/)

### What the provided SIG report contributes

The supplied 2021 benchmark report is not a target-specific diligence output, but it shows SIG’s measurement narrative: raw measures roll into quality profiles, system characteristics, ISO/IEC 25010 sub-characteristics, and an overall rating. It then connects maintainability and technical debt to estimated maintenance cost and renovation scenarios. This gives readers a path from code construction to ownership economics. For CodeSpyglass, the transferable idea is to explain the economic relevance of evidenced technical exposure; any cost or payback figure must remain a separately labeled scenario with disclosed assumptions, not a scan fact.

## CodeDD

The supplied CodeDD site and November 2026 report example identify [codedd.ai](https://codedd.ai/) as its product website. Its published workflow combines deterministic inventory and complexity/dependency checks with LLM file review, architecture mapping, cross-file contextualization, finding consolidation, portfolio dashboards, and PDF/JSON/CSV outputs. The vendor documentation says security findings are checked for evidence before they affect scores, and the local-first CLI can analyze files on the user’s machine. These are vendor-described features and handling practices. [CodeDD overview](https://codedd.ai/documentation/overview) [Audit process](https://codedd.ai/documentation/audit-process-overview) [File analysis](https://codedd.ai/documentation/ai-powered-file-analysis)

CodeDD’s example report has a one-page executive dashboard followed by separable drilldowns: code-health benchmarking, repository variation, vulnerability totals and package-level detail, license compliance, codebase composition, technology stack, dependency freshness and exposure, key-person concentration, and engineering effort allocation over time. The opening dashboard emphasizes ownership-relevant indicators rather than a long list of raw analyzer metrics. The sequence is useful: decision-facing indicators first; details and time-series context after.

CodeDD’s published score formula is a weighted composite of code-quality debt, validated-security debt, and test-coverage debt. That offers a clear example of exposing a score’s components and portfolio aggregation method, but CodeSpyglass should not copy the weights, score bands, benchmarks, or remediation amounts without validating its own constructs, denominators, and calibration. Keep a trace from every rollup to its lower-level evidence and keep unknown coverage out of “good/bad” conclusions. [CodeDD scoring method](https://codedd.ai/documentation/audit-consolidation-risk-scoring)

The current CodeDD documentation also describes architecture graphs and repository “scale readiness” checklists with explicit evidence levels and states such as Met, Not met, Not assessed, and Doesn’t apply. It treats unknown as different from absence, distinguishes static evidence from AI-inferred relationships, and ties any tier to evidence coverage. This evidence-state model is useful for CodeSpyglass’s architecture and data-layer work, even though CodeSpyglass should not copy CodeDD’s specific tiers. [Architecture analysis and mapping](https://codedd.ai/documentation/architecture-analysis-mapping)

CodeDD’s public example dashboard includes a “Standards” indicator, and its security findings documentation describes OWASP categories and CWE identifiers. In the public materials reviewed, the CodeDD code-health “Standards” dimension is not tied to a clearly specified external software-quality standard or a clause-by-clause compliance method. Its ISO/IEC 27001 and SOC 2 claims apply to CodeDD’s own security assurance program, not to the customer code under review. CodeSpyglass should keep those scopes distinct and require an explicit, versioned rule-to-control mapping before showing a standards result. [CodeDD overview](https://codedd.ai/documentation/overview) [Security findings](https://codedd.ai/documentation/security-findings-issue-compass) [Compliance and certifications](https://codedd.ai/documentation/compliance-certifications)

## Recommended CodeSpyglass investor-facing report

The best common pattern is a short investment readout followed by drilldowns, not a large dashboard of equally weighted “quality” dimensions. SIG’s reporting guidance grounds the report in the deal question; the CAST sample shows a concise findings/impact/effort structure; CodeDD shows how security, people, technology, and trends can be surfaced at a glance and explored by component.

### Page 1: Executive risk brief

- State the codebase scope and coverage in plain terms: systems/repositories included, source footprint, languages, exclusions, and analyzers that were incomplete or unavailable.
- Lead with the highest-significance evidence available: critical/high known advisory matches; other explicitly severity-ranked findings; license/ownership uncertainties; concentrated maintainability or architecture signals; and key-person/development-allocation signals where observed.
- Use a short ranked table: **risk area, what the scan observed, why an investor may care, confidence/coverage, and what to confirm or do next**. Keep analyzer facts separate from analyst interpretation. “Why it may matter” must be cautious and explain the potential ownership, remediation, continuity, IP, or growth concern without declaring an investment outcome.
- Summarize strengths only where the scan has positive, metric-specific evidence. Don’t treat an empty finding list or an unassessed metric as a strength.
- Show no single overall score by default. Use explicit severity only when the evidence source has a severity model; otherwise say “review candidate” or “not assessed.”

### Following sections: evidence before appendix

1. **Target and scan profile:** codebase composition, architectural/component map when supported, languages, dependency exposure, scan coverage, and method limitations.
2. **Prioritized risk areas:** security, open-source/IP, maintainability/change cost, architecture and growth fit, delivery/test evidence, team concentration, and operational resilience. Give each a brief finding summary before technical detail.
3. **Risk detail:** expandable component/package/finding detail with stable IDs, evidence references, scope, confidence, and limits.
4. **Technical appendix:** metric definitions, analyzer status, complete evidence through JSON/CSV, and scoring glossary.

### Decision-use constraints

- **No automatic financial materiality.** Do not infer transaction price impact, annual run cost, remediation dollars, headcount, or payback from LOC or issue counts. If analysts add an estimate, label it as an assumption-based scenario with method, ranges, and owner.
- **No unsupported risk ranking.** Sort by source severity or an explicitly reviewed rule. If CodeSpyglass lacks severity and impact evidence, don’t imply that raw finding counts establish priority.
- **No implicit risk-free result.** A passed scan means only that the configured rules and data sources returned no matching records within their coverage.
- **No AI narrative without provenance.** Any future agent-written interpretation must cite findings and distinguish observed fact, inference, and question for management.
- **Protect deal confidentiality.** Avoid exposing developer names, absolute paths, or source excerpts by default. Keep user-authored commentary and scan-derived evidence attributable and separate.

## Ideas to keep for future CodeSpyglass discussion

1. **Separate views for different decisions.** Keep code-level findings, delivery/process evidence, OSS composition, and business context distinct, while letting a reader move between them. A single label such as “quality” obscures what was measured.
2. **Show scope and exclusions early.** Report scanned languages/files, skipped or unsupported inputs, and intentional exclusions. Explain how test, generated, vendored, and build artifacts were treated and why.
3. **Make every insight drillable.** Show a concise summary first, then a metric definition, method, coverage, limitations, and underlying evidence. A pattern should be framed as a review lead rather than a defect verdict.
4. **Report per-language and per-component results.** Portfolio and application breakdowns are useful, but a dominant language must not hide a weak or unassessed component. Keep denominators visible and avoid opaque weighted averages.
5. **Support repeatable snapshots.** Save tool/rule versions, scope configuration, and timestamps so trend comparisons can be limited to comparable runs.
6. **Offer optional context gathering.** Surveys can capture ownership, business criticality, operational context, or maintenance practices that source inspection cannot reveal. Keep responses separate from observed scan facts, identify the source, and show uncertainty.
7. **Treat privacy as an output property.** Provide a manifest of fields written to every artifact, support local/offline review, and make identifiers, paths, and hashes explicit. Do not imply that a file is anonymous just because the metric names are coded.
8. **Publish a reproducible rule catalog.** Give each rule a stable ID, definition, examples, applicability, language coverage, evidence requirements, thresholds, provenance, confidence, and known blind spots. This aligns with CodeSpyglass’s contribution-bundle goal.

## Approaches to avoid or constrain

- **Avoid a blended headline score built from unlike dimensions.** A simple mean can let strong results conceal a significant security, maintainability, or coverage gap. CodeSpyglass currently uses score-free evidence states for a narrow set of contract-backed metrics; preserve that restraint until domain-specific scoring is defensible.
- **Do not treat vendor-relative quartiles as universal standards.** CAST says its benchmarks use anonymized active-portfolio data and statistical quartiles that are refreshed over time. Such a comparison can be useful context, but it depends on selection, language, application type, and population definition. CodeSpyglass should not imply a benchmark is normative.
- **Do not equate patterns with outcomes.** A source pattern does not establish exploitability, outage likelihood, defect probability, accessibility conformance, or user impact. Require human review or stronger evidence for those claims.
- **Do not present LOC-based effort or technical-debt amounts as facts.** Model outputs depend on calibrated assumptions and survey answers. If explored, show the model, inputs, sensitivity, uncertainty, and validation history, and keep estimates out of observed metrics.
- **Do not claim standards conformance from thematic similarity.** Name the exact standard clause or control, map the tested rule to it, and state what the scan cannot determine. Do not borrow a standard reference from a different product in the same vendor portfolio.
- **Do not average across language populations without showing their distribution.** Explain per-language coverage and aggregation, and keep minority components visible.
- **Do not make the upload/portal workflow mandatory for CodeSpyglass’s core value.** A self-contained local report better matches CodeSpyglass’s free, portable, diligence use case. Integrations and hosted collaboration can remain optional future capabilities.

## Candidate CodeSpyglass follow-up questions

- Can we add consistent per-language/component summaries without introducing an overall score?
- Which exact rules can be mapped to ISO/IEC 5055 or other standards, and what paid-standard access or expert review is required to validate those mappings?
- Should we support optional analyst-supplied context forms later, and how should those fields be separated from scan-derived facts in JSON and HTML?
- What snapshot metadata is required to decide whether two scans can be compared?
- Can a report privacy manifest be generated from the actual serialized fields so it stays accurate as the schema changes?
- What is the smallest risk-led summary that supports screening and IC discussion without implying a synthetic company-quality grade?
- Which financial translation fields should be user-supplied and scenario-based, rather than inferred from code?

## Sources

- [CAST Highlight capabilities](https://www.castsoftware.com/highlight/capabilities)
- [CAST Highlight Getting Started Guide](https://doc.casthighlight.com/gettingstarted/)
- [CAST Highlight FAQ](https://doc.casthighlight.com/faq/)
- [Software Health](https://doc.casthighlight.com/software-health/) — page dated 2020-03-14
- [Software Resiliency](https://doc.casthighlight.com/software-resiliency/) — page dated 2016-03-08
- [Software Agility](https://doc.casthighlight.com/software-agility/) — page dated 2016-03-11
- [Software Elegance](https://doc.casthighlight.com/software-elegance/) — page dated 2016-03-11
- [Indicators & Methodology](https://doc.casthighlight.com/indicators-methodology/)
- [Software Maintenance Estimates](https://doc.casthighlight.com/software-maintenance-estimates/) — page dated 2017-05-29
- [ISO/IEC 5055:2021](https://www.iso.org/standard/80623.html)
- [Sigrid Core](https://www.softwareimprovementgroup.com/sigrid-core/)
- [SIG Maintainability Model update](https://www.softwareimprovementgroup.com/blog/maintainability-model-2024-update/)
- [SIG Tech DD interpretation guide](https://docs.sigrid-says.com/workflows/tech-dd-guide-interpretation.html)
- [SIG Tech DD reporting guide](https://docs.sigrid-says.com/workflows/tech-dd-guide-reporting.html)
- [SIG Tech DD introduction](https://docs.sigrid-says.com/workflows/tech-dd-introduction.html)
- [CodeDD overview](https://codedd.ai/documentation/overview)
- [CodeDD audit process](https://codedd.ai/documentation/audit-process-overview)
- [CodeDD file analysis](https://codedd.ai/documentation/ai-powered-file-analysis)
- [CodeDD consolidation and scoring](https://codedd.ai/documentation/audit-consolidation-risk-scoring)
- [CodeDD architecture analysis](https://codedd.ai/documentation/architecture-analysis-mapping)
- Provided report examples: Provided sample report (local reference; not distributed), `SIG 2021 Benchmark Report` (local reference; not distributed), and `CodeDD Features and Output Examples` (local reference; not distributed).
