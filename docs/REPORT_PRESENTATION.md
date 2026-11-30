# CodeScan report presentation

## Purpose and priority scale

CodeScan's primary reader artifact is a self-contained offline HTML report. A reader should quickly understand the evidenced problems, what to fix first, and what improvement would look like, then open the supporting detail. It supports diligence judgment without inferring production outcomes, financial impact or a blended company/codebase score.

The user-authorized scale is **1 red Must fix; 2 orange Strongly recommend fixing; 3 yellow Fix opportunistically; 4 light green Improve for best practice; 5 dark green Best practice**. Lower numbers mean more urgent action. Each metric has its own criteria and coverage boundary in [the priority rubric](PRIORITY_RUBRIC.md); unknown, context-only and not-applicable evidence remains ungraded. This replaces the earlier proposed 0–4/0–100 display and initial report-wide score-free policy. Legacy evidence assessments remain score-free under their separate v1 contract. See [scoring policy](REPORT_SCORING.md) and [the assessment contracts](METRIC_ASSESSMENT_CONTRACT.md).

## Reader flow

### 1. What needs attention

The opening should fit a compact overview on a desktop screen and reflow into readable mobile rows. Give the project footprint and scan scope briefly, followed by grade counts and a plain-language table of priority 1–3 metrics. Each row answers:

- What is the problem, and how urgent is it?
- What did CodeScan observe within the assessed scope?
- What should the team do next?
- Where can the reader see examples and the improvement target?

Sort actionable metrics by priority. Use the exact grade number and label alongside color. Explain selected source patterns as review candidates and external advisories as advisory matches; neither establishes exploitability. Keep information gaps visibly separate from observed problems. If a lookup was skipped or unavailable, show that state rather than zero. Partial results retain an incomplete-coverage explanation.

Grades 4–5, missing evidence/context and the full technical taxonomy start collapsed. Raw findings, analyzer status and method tables also start collapsed so they do not displace the action overview. Do not fill the opening with repeated “Not assessed” or “Evidence available, Not scored” rows.

### 2. Metric drilldown

Every assessed metric links to an addressable detail section with:

- a plain-language explanation of the observed condition and why it matters;
- its grade, or the evidence needed to assess it;
- a concrete next action and conditional improvement target;
- up to ten relative paths, numeric measurements or package examples;
- the five metric-specific grade criteria, where the metric supports grading; and
- evidence references, method, confidence, coverage and limitations behind optional detail.

A target states what a better measured position requires; it does not promise an improvement before the work and a rerun verify it. “Best practice” applies only to the metric's stated scope. File/LOC/query/resource counts may remain context without an inherent better/worse grade. No remediation costs, timelines, loss exposure or deal-price implications are inferred.

Modern source-quality priorities use project-origin files, with generated/vendor exclusions stated. Raw language measurements still include those files and their parser/coverage outcomes. Dependency advisory and license exposure remain in scope for third-party packages.

Examples may contain paths, line numbers, numeric measurements and package coordinates, never source snippets, matched commands, secret values or raw developer identities. Link to stable finding/analyzer/advisory evidence and include return navigation to the overview. Examples are a bounded review aid; normalized JSON retains the full existing evidence records.

### 3. Scope, context and technical evidence

Keep the descriptive project view available: languages/LOC, dependencies, test/documentation artifacts, supported coverage reports, repository structure, selected history, analyzer outcomes and application-layer clues. Separate observed facts from inferred recommendations. Per-artifact coverage is not project-wide test coverage without a matching source population.

The complete taxonomy and evidence remain available beneath the primary action flow. Preserve direct internal links to findings, metrics, analyzers and scope. A reader should reach an explanation and complete matching records without searching or parsing JSON manually. Raw JSON is an expert alternative, not the only way to finish an investigation.

## Complete evidence without parsing JSON

The user authorized this extension on 2026-11-30. The HTML embeds the complete normalized scan result and adds a bundled JavaScript evidence browser; the existing priority overview and native details remain readable with JavaScript disabled. This supersedes the initial preference for native-only interactions where complete-data browsing needs progressive enhancement. No remote script, font, analytics or automatic advisory fetch is permitted.

Readers should be able to answer these questions from the report:

- **What matched?** Show the affected package and version, valid CVE IDs with NVD overview links, primary advisory ID and supplied description. Include critical matches first. If the source supplies no CVE, say so and offer its supported advisory page instead of inventing an ID.
- **Where is it?** Keep source manifest/file and line information beside the evidence. For callable metrics, expose function-level measurements rather than making the reader infer them from file totals.
- **What should change?** Keep the next action beside the observed condition. Preserve published fixed versions and affected ranges, distinguish them from a compatibility recommendation, and retain a clear action when no fix version is supplied.
- **What else needs review?** A bounded example list must link to all matching records inside the report. For missing licenses, start with unidentified versions; for complex functions, start with project-origin functions exceeding the relevant threshold.
- **How complete is this view?** Show matching/total counts, current filters, pagination and a clear empty state. Filters change the view, not the stored evidence. Preserve scan/analyzer status and limitations.

Friendly views cover priorities, advisories, package licenses, findings, source files, function measurements, source security signals, inventory, dependencies and analyzer statuses. Search applies to record fields; relevant filters include advisory/finding severity, result status, language, source origin, source-check family, function review threshold, license identification and metric priority. Readers can choose 25, 50 or 100 rows per page. Record details and lazily expanded nested structures must expose complete values and collections, with raw JSON secondary.

The collapsed “Load a different saved scan” disclosure keeps optional import controls out of the primary record-browsing flow. Its “Load a saved CodeScan results.json” picker reads a local CodeScan result into the evidence browser without upload or new analysis. Reject files above 100 MiB or with an invalid/unsupported result shape without replacing the current data. Identify an imported project's label/scan prominently and explain that the static overview still belongs to the original embedded report. “Restore this report’s evidence” restores the embedded dataset. Following an evidence link from the static overview also restores its original report data before applying filters, so imported records cannot be mistaken for that metric’s evidence. File import does not silently regrade the report or mix separate scans.

Use text rendering for data, safely escaped inert JSON for the embedded payload and canonical validated links for CVE/advisory navigation. A malicious value such as `</script>` must remain data. External overview links contact their destination only when opened. Because the HTML contains full normalized evidence, collapsed views are not redaction; see [privacy and sharing](PRIVACY.md).

Additional proposals remain for discussion in [the usability backlog](REPORT_USABILITY_BACKLOG.md); they are not implied delivered by this revision.

## Status and coverage vocabulary

Priority is separate from analyzer execution (`completed`, `partial`, `skipped`, `failed`) and from the legacy six evidence states (`positive_evidence`, `mixed_evidence`, `attention_candidate`, `insufficient_evidence`, `not_assessed`, `not_applicable`). Legacy statuses are not mapped mechanically to grade numbers.

An ungraded product/analysis metric uses a neutral “Needs evidence” state and explains the gap. Context records describe their values without a quality grade. Missing support, parse failures, unavailable inputs and N/A remain distinguishable; they are not red failures or favorable zeros. A completed narrow check with no matching records is a scoped result, not evidence that the entire system is safe.

A completed discovery or registry lookup may establish a visibility gap that its named rubric can prioritize, such as no conventional CI/docs or missing license identifiers. Explain that the next step is to confirm or publish evidence. This does not assert that a runtime capability is absent, that a license is unlawful or that a product defect is confirmed. An unavailable or unrun analyzer remains ungraded.

## Interaction, accessibility and safety

- Use semantic headings, landmarks, headed tables, visible keyboard focus and responsive layouts. Pair color with the exact priority number and reader label; preserve readable contrast. Grade 2 uses bright orange `#fb923c` with dark `#431407` text, following the user's request to distinguish it clearly from red.
- Keep grade 1–3 actions visible and use native `<details>`/`<summary>` for optional strengths, context, rubric and evidence. Each disclosure has a meaningful summary.
- Provide a summary link, stable metric/finding IDs and return navigation. Avoid hover-only explanations and unexplained charts.
- Render from the same scan result as Markdown/CSV/JSON without rescanning or creating a second grading interpretation in the renderer.
- Bundle CSS and evidence-browser JavaScript; retain native anchors/disclosures for the static overview. The report loads no remote scripts, fonts, analytics or other resources and works offline. Deliberately opened CVE/advisory links are external navigation, separate from loading the report.
- Escape repository-controlled text and attributes, normalize unsafe display characters and cap static summary text/lists with direct navigation to complete matching records. Existing static limits are 2,000 characters per dynamic text value and 100 rows per evidence table; priority examples are bounded separately at ten. The full evidence browser uses pagination and lazy nested-detail expansion to retain access to complete values safely.
- Keep the standalone public-URL assessment's output/schema separate. Its future runtime measurements do not silently broaden local repository claims.

## Validation and remaining acceptance

Summary grades, values and evidence must reconcile with normalized JSON; file/LOC context must reconcile with CSV. Regression coverage includes five-grade boundaries, missing/partial/N/A/context states, malformed files, project/generated/vendor origins, hostile text, bounded examples, direct navigation and independent contract compatibility.

Current-artifact browser review must confirm readable density, responsive layout, keyboard use, valid internal links, no external resource dependencies and safe escaped output. Complete-evidence checks must exercise search/filter counts, every page of a collection, full nested values, local-file loading, rejected imports, return to embedded data, malformed/hostile input and valid CVE/advisory links. Verify that loading the report and using the browser cause no background network requests. Automated accessibility checks support review; manual screen-reader validation remains a separate open acceptance gate. Historical checks below do not imply that a changed report has passed current review.

## Priority-report baseline verification — 2026-11-30

The P1–P4 Ainstein baseline is `../codescan-output/ainstein-2026-11-30-priorities-final/report.html`, reopened through the native open command and headed Chromium at `http://127.0.0.1:56499/report.html`. The scan contains 830 files, 143,733 nonblank physical LOC and 619 source-analysis records: all 588 project-origin files complete, while 31 generated records retain one oversized partial result. SQL and Dockerfile each complete 1/1. License identifiers cover 698/701 package versions, with three metadata gaps still explicit.

All sixteen priority records reconcile across HTML, Markdown and JSON: two red, one orange, five yellow, two light green, two dark green and four ungraded, including two descriptive contexts. Fourteen metric rubrics contain seventy criteria. Independent Draft 2020-12 validation passes for every record. The final automated suite passes 795 tests, Ruff lint/format for 256 files, strict mypy for 139 source files and all 23 packs/134 conformance fixtures.

Chromium review at 1365 × 900 and 390 × 844 CSS px found no horizontal overflow. On desktop, all eight problem rows end at 837.86 px. The report has one H1 and main landmark, unique IDs and resolving fragment links. Disclosures begin closed; Space toggles the focused disclosure and keyboard focus has a visible 3 px outline. The console has no errors/warnings and the report makes no external requests.

Axe-core 4.14.1, using WCAG 2.0/2.1/2.2 A/AA and best-practice tags, reports zero violations and zero incomplete checks at both sizes (36 passing rules). Expanding the first metric on mobile also yields zero issues. This is automated/browser evidence for this artifact; manual screen-reader review, broader platform/release checks and full SQL procedural/HANA/Sybase coverage remain open independently.

## Complete-evidence revision verification — 2026-11-30

P5–P7 are delivered, including the final phone-layout polish and repeated verification. JSON retains source advisory fields and adds CVE IDs/overviews/status plus a canonical advisory link; critical-first HTML/Markdown details preserve affected versions, descriptions, fixes and source manifests. The complete evidence browser has friendly tables, search/filters, pagination, full nested records, secondary raw JSON and safe local import/restore controls.

Independent runtime review reconciles 153 complicated project functions, five project source-pattern candidates, three unidentified package licenses and ten critical CVEs. Six malformed/oversized imports preserve the current view; hostile valid input remains inert text and cannot supply arbitrary clickable URLs. Fixture pagination reaches all sixty rows, nested expansion reaches all eighty evidence items, and raw JSON retains the complete imported result. Overview/generic evidence shortcuts restore the original dataset and clear the imported filename. A delayed file read cannot override an explicit restore.

The final Ainstein output is `../codescan-output/ainstein-2026-11-30-evidence-browser/report.html`, reopened at `http://127.0.0.1:58873/report.html` through a successful native open command; the Codex panel request is queued. The scan has 830 files/143,733 nonblank LOC and 284 advisory matches, including ten critical matches with linked CVEs in both HTML and JSON. The approximately 11.7 MB HTML embeds a complete value-equivalent representation of the 21,441,426-byte normalized JSON. Summary limits and pagination remove no evidence. Final checks pass 831 tests, Ruff lint/format (262 files), strict mypy (142 source files), all 23 packs/134 fixtures and full JSON/CVE reconciliation.

The final controller is reviewed at 1365 × 900 and 390 × 844 CSS px. Its critical filter shows ten of 284 advisory matches with ten NVD overview links; axe-core 4.14.1 reports zero violations and zero incomplete checks under WCAG 2.0/2.1/2.2 A/AA and best-practice tags. Neither viewport has document overflow or console errors/warnings. Earlier expanded-record mobile checks also pass with working keyboard focus. All eight top rows end at 837.86 px on desktop. Critical filtering and generic evidence navigation still work when browser networking is disabled; the report makes no automatic external requests. External CVE/advisory pages require deliberate navigation and network access.

The final phone-layout revision puts optional file loading and restore controls under “Load a different saved scan”, leaving record search/filters prominent. The disclosure starts closed. Repeated axe checks at 1365 × 900 and 390 × 844 report zero violations/incomplete checks and no overflow. Opening the disclosure and loading a valid local fixture succeeds, leaves the original overview ratings unchanged and shows the imported-scan banner. Generic evidence navigation restores all 284 original advisories and clears the filename. All 54 focused report/CVE tests, Ruff (262 files) and mypy (142 source files) pass after this last markup change. The report is reopened again with a successful native open command and a queued Codex panel request.

The test environment blocks the `file://` protocol: self-contained data and offline-network behavior are verified, while direct-file transport/browser certification is not claimed. Manual screen-reader, direct-file/platform and broader release gates remain open. The eight proposals in [the usability backlog](REPORT_USABILITY_BACKLOG.md) remain for discussion, not delivered features.

## Historical browser reviews

### Initial manual browser review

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
