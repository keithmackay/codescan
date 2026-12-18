# Research notes: software quality and maintainability

## Standards and conceptual models

### ISO/IEC 25010:2023 — Product quality model

- **Source:** [ISO standard record and abstract](https://www.iso.org/standard/78176.html)
- **Use in CodeSpyglass:** The 2023 second edition defines nine product-quality characteristics. Use the model to check taxonomy coverage and terminology, including its current terms interaction capability and flexibility, while keeping maintainability, reliability, performance efficiency, security, compatibility, and safety distinct. Do not treat the model as a license to synthesize one score.
- **Limit:** The standard is a quality model; it does not prescribe that source-repository artifacts alone can measure each characteristic. Full text is paid.

### ISO/IEC 25019:2023 — Quality-in-use model

- **Source:** [ISO standard record](https://www.iso.org/standard/78177.html)
- **Use in CodeSpyglass:** Distinguish product/code properties from user outcomes such as effectiveness, efficiency, satisfaction, freedom from risk, and context coverage. This supports treating source metrics, URL lab metrics, and actual usability research as different evidence types.
- **Limit:** Site telemetry or automated audits cannot establish user satisfaction or quality-in-use without user/context data.

## Empirical research

### Lenarduzzi et al. (2020), “A Tool-Based Perspective on Software Code Maintainability Metrics: A Systematic Literature Review”

- **Source:** [Wiley / DOI 10.1155/2020/8840389](https://onlinelibrary.wiley.com/doi/10.1155/2020/8840389)
- **Use in CodeSpyglass:** Broad review of maintainability metrics and tools; useful for choosing metric families and documenting how definitions vary across tools. The review notes that LOC has limited/ambiguous relation to maintenance effort and multiple counting definitions.
- **Implementation consequence:** Report LOC as inventory only, not maintainability. Name the tool/parser/formula and retain component measures rather than presenting a single index as ground truth.

### Yamashita & Moonen (2013), “Do code smells reflect important maintainability aspects?”

- **Source:** [Journal of Software Maintenance and Evolution / DOI 10.1002/smr.1557](https://doi.org/10.1002/smr.1557)
- **Use in CodeSpyglass:** Investigates relations between code smells and maintainability aspects, supporting careful rule-level analysis.
- **Implementation consequence:** Smell detection is a prompt for review, not a system-level maintainability verdict. Preserve the specific rule and context.

### “A systematic review on the code smell effect” (2018)

- **Source:** [Journal of Systems and Software / DOI 10.1016/j.jss.2018.07.035](https://doi.org/10.1016/j.jss.2018.07.035)
- **Use in CodeSpyglass:** Synthesizes evidence on the practical effects of smells and highlights divergent results and inconsistent definitions.
- **Implementation consequence:** Definitions, false-positive cases, and rule provenance must be explicit; avoid using a total smell count as a quality rating.

### Chowdhury, Uddin & Holmes (2022), “An Empirical Study on Maintainable Method Size in Java”

- **Source:** [MSR 2022 paper (author-hosted PDF)](https://www.cs.ubc.ca/~rtholmes/papers/msr_2022_chowdhury.pdf), [arXiv record](https://arxiv.org/abs/2205.01842)
- **Use in CodeSpyglass:** Examines about 785,000 Java methods across 49 open-source projects and relates method size to change- and bug-proneness.
- **Limit:** The paper's population is Java OSS; its reported threshold should not be reused as a universal cross-language cutoff or automatic defect label.
- **Implementation consequence:** Keep method-length metrics language-specific and expose distributions/denominators; treat thresholds as configurable review aids.

### “An Empirical Evaluation of Impact of Refactoring On Internal and External Measures of Code Quality” (2015)

- **Source:** [arXiv:1502.03526](https://arxiv.org/abs/1502.03526)
- **Use in CodeSpyglass:** Examines internal code measures alongside external quality measures including resource utilization, time behavior, changeability, and analysability.
- **Implementation consequence:** Maintainability/code structure and runtime performance are different dimensions. A static code scan cannot replace measurement of a running system.

### “Software Code Quality Measurement: Implications from Metric Distributions” (2023)

- **Source:** [arXiv:2307.12082](https://arxiv.org/abs/2307.12082)
- **Use in CodeSpyglass:** Studies metric distributions across tens of thousands of OSS repositories, supporting distribution-aware interpretation rather than assuming one universal cutoff.
- **Limit:** Repository/tool/data selection influences observed distributions; population baselines are not customer-specific quality requirements.

### *Qualities of Quality: A Tertiary Review of Software Quality Measurement Research* (2021)

- **Source:** [arXiv:2107.13687](https://arxiv.org/abs/2107.13687)
- **Use in CodeSpyglass:** Synthesizes research that frames software quality variously as a heuristic, maintainability, holistic construct, structural property, or dependability. It raises validity concerns for commonly used measures.
- **Implementation consequence:** Name each construct narrowly; preserve measurement method and denominator; do not present an attractive numeric dashboard as proof that a construct is validly measured.

## Competitor taxonomy patterns

### SonarQube software qualities and quality gates

- **Sources:** [Software qualities](https://docs.sonarsource.com/sonarqube-server/2025.1/user-guide/rules/software-qualities), [quality gates](https://docs.sonarsource.com/sonarqube-server/user-guide/quality-standards-administration/managing-quality-gates/introduction-to-quality-gates)
- **Observed pattern:** SonarQube organizes rule findings around security, reliability, and maintainability, with configurable gates over issue counts, coverage, duplication, complexity, and review status.
- **Use in CodeSpyglass:** These three are useful top-level engineering concerns; the report also needs separate user, data, runtime, delivery, and continuity groups because CodeSpyglass evaluates broader diligence evidence.
- **Limit:** Vendor-defined severities and gates are product mechanics, not universal empirical score calibration. CodeSpyglass does not inherit Sonar rule severities or thresholds.

### Sonar's ISO/IEC 25010 overview

- **Source:** [ISO/IEC 25010 explained](https://www.sonarsource.com/resources/library/iso-iec-25010-explained/)
- **Use in CodeSpyglass:** A practical terminology crosswalk for the 2023 characteristic names, alongside the [ISO standard record](https://www.iso.org/standard/78176.html).
- **Limit:** Vendor explanatory material is secondary; the ISO model is the authoritative taxonomy source.

### OWASP SAMM assurance model

- **Source:** [OWASP SAMM model](https://owaspsamm.org/model/)
- **Observed pattern:** SAMM separates security assurance practice into Governance, Design, Implementation, Verification, and Operations, with practices under each function.
- **Use in CodeSpyglass:** Organize delivery and operational process evidence separately from product/code characteristics.
- **Limit:** SAMM is an organizational security maturity model and needs interviews/process evidence. A repository scan can only report selected artifacts and API events, not assign a SAMM maturity level.

## CodeSpyglass decisions informed by this literature

- Keep code size, complexity, smells, test signals, security findings, runtime performance, and user experience as separate evidence categories.
- Preserve raw measurements, measurement method, language/parser/tool versions, scope, confidence, and limitations.
- Avoid universal composite scores and unsupported cross-language comparisons.
- Keep the product property taxonomy, delivery-process evidence, and team continuity risks as related but distinct report sections.
- Validate each rule against representative synthetic positive, negative, and unknown cases; research citations do not replace implementation tests.
- Add thresholds only with a documented source/population or an explicitly customer-configured policy.
