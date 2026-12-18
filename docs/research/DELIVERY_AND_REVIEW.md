# Research notes: delivery, collaboration, and review

## Delivery performance research

### DORA research program and annual reports

- **Sources:** [DORA research reports](https://dora.dev/research/), [Google Cloud documentation on DevOps capabilities](https://cloud.google.com/architecture/devops)
- **Use in CodeSpyglass:** Provides a research-backed vocabulary for software delivery performance and organizational capabilities. It motivates looking for CI/CD and review evidence while recognizing that a repository scan sees configuration and partial events, not deployment outcomes or team capability end-to-end.
- **Limit:** DORA measures require operational/service and process data. A workflow file or PR count cannot establish deployment frequency, lead time, change failure rate, recovery time, or organizational performance.
- **Implementation consequence:** Report “artifact detected” or provider-returned event counts. Do not label a team high/low performing from repository evidence alone.

## Code review research

### Bacchelli & Bird (2013), “Expectations, outcomes, and challenges of modern code review”

- **Source:** ICSE 2013, [DOI 10.1109/ICSE.2013.6606617](https://doi.org/10.1109/ICSE.2013.6606617), [author-hosted PDF](https://www.cabird.com/pubs/bacchelli2013eoc.pdf)
- **Use in CodeSpyglass:** Empirical work at Microsoft finds modern code review serves goals beyond defect detection, including knowledge transfer, awareness, and alternative solutions.
- **Implementation consequence:** PR/review counts and reviewer distributions are incomplete proxies for collaboration quality. Avoid judging review effectiveness from event counts alone.

### McIntosh et al. (2014), “The impact of code review coverage and code review participation on software quality: A case study of the Qt, VTK, and ITK projects”

- **Source:** [Proceedings / DOI 10.1145/2568225.2568262](https://doi.org/10.1145/2568225.2568262)
- **Use in CodeSpyglass:** Studies review coverage/participation in relation to post-release defects across three projects.
- **Limit:** Observational case studies and project-specific process data do not establish a universal review threshold or causal effect for every organization.
- **Implementation consequence:** If review coverage is reported, define denominator/window/provider semantics and show access gaps; do not turn it into a maturity grade.

## CodeSpyglass decisions informed by this literature

- Separate configuration presence, recorded activity, measured outcomes, and inferred capabilities.
- Keep historical windows, host permissions, pagination limits, and missing data visible.
- Do not rank individual developers or equate activity volume with performance.
- Treat process maturity as an evidence set that requires analyst context.
