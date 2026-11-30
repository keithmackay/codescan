# CodeScan report presentation

## Purpose

CodeScan is a free, locally run tool that helps an analyst understand the evidenced quality, complexity, risks, and challenges in a codebase. Its primary handoff report will be an HTML document that is readable offline and makes it easy to move from an at-a-glance assessment to the method and underlying evidence.

The report is designed first for a private-equity investor who is financially fluent and moderately technical, and needs a concise view of codebase risk rather than a raw analyzer dump. It supports expert review. It does not replace diligence judgment, claim that static evidence proves runtime outcomes, or collapse unrelated dimensions into a single overall risk score. The evidence taxonomy and guarded 0–4 metric rubric are defined in [`REPORT_SCORING.md`](REPORT_SCORING.md). Competitive report patterns and constraints are recorded in [`research/COMPETITIVE_REPORTING_REVIEW.md`](research/COMPETITIVE_REPORTING_REVIEW.md).

## Reader flow

### 1. Investor risk brief

Start with a concise view of the codebase footprint, scope, major evidence-backed exposures, and incomplete checks. Use a short table to connect each risk area to what the scan observed and what a deal team should confirm. Prioritize:

- known security advisories with source severity and affected package context;
- repository-level secret-file-name candidates, clearly identified as filename heuristics and linked to evidence; never say a secret value was found unless a separate analyzer verified that claim;
- license, version-age, and dependency-management evidence, without making legal conclusions;
- maintainability and complexity review candidates;
- architecture, data-layer, operational, and growth-readiness evidence;
- contributor concentration, engineering activity, and delivery/test/process evidence; and
- scope or analyzer gaps that weaken confidence in an otherwise empty result.

Use plain language and clarify whether a signal is an external advisory, an analyzer review candidate, descriptive evidence, or an unassessed area. The summary states that no total risk grade or deal-price recommendation is produced. No dollars, remediation time, loss exposure, or payback may be inferred from code volume or candidate counts. An analyst can add a separate, attributed scenario with assumptions and uncertainty.

Show vulnerability counts only with their lookup state. When the advisory lookup is skipped or was not recorded, show an unassessed marker such as an em dash, not a zero; for partial/failed lookup, label any counts as incomplete. Apply the same rule to source-analysis candidate counts when the relevant analyzer was skipped. A zero after a completed check means no records matched within that check's scope, not proof of no exposure.

The technical dimension index stays collapsed until requested. A concise prioritized view comes first; full metric definitions and evidence follow beneath it. For each signal card or row, include:

- the metric name and the question it addresses;
- the assessment status and visual indicator;
- the measured value or evidence count, when available;
- the reason for the status in plain language directly in the summary, with method detail behind the link;
- an action-oriented improvement opportunity when evidence supports one; and
- a link to the metric explanation and evidence.

Show both positive evidence and improvement opportunities. Render optional recommendations with an explicit recommendation label, separate from analyzer evidence. The current narrow rule candidates carry review suggestions that emphasize confirmation and context before remediation. Do not describe a missing signal as a defect. Do not use a blended company or codebase score.

Detailed metric cards remain under the full assessment taxonomy (for example Reliability & Resilience, Security & Privacy, Maintainability & Changeability, Performance Efficiency, Flexibility/Scalability, Accessibility & Usability, and Delivery Governance & Collaboration). Show a numerical rating only when an approved metric contract defines its interpretation and evidence coverage. The current report uses no overall grade; severity labels are preserved only when supplied by an analyzer. Evidence-state counts are not scores.

### 2. Target and scan profile

Provide a raw, descriptive view of what CodeScan observed: languages and LOC, repository shape, dependencies, tests and coverage artifacts, documentation, process files, history scope, analyzers run or skipped, and detected architecture/data-layer/observability signals. Keep description distinct from interpretation.

### 3. Risk-area details and evidence

Give every reported metric or finding a detail page or clearly navigable section containing:

- what the metric means and why it matters;
- the exact measurement or detection rule, including threshold and unit where applicable;
- the status and the evidence that led to it;
- the applicable file, time, language, and coverage denominators, units, and scope when known;
- confidence in the evidence interpretation (not product quality), unsupported/unknown behavior, caveats, and analyzer status; and
- one-click drilldowns to the raw evidence entry and source location when available.

Finding details provide a route back to their assessment dimension as well as to the report summary, every dimension has a return link to the dimension cards, and ungrouped evidence has a route back to its section. Metric evidence references to findings and analyzer status resolve to their HTML detail targets; missing analyzer status remains explicit text. An analyst should be able to follow a summary status to its explanation and then to the evidence without searching the JSON manually. Project-description dependency, advisory, and license counts link to their evidence groups; application-layer counts link to per-file classifications in the normalized JSON.

## Assessment vocabulary

Use metric-specific, non-blended statuses. The report includes a collapsed in-page glossary for assessment and coverage labels so readers can interpret the handoff without consulting source documentation. The initial vocabulary is:

| Status | Meaning |
|---|---|
| `positive_evidence` | Available evidence supports a stated strength or established practice under this metric's rule. |
| `mixed_evidence` | Evidence supports both positive and improvement signals, or coverage is uneven. |
| `attention_candidate` | A specific, traceable condition merits human review or an improvement action. This is not automatically a confirmed defect or risk. |
| `insufficient_evidence` | Inputs or coverage are inadequate for an assessment. |
| `not_assessed` | No supported analyzer/rule evaluated this metric. |
| `not_applicable` | The metric is demonstrably irrelevant to the repository scope, with the reason recorded. |

Summary cards distinguish evidence available, no linked records after completed checks, partial or skipped checks, and dimensions with no current analyzer. A zero linked-record count is explicitly not an absence-of-risk conclusion. These states remain separate from numeric scoring.

Each status needs a metric-specific rule and evidence. A heuristic finding, absent artifact, unsupported language, parse failure, and zero measured value must remain distinct. If the current analyzer only emits descriptive evidence, present it descriptively without assigning a quality status. Metric-level numeric grades and group summaries follow [`REPORT_SCORING.md`](REPORT_SCORING.md); no overall grade is permitted.

Color may reinforce a status but must never be its only signal. Pair color with text, icon/shape, and accessible contrast. Do not use red/green alone to imply severity or quality.

## Interaction and visual design

- Keep the summary compact and scannable; place secondary method and evidence detail behind native expandable sections or links.
- Use semantic headings, landmarks, lists, tables with headers, keyboard-visible focus, and responsive layouts.
- Include a table of contents with links to metric details, scan scope, the scoring guide, and a clear route back to the summary.
- Keep the complete metric taxonomy behind a native disclosure so it does not crowd out the investor summary; retain direct links into its detailed evidence sections.
- Use native `<details>`/`<summary>` for optional evidence expansion unless usability review supports a stronger accessible pattern.
- Render finding records as collapsed native disclosures with a compact ID/category/title summary. Keep the full finding text, evidence, limitations, and return links inside the expanded detail so large scans remain scannable while retaining a keyboard-operable path to each item.
- Avoid dashboards that require hover, dense charts with unexplained scales, or large undifferentiated evidence dumps.
- Preserve stable metric/finding IDs so the HTML report can be reconciled with `results.json`.

## Output and implementation constraints

- `report.html` becomes the primary reader-facing artifact. Keep `results.json` as the normalized evidence contract, `files.csv` for inventory analysis, and `report.md` as a lightweight text alternative.
- Render from the same scan result model; do not rescan files or invent a second interpretation in the HTML renderer.
- Make the HTML self-contained and usable offline. Bundle its CSS; do not load remote scripts, fonts, analytics, or other resources. Prefer no JavaScript; native anchors and disclosure elements provide the initial interactions.
- Escape all repository-controlled text and attribute values. Render source paths and evidence as text, never as trusted HTML. Do not embed raw source excerpts or secret values.
- Bound long reader-facing text and evidence tables, clearly indicate clipping, and link to the complete normalized JSON rather than silently dropping details.
- Keep the standalone public-URL assessment's output/schema separate unless a later design explicitly establishes a shared presentation contract.

## Validation criteria

- Every summary card links to a detail and evidence location; every assessment explains its source, method, scope, and limits.
- Summary values reconcile with `results.json` and `files.csv`; unsupported/unknown analyzers are visible and never colored as failures.
- Synthetic examples cover positive evidence, mixed evidence, attention candidates, no evidence, unsupported analyzers, partial coverage, parse failure, and malicious HTML text.
- Manual review confirms useful scan-to-evidence navigation, readable density, responsive layout, keyboard operation, and screen-reader structure.
- The HTML has no external network dependencies, never emits secrets or unapproved developer identities, and safely renders hostile project strings.

## Initial manual browser review

On 2026-11-17, the generated CodeScan self-scan report was inspected in Chromium at a 390 CSS-pixel viewport. The document width remained 390 pixels (no horizontal overflow), the report navigation wrapped into readable rows, and the metric detail sections remained readable. The report had 60 native disclosures, all closed on initial load, and 11 finding cards. Internal fragment links resolved to existing elements. Keyboard focus reached the skip link and then the Summary navigation link; a native `<details>` summary showed a visible focus outline and toggled with Space in the initial review. The browser console was clear after adding an inline empty favicon to prevent a missing-icon request.

A follow-up browser review on 2026-11-17 after summary and navigation changes again used a 390 × 844 CSS-pixel viewport. The document width remained 390 pixels with no horizontal overflow. Keyboard focus reached the skip link and Summary link in order; the skip link showed a solid 3-pixel focus outline. The browser console reported zero messages. This remains a first-pass review on the project's own report; a full screen-reader pass and a large report with production-sized evidence remain open, and this note is not conformance certification.

A further review on 2026-11-18 checked the current report at 390 × 844 and 1365 × 900 CSS pixels. Neither viewport had horizontal overflow. At 390 px, the document was 26,174 CSS pixels tall and had 61 native disclosures, all closed by default. The status glossary opened by pointer and toggled closed with Space while focused; keyboard focus showed a 3-pixel outline on the skip link. Chromium reported no console errors or warnings. This scan contains 111 files and is not a production-sized report; large-report density and assistive-technology review remain open.

A synthetic scale check on 2026-11-18 rendered 500 findings with one evidence record and one limitation each. The standalone HTML was 388,734 bytes, contained 500 finding disclosures (all closed by default), and had no external links. Finding summaries expose the finding ID, category, and title; opening one reveals its interpretation, evidence, limitations, and return navigation. This structural check reduces the visible detail density but does not replace browser review on a representative large repository or screen-reader testing.

An intermediate self-scan generated after adding collapsed finding summaries was 81,093 bytes with 11 finding disclosures closed by default. This output predates the investor risk brief and is retained here only as historical implementation evidence; the later review below covers the current summary layout.

The investor-summary layout was revised on 2026-11-18 and reviewed in Chromium at 390 × 844 and 1365 × 900 CSS pixels. Both viewports had no document-level horizontal overflow. The top risk table reflows into labeled cards on mobile (no inner horizontal scrolling), and the assessment-dimension index and finding disclosures start closed. Space toggles the dimension index when its summary has focus. The browser console had no messages and the report made no external requests. The sample report output is a self-scan with optional vulnerability and license lookups skipped; it does not represent a target assessment. Screen-reader review and testing on a representative large target remain open.

At the initial investor-relevance revision, the self-scan was 87,280 bytes with 12 finding disclosures. A 390 × 844 Chromium check found no document overflow; the table retained its three labeled columns, findings were closed, and the console had no errors or warnings. The current self-scan below includes the later keyboard-access improvement; neither self-scan is a target diligence result.

On 2026-11-19, a browser semantic/keyboard review of that self-scan found one H1, a banner/main/navigation structure, 22 labeled report regions, five data tables with headers, no duplicate IDs, no links without accessible text, and no disclosures missing summaries. The first Tab reaches the skip link with a visible 3-pixel focus outline. A narrow output privacy scan across `report.html`, `results.json`, `files.csv`, and `report.md` found no email-like strings, home-directory absolute paths, private-key markers, AWS access-key patterns, or bearer-token patterns. This is a pattern check, not a general secret scanner, privacy certification, or assistive-technology review.

A current renderer-generated scale fixture with 115 inventory rows and 500 synthetic finding details was reviewed in Chromium at 390 × 844 and 1365 × 900 CSS pixels. After the table keyboard-access fix, its HTML was 425,437 bytes. Neither viewport had horizontal overflow, all 500 finding disclosures began closed, all 1,046 internal links resolved, and the browser console was clear. Axe-core reported zero violations and zero incomplete checks at both viewports. The fixture's findings and inventory are synthetic and its size/behavior do not establish performance on a representative target repository. A real large-target review and manual screen-reader testing remain open.

On 2026-11-19, axe-core 4.14.1 was injected locally for an automated WCAG 2.0/2.1/2.2 A/AA and best-practice scan of the current self-scan report at 390 × 844 and 1365 × 900 CSS pixels. The current HTML is 88,317 bytes and contains 12 finding disclosures. The initial mobile pass identified three horizontally scrollable table wrappers that were not keyboard focusable. Those wrappers now have descriptive group names, `tabindex="0"`, and a visible focus outline. After the change, axe reported zero violations and zero incomplete checks at both viewports (45 and 44 passing rules respectively). The headline vulnerability KPI shows `—` when its lookup was skipped. The synthetic scale report also had zero violations and zero incomplete checks at both viewports. The report itself remains self-contained and does not load axe or any remote assets. This automated check does not prove WCAG conformance; manual screen-reader and representative target reviews remain open.

The local Umbraco CMS checkout was scanned as a representative large target on 2026-11-19. The normalized result contains 17,990 files, 1,309,195 nonblank physical LOC, five detected language labels, 1,618 dependency records, six declared license records, and 15 findings; its standalone HTML is 166,418 bytes. Online vulnerability and license lookups and developer identity tracking were not enabled, so the report shows these areas as unassessed/skipped. Git history hit its configured commit limit, and the frontend analyzer inspected 1,000 of 2,732 candidate test files, so both are partial. Python-only complexity and source-security rules were skipped because this target contains no Python source files.

The first rendering exposed a misleading presentation edge case: the headline showed zero critical/high advisories even though lookup was skipped, and a filename-only possible-secrets candidate appeared in the detail list but not in the investor summary. The current renderer displays an em dash for advisory counts when lookup did not complete, states that the source-security check was skipped, and links any local-secrets filename candidate with an explicit filename-only limitation. The refreshed target report was reviewed at 390 × 844 and 1365 × 900 CSS pixels: no horizontal overflow; 15 finding details start closed; all 95 internal links resolve; axe-core reported zero violations and zero incomplete checks at both sizes; Chromium had no console messages. This validates report rendering on one large local open-source target, not its security, compliance, or production risk. The target has untracked hidden local support folders, which the default scan excludes.
