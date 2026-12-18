# Composition classification review — 2026-11-30

## Historical diagnosis before implementation

The saved Ainstein report at
`../codespyglass-output/ainstein-2026-11-30-code-map-tree/results.json`
contains 962 inventoried files and 151,043 nonblank physical lines. Its inventory
language label `unknown` includes 343 files / 51,342 lines (34.0%). Binary files
contribute zero lines. These counts describe the saved scan, not a later checkout.

### What those lines represented

These categories are mutually exclusive: lockfiles first, then .NET `bin`/`obj`
artifacts, documentation, HTML/CSS, configuration/data, and remaining formats.

| Category | Files | Nonblank lines | Share of Other |
|---|---:|---:|---:|
| Dependency lockfiles | 4 | 28,929 | 56.35% |
| .NET `bin`/`obj` build artifacts | 173 | 8,384 | 16.33% |
| Markdown / RTF documentation | 32 | 7,018 | 13.67% |
| HTML / CSS frontend files | 34 | 3,349 | 6.52% |
| Other configuration / manifests / data | 67 | 3,638 | 7.09% |
| Other formats / assets | 33 | 24 | 0.05% |
| Total | 343 | 51,342 | 100% |

Largest examples:

| Relative path | Lines | Interpretation |
|---|---:|---|
| `SportsCube/Frontend-React/package-lock.json` | 10,226 | Dependency lockfile |
| `pnpm-lock.yaml` | 8,279 | Dependency lockfile |
| `ui-framework/pnpm-lock.yaml` | 6,012 | Dependency lockfile |
| `finance/pnpm-lock.yaml` | 4,412 | Dependency lockfile |
| `AinsteinAIWebAPIs/AinsteinAI.WebAPI/obj/project.assets.json` | 2,934 | Generated .NET dependency/build metadata |
| `AinsteinAIWebAPIs/AinsteinAI.WebAPI/bin/Debug/net8.0/AinsteinAI.WebAPI.xml` | 870 | Generated API documentation; other build copies also occur |
| `finance/docs/superpowers/plans/2026-06-16-sp-migration-and-performance.md` | 687 | Documentation |
| `Cube/static/cube.html` | 323 | Frontend markup |

### Classification and coverage were separate

`discovery.detect_language` currently labels registered programming-language
extensions. Familiar formats such as JSON, YAML, Markdown, HTML, CSS and XML fall
into `unknown` when no programming-language extension rule supplies a label.
The label does not mean every analyzer ignored the file.

The saved scan reports all 14 HTML files inspected for static accessibility
clues. Two CI files (325 lines) and one Dockerfile (18 lines) have completed
source-analysis records despite their inventory category. OSV returned advisory
matches sourced from `ui-framework/pnpm-lock.yaml` (167 matches), root
`pnpm-lock.yaml` (12) and the SportsCube npm lockfile (105). Match counts are not
coverage denominators; absence of a result for finance's lockfile does not prove
that it was or was not scanned.

A separate confirmed gap exists in CodeSpyglass's own dependency inventory:
`dependencies.py` has no pnpm lockfile reader. Its 701 saved dependency records
come only from the SportsCube npm lockfile (687) and the API `.csproj` (14).
The deps.dev license lookup consequently covers that narrower 701-record scope,
not the pnpm package population. Vulnerability and license coverage must not be
presented as interchangeable.

### Follow-up proposed by the original review

- Split composition into application source, configuration/data, dependency
  metadata, documentation, generated/build output, assets and genuinely unknown
  formats. Preserve reconciled inventory totals alongside source-only totals.
- Recognize known file formats independently of parser support and analyzer
  coverage. Make every residual category browsable by extension and file size.
- Classify .NET `bin`/`obj` and other generated artifacts consistently. Keep
  exclusions explicit rather than silently changing scan denominators.
- Add bounded pnpm dependency inventory parsing and dependency/license coverage
  denominators by manifest, with contributor fixtures and reconciliation checks.
- Keep HTML/CSS coverage limits visible: static accessibility clues do not
  establish rendered usability, styling quality or full security coverage.

The preceding diagnosis records the original scan and proposal. The authorized
implementation and new scan below supersede its implementation-status statements.


## Delivered classification and pnpm inventory

The new scan is saved at
`../codespyglass-output/ainstein-2026-11-30-categories-pnpm/` with HTML, Markdown,
JSON and CSV. It retains all 962 files and 151,043 nonblank physical lines.
Classifier `codespyglass.file-classification` 1.0 adds known formats and exclusive
purpose/origin categories without changing raw inventory language labels or
claiming broader parser coverage.

| Purpose / origin | Files | Nonblank lines | Share of all lines |
|---|---:|---:|---:|
| Source code | 616 | 88,172 | 58.38% |
| Configuration / data | 53 | 2,897 | 1.92% |
| Dependency / project metadata | 19 | 29,688 | 19.66% |
| Documentation | 32 | 7,018 | 4.65% |
| Generated / build output | 210 | 23,262 | 15.40% |
| Assets / binary | 32 | 6 | <0.01% |
| Third-party | 0 | 0 | 0% |
| Genuinely unrecognized | 0 | 0 | 0% |
| Total | 962 | 151,043 | 100% |

These are new full-inventory categories, not a reallocation of only the old
unknown-language subset. Source-code LOC excludes generated output, dependencies,
docs and other categories. Filename/path classification remains heuristic;
recognizing a format or source purpose does not establish successful parsing.
Composition and each project show category totals and links into the full file
inventory, largest first. JSON, CSV and unmapped tree details retain the format,
category and rule basis. Older imported results explicitly show missing
classification. Conservative .NET output rules keep genuine source in generic
`bin` or `obj` folders eligible while separating recognized build artifacts.

The pnpm reader supports reviewed v5.0–5.4, v6.0 and v9.0 standard
`pnpm-lock.yaml` files, including scoped packages, peers, snapshots and merged
manifest provenance. It reads bounded inert YAML and rejects unsafe/malformed
schemas. Non-registry coordinates use redacted typed selectors and are not sent
to public registry license lookup.

The new inventory contains **1,594 dependency records**: 1,578 resolved npm,
14 NuGet declarations and two non-registry references. Of the merged records,
1,201 retain a pnpm source. Root pnpm contributes 1,014 records (1,012 registry
and two non-registry), finance 590 and ui-framework 831; these overlap and must
not be summed as unique packages. There are no dependency parse errors.

License lookup returned records for 1,591 of 1,592 exact eligible registry
versions, with usable identifiers for **1,588**. Three returned no identifier
(`claygl@1.3.0`, `echarts-gl@2.0.9`, `exit@0.1.2`), and
`@ainsteinai/ui-framework@1.0.2` returned no metadata. Its publication/access
status is not inferred. The two non-registry references remain explicitly
unqueried. The license result correctly stays partial, and the evidence browser
shows all six visibility gaps. The online rerun reports 285 advisory matches; the earlier saved scan had 284.
Online advisory evidence can change independently of local dependency inventory.

## Remaining discussion items

- Future pnpm formats and branch-specific lockfile filenames need separately
  reviewed parser fixtures. A recognized dependency-metadata category does not
  mean that a parser supports that filename.
- Confirm the four registry metadata gaps and the two local/non-registry package
  licenses from authoritative project evidence. Missing metadata does not itself
  establish a license violation.
- Path rules do not prove authorship, runtime use or generated provenance. New
  repositories may retain genuinely unknown formats; keep those visible rather
  than guessing to improve the displayed coverage.
- HTML/CSS format recognition does not establish rendered accessibility,
  usability, styling quality or complete security analysis.


## Verification and delivery

The complete suite passes 1,193 tests, all 23 language-pack conformance gates,
Ruff/format and strict mypy. Independent audit reconciles every file, byte, LOC,
category, format, project, CSV record and tree entry. Embedded evidence and graph
are structurally identical to saved JSON. Ainstein desktop (1365×900) and mobile
(390×844) browser checks confirm category shortcuts and LOC ordering, all six
license visibility gaps, project tree synchronization and graph/Mekko controls;
axe reports no violations and the page has no horizontal overflow. The report
was reopened in the browser. Manual screen-reader and broader release acceptance
remain separate open tasks.


## Compact format presentation

The subsequent user-authorized revision keeps rule-backed languages and formats
representing at least 1% of whole-system all-file LOC visible, with one global
selection reused across projects. Smaller formats without rules go into an
initially collapsed Other breakdown. The exact integer threshold precedes display
rounding; generic YAML/JSON format recognition does not imply schema-rule coverage.
Dedicated static HTML rules also qualify HTML for visibility.

Ainstein now shows 11 formats plus Other. Other contains 22 formats, 218 files
and 1,756 nonblank lines (1.16%). Its detail includes CSS, RTF, plain text, project
metadata and binary formats. It is a display group, not a return to unknown
classification. All 33 normalized format rows and the complete file inventory
remain unchanged; saved JSON/CSV hashes are identical before and after refresh.
All eight project aggregates reconcile. The refreshed report was reopened.

Validation passes 1,241 tests, Ruff/format and strict mypy. Desktop/mobile browser
review verifies closed initial state, complete expansion, pointer/Space toggling,
no page overflow and zero axe violations. Independent review found no actionable
issues in threshold semantics, project consistency or total reconciliation.
