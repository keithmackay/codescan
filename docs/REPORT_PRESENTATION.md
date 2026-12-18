# CodeSpyglass report presentation

## Purpose and priority scale

CodeSpyglass's primary reader artifact is a self-contained offline HTML report. A reader should quickly understand the evidenced problems, what to fix first, and what improvement would look like, then open the supporting detail. It supports diligence judgment without inferring production outcomes, financial impact or a blended company/codebase score.

The user-authorized scale is **1 red Must fix; 2 orange Strongly recommend fixing; 3 yellow Fix opportunistically; 4 light green Improve for best practice; 5 dark green Best practice**. Lower numbers mean more urgent action. Each metric has its own criteria and coverage boundary in [the priority rubric](PRIORITY_RUBRIC.md); unknown, context-only and not-applicable evidence remains ungraded. This replaces the earlier proposed 0–4/0–100 display and initial report-wide score-free policy. Legacy evidence assessments remain score-free under their separate v1 contract. See [scoring policy](REPORT_SCORING.md) and [the assessment contracts](METRIC_ASSESSMENT_CONTRACT.md).

## Reader flow

### 1. Composition

Start with all-file size and classified source-code LOC, then mutually exclusive
file purposes/origins and recognized languages/file formats. Categories separate
source, configuration/data, dependency metadata, documentation, generated/build
output, third-party files, assets/binary and genuine unknowns; show present
categories at both system and project scope. Each category opens its complete
inventory, largest files first. Keep classification provenance and parser coverage
distinct, and label missing classification explicitly for older imported results.

Language/file-format tables show each format with CodeSpyglass rules or at least
1% of whole-system all-file nonblank LOC. Use exact LOC totals for the inclusive
threshold, before rounding percentages, and reuse the same eligible format set
in every project. Combine remaining formats into an Other row with reconciled
file/LOC totals and percentages; a native disclosure, closed initially, exposes
the complete breakdown. Other describes a display group, independent of file
purpose or unknown classification. Rule availability does not mean every file
was analyzed successfully. Zero-LOC formats with rules remain visible, and an
Other row with files remains present even when it has zero LOC. Preserve complete
format rows in JSON and the evidence browser; Markdown uses the same grouping.

The top format KPI states the primary and other format counts separately (for
example, “11 primary languages / file formats, 22 other”). Composition purpose,
project and format tables, including expanded project/Other tables, start in LOC
descending order. Every column has a native sort button toggling ascending and
descending, visible indicators and an active aria-sort state. Sort raw numeric
values rather than formatted text; missing values stay last and equal values
retain stable row order. Moving rows preserves all evidence links and disclosures.
Without JavaScript the static LOC order remains readable.

Include the [offline D3 code map](COMPOSITION_GRAPH.md): file/module diameters
follow LOC continuously above a 32 CSS-pixel base minimum, and darker link thickness
shows resolved static call sites. The deterministic force-directed overview groups
modules by application, fits the full viewing window and allows zooming in/out;
its color key appears directly under the section heading. A Show Mekko / Show node
graph action button sits left of Zoom in, retains shared filters/colors/details
and hides graph-only zoom controls in Mekko mode. Project selection and returning
to the node graph reset tree expansion to the selected project. Mekko application
widths show mapped LOC share and stacked file areas show their share of mapped LOC.
Overview nodes may be
smaller than the base minimum after fitting. The graph has no visible node labels;
selection shows inferred role, LOC, recognized callable count and directional
module-call lists. An adjacent collapsible project tree retains the full file
inventory and shares graph colors; selecting a mapped tree file centers its node
and opens the same details. Application filters, search, keyboard navigation and a
complete paginated file table support drilldown. Unresolved calls and collection/display
caps remain visible; the map is descriptive rather than a risk rating or runtime diagram.

Lead with system size and composition: files, nonblank physical LOC, languages and their shares of system LOC. Show the same facts for each detected application/project, with a compact summary followed by details for its language mix. Keep shared/root files separate and assign every file to its deepest scope exactly once. Language percentages within a project and contributions to total system LOC use explicit denominators; independent rounding can make displayed percentages differ slightly from 100%.

Detected Git and package-manifest boundaries describe repository/package scopes, not verified deployed services. Show the detection basis and partial-discovery limits. Offer links to child reports when the selected layout produces them. Repository activity is descriptive context: follow the selected separate or aggregate presentation, and keep each repository's coverage and selected UTC window available. An aggregate is a count of repository-commit records, not globally unique commits or a combined team-size metric.

For nested inputs, the CLI asks for overall, separate subproject or both reports before an interactive scan and retains preferences outside the target. Unattended scans use explicit or saved choices. [Nested-project reporting](NESTED_PROJECTS.md) defines detection, outputs, local preferences and activity limits.

### 2. Analysis

After composition, show independent grade counts and plain-language priority 1–3 metric rows. Each row answers what is wrong, what the scan observed, the next useful action and where to inspect complete evidence. Sort actionable metrics by priority; use each exact number/label with color. External advisories are matches, and static source patterns are review candidates; neither establishes runtime exploitability.

Show source metrics by language and within each project rather than copying the system's worst result to every scope. Imperative profiles can grade branching, function length, nesting, selected source patterns and analysis completeness. SQL and infrastructure preserve their own measurement profiles and callable N/A states. Raw measurements retain generated/vendor evidence; project-code priorities use explicit project-origin source only. Dependencies, licenses, tests, documentation and repository evidence stay at their supported scopes rather than being allocated by a language or ecosystem guess. There is no combined language, project or system quality score.

Grades 4–5 and supporting technical records can start collapsed. Optional details should not crowd out composition or the priority overview. Do not fill primary rows with repeated “Not assessed” or “Evidence available, Not scored” labels.

#### Metric drilldown

Every assessed metric links to an addressable explanation containing its observed condition, grade or evidence gap, concrete action, conditional improvement target, up to ten relative paths/measurements/package examples, five metric criteria and supporting coverage/confidence/method limits. A bounded list links directly to all matching records in the evidence browser, filtered to the same project, language and metric where applicable.

A better target is conditional on the work, a rerun and adequate scope coverage; it does not promise improvement in advance. “Best practice” applies only to the named check. LOC/query/resource counts can remain descriptive without an inherent better/worse grade. Do not infer remediation costs, timelines, loss exposure, delivery performance or deal-price effects.

Examples contain paths, line numbers, numeric values and package coordinates, never source snippets, matched commands, secret values or raw developer identities. Finding/analyzer/advisory references remain stable and have return navigation.

### 3. What is missing

Give incomplete and unassessed evidence its own section with a next step. Distinguish unavailable analyzers, parser failures, unsupported capabilities, unknown license identifiers, absent usable coverage results, unverified passing CI enforcement and repository-history gaps. Keep generated/vendor parser gaps separate from project-source incompleteness. Omitted optional identity tracking is a selected scope choice, not a failed product metric. Zero applicable files and callable N/A are not defects.

Supported checks with incomplete results keep their reasons and source paths. Missing history at a non-Git root should not conceal completed child-repository evidence. A shallow, capped, failed or unreviewed repository remains visible, including in aggregate mode. Complete the relevant evidence before interpreting an empty result as a clean area.

Keep the full technical taxonomy, descriptive dependency/test/documentation/application-layer context, analyzer outcomes, scope and normalized evidence below the three-part reader flow. Per-artifact coverage is not whole-project test coverage without a matching population. Readers should reach complete records from the report without searching or parsing JSON manually.

## Developer contribution dashboard

The optional contributor section supplies a generic author roster, product and
multi-contributor filters, aggregate/by-contributor monthly and repository charts,
and top changed directory areas. Labels/colors remain fixed while filtering.
Full roster, monthly, repository, area and coverage records remain in native
readable evidence and normalized JSON; large tables use explicit bounded previews
plus complete compact text tables. Chart aggregation must preserve every count.
Unknown history stays unmeasured, including when selecting an unavailable product.

State author attribution, UTC committer dates, report-local labels and the limits
of using file touches/commits to infer familiarity. Do not label them hours,
productivity, verified expertise or ownership. Generic numbers cannot be matched
across independent overall/child reports. The identity decoder is a separately
requested private CSV; no raw identities, handles or decoder download belong in
shared HTML/JSON. See [definitions and workflow](DEVELOPER_ACTIVITY.md).

## Complete evidence without parsing JSON

The user authorized this extension on 2026-11-30. The HTML embeds the complete normalized scan result and adds a bundled JavaScript evidence browser; the existing priority overview and native details remain readable with JavaScript disabled. This supersedes the initial preference for native-only interactions where complete-data browsing needs progressive enhancement. No remote script, font, analytics or automatic advisory fetch is permitted.

Readers should be able to answer these questions from the report:

- **What matched?** Show the affected package and version, valid CVE IDs with NVD overview links, primary advisory ID and supplied description. Include critical matches first. If the source supplies no CVE, say so and offer its supported advisory page instead of inventing an ID.
- **Where is it?** Keep source manifest/file and line information beside the evidence. For callable metrics, expose function-level measurements rather than making the reader infer them from file totals.
- **What should change?** Keep the next action beside the observed condition. Preserve published fixed versions and affected ranges, distinguish them from a compatibility recommendation, and retain a clear action when no fix version is supplied.
- **What else needs review?** A bounded example list must link to all matching records inside the report. For missing licenses, start with unidentified versions; for complex functions, start with project-origin functions exceeding the relevant threshold.
- **How complete is this view?** Show matching/total counts, current filters, pagination and a clear empty state. Filters change the view, not the stored evidence. Preserve scan/analyzer status and limitations.

Friendly views cover priorities, advisories, package licenses, findings, source files, function measurements, source security signals, inventory, dependencies and analyzer statuses. Search applies to record fields; project and language filters preserve the chosen scope. Other relevant filters include advisory/finding severity, result status, language, source origin, source-check family, function review threshold, license identification and metric priority. Readers can choose 25, 50 or 100 rows per page. Record details and lazily expanded nested structures must expose complete values and collections, with raw JSON secondary.

The collapsed “Load a different saved scan” disclosure keeps optional import controls out of the primary record-browsing flow. Its “Load a saved CodeSpyglass results.json” picker reads a local CodeSpyglass result into the evidence browser without upload or new analysis. Reject files above 100 MiB or with an invalid/unsupported result shape without replacing the current data. Identify an imported project's label/scan prominently and explain that the static overview still belongs to the original embedded report. “Restore this report’s evidence” restores the embedded dataset. Following an evidence link from the static overview also restores its original report data before applying filters, so imported records cannot be mistaken for that metric’s evidence. File import does not silently regrade the report or mix separate scans.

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

## Nested-project revision verification — 2026-11-30

P8–P10 are delivered. The final Ainstein artifact is `../codespyglass-output/ainstein-2026-11-30-nested/report.html`, reopened at `http://127.0.0.1:53721/report.html` through a successful native open command; the Codex panel request is queued. The report follows “Composition → Analysis → What is missing,” with language/project composition before priorities and independent language metrics and repository drilldowns.

Its 830 files and 143,733 nonblank physical LOC reconcile across eight nonoverlapping scopes: seven child repositories plus three shared/root files totaling 8,599 LOC. Six inventory language categories and seven analyzed capability profiles have distinct purposes; raw “Other” inventory is explicitly labeled. System/project/language file and LOC sums reconcile, and the complete embedded data equals the 21,940,449-byte normalized JSON. HTML is approximately 12.1 MB. All seven child histories complete, with 1,390 observed repository-commit records and 7,859 numstat file-change entries. Aggregate author counts remain null.

The selected overall/aggregate preferences are saved outside the checkout with mode 0600. The stored JSON contains schema and enum values only, with no absolute target path or encryption seed. A final unattended CLI rerun omitting layout/activity flags reuses those saved values successfully. Real both/subproject-only fixture scans produce complete child bundles and exact nonoverlapping inventories; a regression prevents a manifest-only child scope from inheriting the parent's entire Git history.

Final full checks pass 952 tests, all 23 packs/134 conformance fixtures, Ruff lint/format for 277 files and strict mypy for 148 source files. All 42 focused checks pass after final safe child-report links and failure-display polish. Browser checks at 1365 × 900 and 390 × 844 CSS px report zero axe-core 4.14.1 WCAG A/AA/best-practice violations or incomplete checks, no body overflow, one H1/main, unique IDs and resolving internal links. Expanding all seven repository rows on mobile also passes; Space toggles the disclosure and shows a 3 px focus outline. The console is clear and the report makes no external requests beyond its local HTML load.

Independent scope-filter checks reconcile frontend TypeScript branching to 21 rows, finance/frontend/shared inventories to 200/178/3 rows, and project/language/repository views to 8/7/7 rows. Critical advisory filters return shared/root 2, SportsCube 1, ui-framework 7 and finance 0 with the expected CVE links; finance repository activity shows 118 commits. Formal manual screen-reader, direct-file/platform, release and remaining SQL procedural/HANA/Sybase acceptance stay open. Earlier artifact reviews below are historical baselines, not alternate current totals.

## Priority-report baseline verification — 2026-11-30

The P1–P4 Ainstein baseline is `../codespyglass-output/ainstein-2026-11-30-priorities-final/report.html`, reopened through the native open command and headed Chromium at `http://127.0.0.1:56499/report.html`. The scan contains 830 files, 143,733 nonblank physical LOC and 619 source-analysis records: all 588 project-origin files complete, while 31 generated records retain one oversized partial result. SQL and Dockerfile each complete 1/1. License identifiers cover 698/701 package versions, with three metadata gaps still explicit.

All sixteen priority records reconcile across HTML, Markdown and JSON: two red, one orange, five yellow, two light green, two dark green and four ungraded, including two descriptive contexts. Fourteen metric rubrics contain seventy criteria. Independent Draft 2020-12 validation passes for every record. The final automated suite passes 795 tests, Ruff lint/format for 256 files, strict mypy for 139 source files and all 23 packs/134 conformance fixtures.

Chromium review at 1365 × 900 and 390 × 844 CSS px found no horizontal overflow. On desktop, all eight problem rows end at 837.86 px. The report has one H1 and main landmark, unique IDs and resolving fragment links. Disclosures begin closed; Space toggles the focused disclosure and keyboard focus has a visible 3 px outline. The console has no errors/warnings and the report makes no external requests.

Axe-core 4.14.1, using WCAG 2.0/2.1/2.2 A/AA and best-practice tags, reports zero violations and zero incomplete checks at both sizes (36 passing rules). Expanding the first metric on mobile also yields zero issues. This is automated/browser evidence for this artifact; manual screen-reader review, broader platform/release checks and full SQL procedural/HANA/Sybase coverage remain open independently.

## Complete-evidence revision verification — 2026-11-30

P5–P7 are delivered, including the final phone-layout polish and repeated verification. JSON retains source advisory fields and adds CVE IDs/overviews/status plus a canonical advisory link; critical-first HTML/Markdown details preserve affected versions, descriptions, fixes and source manifests. The complete evidence browser has friendly tables, search/filters, pagination, full nested records, secondary raw JSON and safe local import/restore controls.

Independent runtime review reconciles 153 complicated project functions, five project source-pattern candidates, three unidentified package licenses and ten critical CVEs. Six malformed/oversized imports preserve the current view; hostile valid input remains inert text and cannot supply arbitrary clickable URLs. Fixture pagination reaches all sixty rows, nested expansion reaches all eighty evidence items, and raw JSON retains the complete imported result. Overview/generic evidence shortcuts restore the original dataset and clear the imported filename. A delayed file read cannot override an explicit restore.

The final Ainstein output is `../codespyglass-output/ainstein-2026-11-30-evidence-browser/report.html`, reopened at `http://127.0.0.1:58873/report.html` through a successful native open command; the Codex panel request is queued. The scan has 830 files/143,733 nonblank LOC and 284 advisory matches, including ten critical matches with linked CVEs in both HTML and JSON. The approximately 11.7 MB HTML embeds a complete value-equivalent representation of the 21,441,426-byte normalized JSON. Summary limits and pagination remove no evidence. Final checks pass 831 tests, Ruff lint/format (262 files), strict mypy (142 source files), all 23 packs/134 fixtures and full JSON/CVE reconciliation.

The final controller is reviewed at 1365 × 900 and 390 × 844 CSS px. Its critical filter shows ten of 284 advisory matches with ten NVD overview links; axe-core 4.14.1 reports zero violations and zero incomplete checks under WCAG 2.0/2.1/2.2 A/AA and best-practice tags. Neither viewport has document overflow or console errors/warnings. Earlier expanded-record mobile checks also pass with working keyboard focus. All eight top rows end at 837.86 px on desktop. Critical filtering and generic evidence navigation still work when browser networking is disabled; the report makes no automatic external requests. External CVE/advisory pages require deliberate navigation and network access.

The final phone-layout revision puts optional file loading and restore controls under “Load a different saved scan”, leaving record search/filters prominent. The disclosure starts closed. Repeated axe checks at 1365 × 900 and 390 × 844 report zero violations/incomplete checks and no overflow. Opening the disclosure and loading a valid local fixture succeeds, leaves the original overview ratings unchanged and shows the imported-scan banner. Generic evidence navigation restores all 284 original advisories and clears the filename. All 54 focused report/CVE tests, Ruff (262 files) and mypy (142 source files) pass after this last markup change. The report is reopened again with a successful native open command and a queued Codex panel request.

The test environment blocks the `file://` protocol: self-contained data and offline-network behavior are verified, while direct-file transport/browser certification is not claimed. Manual screen-reader, direct-file/platform and broader release gates remain open. The eight proposals in [the usability backlog](REPORT_USABILITY_BACKLOG.md) remain for discussion, not delivered features.

## Historical browser reviews

### Initial manual browser review

On 2026-11-17, the generated CodeSpyglass self-scan report was inspected in Chromium at a 390 CSS-pixel viewport. The document width remained 390 pixels (no horizontal overflow), the report navigation wrapped into readable rows, and the metric detail sections remained readable. The report had 60 native disclosures, all closed on initial load, and 11 finding cards. Internal fragment links resolved to existing elements. Keyboard focus reached the skip link and then the Summary navigation link; a native `<details>` summary showed a visible focus outline and toggled with Space in the initial review. The browser console was clear after adding an inline empty favicon to prevent a missing-icon request.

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
