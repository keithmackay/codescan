# Research notes: frontend accessibility, usability, and performance

## Standards and evaluation guidance

### WCAG 2.2

- **Source:** [W3C Recommendation](https://www.w3.org/TR/WCAG22/), [W3C announcement](https://www.w3.org/WAI/news/2023-10-05/wcag22rec/)
- **Use in CodeSpyglass:** Primary standard for organizing web accessibility checks. Record criterion/version when a tool maps an issue to WCAG.
- **Limit:** Automated checks cover only a subset of criteria. A passing tool score is not a conformance determination.

### W3C WAI accessibility evaluation guidance

- **Sources:** [Evaluating web accessibility](https://www.w3.org/WAI/test-evaluate/), [selecting evaluation tools](https://www.w3.org/WAI/test-evaluate/tools/selecting/)
- **Use in CodeSpyglass:** Requires combining automated results with knowledgeable human evaluation. W3C explicitly says no tool alone can determine whether a site meets accessibility standards.
- **Implementation consequence:** Automated accessibility findings must be described as issues/signals within a tool's scope; final conformance claims require human evaluation.

### ISO/IEC 25010 and 25019

- **Sources:** [Product quality model, ISO/IEC 25010:2023](https://www.iso.org/standard/78176.html), [quality-in-use model, ISO/IEC 25019:2023](https://www.iso.org/standard/78177.html)
- **Use in CodeSpyglass:** Keep product quality (including performance efficiency and usability) distinct from user outcomes such as effectiveness, satisfaction, and context coverage.

## Web performance evidence

### Core Web Vitals

- **Sources:** [Web Vitals overview](https://web.dev/articles/vitals), [threshold methodology](https://web.dev/articles/defining-core-web-vitals-thresholds)
- **Use in CodeSpyglass:** For URL assessment, record LCP, INP, and CLS when available and the measurement population/device/source. Current Google guidance uses the 75th percentile for field evaluation.
- **Limit:** Lighthouse lab runs cannot measure real user interaction-based INP; TBT is a lab proxy. Field data may be unavailable for low-traffic pages and covers a trailing period rather than a single-run state.

### Lighthouse and PageSpeed Insights

- **Sources:** [Lighthouse overview](https://developer.chrome.com/docs/lighthouse/overview), [PageSpeed Insights API guide](https://developers.google.com/speed/docs/insights/v5/get-started), [PSI data details](https://developers.google.com/speed/docs/insights/v5/about), [CrUX History API](https://developer.chrome.com/docs/crux/history-api)
- **Use in CodeSpyglass:** Lighthouse provides versioned lab diagnostics across performance, accessibility, best practices, and SEO. PageSpeed Insights combines Lighthouse lab results with CrUX field data when available, so it is a convenient one-off check but duplicates Lighthouse for lab measurements. Use the CrUX daily/History APIs as the preferred field-data path for programmatic performance tracking.
- **Limit:** Lab results vary by environment and do not substitute for real-user measurements. Google's PSI API documentation currently says it plans to discontinue including CrUX field data and recommends the CrUX API or History API instead. PSI may be kept as an optional one-off cross-check, not a second lab score. CrUX History requires an API key and returns overlapping rolling collection periods; document data availability and API terms/quotas.

## Usability research

### Huang (2005), “Web performance scale”

- **Source:** *Information & Management*, DOI [10.1016/j.im.2004.06.003](https://doi.org/10.1016/j.im.2004.06.003)
- **Use in CodeSpyglass:** Develops and validates perceived web performance measures across utilitarian and hedonic aspects using studies with web users.
- **Implementation consequence:** Technical speed measures cannot fully stand in for users' perceived experience. A separate URL tool can collect objective page diagnostics; usability judgments still need task-based human evaluation or user research.

## Source-repository frontend signals

The main repository scan can identify frontend files, declared accessibility tools/tests, WCAG/ARIA references, semantic markup/accessible-name patterns, and selected static issues where parser support exists. It should label these as source evidence. It cannot determine rendered contrast, keyboard order, screen-reader behavior, dynamic state accessibility, task completion, or conformance.

## CodeSpyglass decisions informed by this literature

- Add frontend accessibility evidence to repository analysis, but keep it distinct from the standalone URL audit.
- The URL tool should capture tool/version, audit date/time, URL/page, device/emulation, Lighthouse lab values and request/transfer diagnostics, tool audit IDs, and CrUX field-data availability/window/percentiles.
- Keep repeated snapshots comparable by preserving run settings and raw metrics; do not treat one lab score as a performance trend or user outcome.
- Keep Google Trends as optional search-interest context only. It does not measure an individual website's loading performance, accessibility, or usability.
- Do not claim WCAG conformance from automated audit results; include manual review questions and sampled-page limitations.
