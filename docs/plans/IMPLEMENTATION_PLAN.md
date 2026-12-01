# CodeScan Implementation Plan

## 1. Mission and delivery sequence

Build CodeScan as a portable, script-first command-line tool that scans a local software project and produces a Markdown assessment, a CSV file inventory, and normalized JSON data. Deliver a useful local-only MVP before adding hosted-service integrations or AI interpretation. Every conclusion must point to evidence and state its scope and limits. A missing artifact, unavailable API, unsupported language, or incomplete history is reported as unknown or unavailable, never as proof of poor practice.

The plan assumes an engineer has no prior knowledge of CodeScan, the business context, or the sibling projects. Each phase ends in an independently reviewable deliverable. Keep commits small and coherent, ideally one commit for each numbered task or closely related pair.

## 2. Product decisions for the initial release

- **Runtime and packaging:** Python 3.11+, packaged with `pyproject.toml`, runnable on supported Linux and Windows versions. Keep the required runtime dependency set small; every new dependency needs a reason and license review.
- **Primary command:** `codescan scan PATH --output DIR`. It runs locally without credentials and does not execute scanned-project code.
- **Output bundle:** `report.html`, `report.md`, `files.csv`, and `results.json`, written to a new or explicitly selected output directory. JSON is the normalized evidence contract; human-readable outputs are renderings of the same scan inputs.
- **Initial language coverage:** C#, Java, JavaScript, TypeScript, C/C++, Go, Python, PHP, Ruby, and SQL. State that these are a practical starting set, not a ranking claim. Extension mapping is deterministic; unknown extensions remain unknown.
- **Initial repository-management targets:** GitHub, GitLab, Azure DevOps, Bitbucket, and TFVC/TFS. **Issue-tracker targets:** Jira, Azure Boards, GitHub Issues, GitLab Issues, and YouTrack. TFVC/TFS and Azure DevOps overlap in product history; keep product and protocol terminology explicit in docs.
- **MVP analysis:** file inventory/LOC/language, repository structure and hygiene, discoverable test and documentation signals, basic Git-history concentration when history exists, CI/CD configuration evidence, OSV advisory/license lookups, and seed-protected developer activity in the standard profile.
- **No single quality score in MVP.** Report indicators independently with evidence, measurement method, severity where meaningful, confidence/limitations, and analyst follow-up questions.
- **Privacy:** do not copy source contents into output; do not follow symlinks outside the scan root; do not upload scan results. Standard local scans query OSV.dev/deps.dev with dependency metadata; `--minimal` disables these and developer tracking. Hosted adapters remain explicit opt-in.

## 3. Existing repository and reuse inventory

The initial scaffold and sibling-project reuse review is recorded in `docs/reuse/REUSE.md`. Revisit that record when adopting additional code or dependencies. Do not copy datasets, credentials, customer names, or sensitive outputs. Current reuse decisions favor small, locally understood implementations where candidate scripts have uncertain licensing or project-specific coupling.

Candidate sources to inspect:

- `../ssg-project-compass`: sanitized repository hygiene, CI/CD, E2E coverage, developer ownership, SQL migration, and extraction-candidate analyses. Use these as examples of report questions and evidence presentation; verify that the exact scripts are available before selecting code.
- `../EY_WorkingSpace/scripts/107-scan_dependencies.py`: dependency-discovery candidate; `analyze_co2_test_coverage.py`, `040-analyze_co3_e2e_tests.py`, `051-analyze_co3_developer_profiles.py`, `analyze_co2_git_commits.py`, `176-extract_git_history.py`, and `code_symbols_common.py`: candidates for test, ownership, history, and symbol logic. Review imports and portability; the surrounding repository may contain private/project-specific assumptions.
- `../Varsity/scripts/analyze_functions.py`, `generate_tal_code_coverage_report.py`, `developer_profile_analysis.py`, `analyze_git_commits_module_level.py`, `jira_client.py`, and `generate_composite_reports.py`: candidate complexity, coverage, contributor, Jira, and report patterns. Do not import them directly until isolated from Varsity-specific configuration and data.

Task gate: inspect candidates with `rg`, read relevant code and license metadata, and write a reuse matrix with columns `source`, `candidate capability`, `license`, `dependencies`, `portability`, `sensitive assumptions`, `decision`. Prefer a small rewrite of a clearly understood algorithm over pulling in a large script with hidden coupling.

## 4. Architecture and shared contracts

Use a small package with boundaries that let local analyzers, hosted adapters, and renderers evolve independently. The orchestration layer calls collectors/analyzers, gathers typed results, and passes one normalized model to all renderers. Do not let renderers rescan files or independently calculate metrics.

### Proposed source tree

```text
pyproject.toml
src/codescan/
  __init__.py
  __main__.py
  cli.py
  scan.py
  config.py
  discovery.py
  models.py
  analyzers/
    __init__.py
    inventory.py
    repository.py
    tests_docs.py
    git_history.py
    dependencies.py
  integrations/
    __init__.py
    base.py
    github.py
    gitlab.py
    azure_devops.py
    bitbucket.py
    jira.py
  renderers/
    __init__.py
    markdown.py
    csv.py
    json.py
tests/
  fixtures/
  unit/
  integration/
docs/
  CLI.md
  OUTPUT_SCHEMA.md
  ANALYZERS.md
  PRIVACY.md
  INTEGRATIONS.md
  DEVELOPMENT.md
  reuse/REUSE.md
```

Start only with modules needed for a phase. Do not create empty adapters or speculative plugin infrastructure. A future integration is introduced when its phase begins.

### Normalized result contract

Define and document a schema-versioned result containing: scan ID; CodeScan version; start/end times in UTC; root label (avoid absolute user paths in portable output); options that affect scope; discovered file counts; language totals; analyzer records with `completed`, `partial`, `skipped`, or `failed`; findings with stable IDs, category, title, severity/priority if applicable, summary, evidence references, confidence/limitations, and remediation/follow-up; and errors sanitized of secrets. Evidence identifies a relative file path and line/metric/API source without embedding source text by default. CSV columns are stable, UTF-8, sorted by normalized relative path, and include at minimum `path`, `language`, `loc`, `blank_lines`, and `bytes`.

## 5. Phase 1 — Package, developer workflow, and CLI contract

**Goal:** create an installable, cross-platform skeleton and freeze the minimum public CLI and result contracts.

### Tasks

1. **Inspect scaffold and set project conventions.** Review `AGENTS.md`, `CLAUDE.md`, `.claude/commands/`, and `docs/TESTING_GUIDELINES.md`. Decide which template files remain relevant; remove or revise only clearly unrelated guidance. Create `docs/reuse/REUSE.md` with the reuse review table. Commit: `docs: record project conventions and reuse review`.
2. **Create packaging metadata.** Add `pyproject.toml` with package name `codescan`, Python floor, build backend, console entry point, and dev extras for pytest, formatter/linter, and type checker. Keep runtime dependencies empty. Add `.python-version` only if the chosen tooling needs it. Test install into a clean virtual environment on the developer OS. Commit: `build: add Python package metadata and CLI entry point`.
3. **Create the smallest package.** Add `src/codescan/__init__.py`, `__main__.py`, `cli.py`, and `scan.py`. `codescan --version` and `codescan scan --help` must work. Use `argparse` unless a demonstrated need justifies a CLI dependency. Commit: `feat(cli): add codescan command skeleton`.
4. **Define result models and JSON serialization.** Add dataclasses or similarly simple typed structures in `models.py` for run metadata, analyzer status, evidence, findings, and scan result. Define `schema_version`; serialize predictably and reject unsupported schema versions in any future reader. Unit tests assert required fields, enum values, stable JSON types, and serialization round trip. Commit: `feat(core): define versioned scan result model`.
5. **Define exit behavior.** Invalid path/arguments use usage errors; scan-level analyzer failures should be represented in results and not hide other analyzer results; fatal output or orchestration failures return a documented nonzero code. Add CLI tests for each exit class. Commit: `test(cli): cover arguments and exit behavior`.
6. **Add CI and contributor guide.** Configure GitHub Actions for Ubuntu and Windows with minimum and latest supported Python. Install package and dev extras, run lint/format check, type check, and pytest. Add `docs/DEVELOPMENT.md` with setup, commands, style and test expectations. Commit: `ci: add Windows and Linux quality checks`.

### Phase 1 acceptance

- Fresh environment can install the project and invoke `codescan`.
- Help/version commands and model tests pass.
- CI runs on Windows and Linux; failures are actionable.
- Output schema decisions are documented before any analyzer-specific fields proliferate.

## 6. Phase 2 — Local inventory and end-to-end MVP

**Goal:** scan a local folder and emit mutually consistent CSV, JSON, and Markdown artifacts.

### Tasks

1. **Specify file discovery behavior first.** Add fixture trees for ordinary source, hidden files, ignored folders, symlinks, unreadable files, Unicode names, CRLF, empty files, and nested repositories. Document defaults and CLI overrides in `docs/CLI.md`.
2. **Implement safe discovery.** Add `discovery.py` to walk without following symlinks by default, exclude `.git` and standard build/vendor/cache folders, support repeatable `--exclude` patterns and explicit hidden-file behavior, and normalize relative paths to `/` in outputs. Apply CodeScan excludes consistently to all local file-based analyzers. Automatically exclude an in-root output directory from scan inputs and record it in scope so repeated `--force` scans do not analyze prior reports. Confirm exclusions never escape or expand beyond the requested root. Test each boundary with temporary directories. Optional OSV-Scanner has separate ignore behavior; document when CodeScan excludes are not forwarded to that external tool.
3. **Implement language mapping.** Add a centralized extension table for the ten initial languages, including ambiguous extensions and a documented precedence rule. Use `unknown` when uncertain. Add table-driven tests for each extension and unknown cases; avoid directory-name guessing.
4. **Implement inventory metrics.** Add `analyzers/inventory.py` to count physical lines, blank lines, byte size, and language. Define LOC as nonblank physical lines initially; preserve total line and blank line values separately. Do not call these comment-aware source lines. Handle UTF-8 decode errors without crashing the whole scan; record file-level unreadable/unsupported status. Tests cover empty file, final newline/no final newline, CRLF, invalid UTF-8, and binary files.
5. **Build a minimal scan orchestrator.** `scan.py` should create run metadata, invoke discovery and inventory, collect statuses, and return the model. No analyzer should write report files directly. Test with fixtures.
6. **Render CSV and JSON.** Implement `renderers/csv.py` and `renderers/json.py`. Use deterministic ordering and explicit newline handling; write UTF-8. Test headers, quoting for commas/newlines, stable ordering, schema version, and totals matching model data and Markdown output.
7. **Render Markdown report.** Implement `renderers/markdown.py` with scope, run metadata, inventory summary, language table, analyzer status, exclusions, and limitations. Avoid unsupported quality judgments at this phase. Test required sections and ensure all values come from result model.
8. **Wire output CLI.** Add `--output`, `--exclude`, and hidden-file option; create output directory safely, refuse accidental overwrite unless `--force` is supplied, and write outputs atomically where practical. Add integration tests invoking `python -m codescan` and installed console entry point.
9. **Document output and privacy.** Add `docs/OUTPUT_SCHEMA.md`, `docs/PRIVACY.md`, and `docs/CLI.md`; update README Installation/Usage with environment setup and example. Explain that source text is not emitted and all output files should be reviewed before sharing.

### Phase 2 acceptance (MVP launch gate)

- A local-only command works without API credentials or optional analyzer tools.
- A scan emits `report.html`, `report.md`, `files.csv`, and `results.json` with matching file/language/LOC totals.
- A malformed or unreadable individual file is reported and does not abort a useful scan.
- Identical inputs/options produce identical inventory ordering and metric values; volatile timestamps are isolated in metadata.
- Windows and Linux CI pass the integration suite.

## 7. Phase 3 — Repository, tests, documentation, and code signals

**Goal:** add explainable quality, safety, observability, architecture, and maturity indicators, including contextual analysis by application layer where evidence supports classification. Metrics are not presented as universal scores.

### Tasks

1. **Define metrics and evidence before rules.** Extend `docs/ANALYZERS.md` with a table: metric, definition, input, coverage, caveat, evidence format. For each metric, write positive, negative, and unknown fixture scenarios before implementation. Shared definitions live in `docs/METRIC_STANDARDS.md`.
2. **Repository structure/hygiene analyzer.** Add `analyzers/repository.py` for large files, generated/vendor hints, likely secret-file names, TODO/FIXME counts, root organization, and presence of common config files. Never read or emit secret contents; test with fake markers and false-positive cases. Findings should be descriptive, not automatic severity judgments.
3. **Test/documentation discovery.** Add `analyzers/tests_docs.py` for conventional test directories/files, test manifests, README/docs presence, coverage artifacts, and CI configs. Clearly separate “tests detected,” “coverage artifact found,” and “coverage percentage measured.” A coverage percentage is only reported when a supported coverage artifact supplies it.
4. **Optional complexity analyzer decision.** Evaluate reusable parsers and tool requirements. Implement only metrics with reliable parsing for named languages; document language coverage and parser versions. Start with one supported language and a small set of metric rules; add more only when tests establish accuracy. Do not approximate complexity with naïve keyword counts.
   **2026-11-29 authorized expansion:** prioritize Python, JavaScript, TypeScript, Java, C#, and PHP packs separated by language and metric. Add a shared syntax-decision profile, parser coverage, narrow security rules, and cross-language equivalence fixtures. Preserve existing Python-specific metrics separately. Deliver offline contributor conformance before returning to optional tool/report work; broader language/framework coverage remains open.
   **2026-11-30 authorized roadmap:** first add capability profiles with supported/unsupported/not-applicable per-metric states. Then add SQL dialect families, Go, Ruby, C++, C, Kotlin, Bash/POSIX shell, PowerShell, Rust and Scala; parallel static infrastructure packs cover Terraform/HCL, Kubernetes/Helm, Dockerfile, CloudFormation/Bicep and CI configuration. Use maintained syntax parsers, explicit SQL dialect selection and bounded offline collection; do not execute project tools, SQL, templates, builds or shells. Extend contributor validation and reports with exact per-profile fixtures, unknown handling and coverage.
5. **Analyzer registration and fault isolation.** Add a minimal internal analyzer sequence in `scan.py` (not a generic plugin API). A failed analyzer yields a failed status/error and other analyzers continue. Add tests for exceptions and partial outputs.
6. **Findings and report sections.** Add structured evidence references and render sections grouped by category. Ensure Markdown escapes project-controlled text. Verify no findings are silently dropped from JSON or report.
7. **Reuse review and adaptation.** Compare task 1 inventory results with Compass/EY/Varsity candidates; adapt only isolated, licensed, portable logic. Add provenance and tests to `docs/reuse/REUSE.md`. Avoid wholesale script copies.
8. **Test quality and docs.** Add rule-level unit tests, end-to-end fixture scans, and regression tests for false positives. Update `docs/ANALYZERS.md` for every shipped signal.
9. **Add source-code security analysis across the initial languages.** Compare maintained SAST/static-analysis options as recorded in `docs/SECURITY_ANALYSIS.md`; evaluate engine and rule licensing separately, offline/data-transfer behavior, platform/runtime requirements, and whether compiled-language setup executes project-controlled build logic. Then implement staged, opt-in or local-only rules with declared language/framework/version coverage for C#, Java, JavaScript, TypeScript, C/C++, Go, Python, PHP, Ruby, and SQL. Prioritize defensible source-level checks (such as unsafe API/config use and input-to-sink flows) over generic text matching. Keep dependency CVE/license checks in Phase 5. Never execute scanned code by default; bound parser/runtime resources; suppress matched secret values; preserve tool/rule provenance; report unsupported syntax and partial coverage. Security rules require synthetic positive, negative, and unknown fixtures and must not claim exploitability without validated flow/context evidence.
10. **Contextualize analysis by application layer.** Add evidence-based, confidence-labeled classification for frontend/UI, business/domain logic, data access, infrastructure/configuration, and unknown. Report layer-specific metrics only with classification coverage/denominator. Do not infer layer solely from a directory name when other evidence conflicts; make classification rules explicit and test ambiguous cases.
11. **Add observability and standards evidence.** Detect recognized logging, distributed tracing, audit-event, usage/telemetry tracking, and relevant standards/protocol/configuration evidence. Separate dependency/configuration presence from actual call-site instrumentation and validation results. Do not claim operational coverage, privacy compliance, or standards conformance from artifact presence.
12. **Add data-layer discovery and review signals.** Identify database engines from separate declared/configured/used evidence; detect tenancy-related schema/query/policy/test signals; flag defined data-type misuse candidates; and summarize storage shape/access-pattern evidence. Report multi-tenancy as evidence plus open questions, not a binary conclusion from naming alone. Treat “wrong database for data” as an analyst review hypothesis requiring workload requirements; do not presume JSON/flexible data is unsuitable for relational storage.
13. **Add frontend accessibility/usability evidence to repository analysis.** Detect frontend frameworks/layers, accessibility-focused lint/test tooling, and defensible source-level issues (for example missing accessible names where parser/framework support is reliable). Discover usability test scripts/evidence when present. Map relevant checks to WCAG 2.2 criteria only when a rule has an explicit mapping. State that source checks cannot assess rendered behavior or user outcomes, and automated accessibility checks do not establish WCAG conformance. Maintain positive/negative/unknown fixtures and manual-review prompts.

### Phase 3 acceptance

- Every shipped finding has a documented detection rule and evidence trail.
- Unknown/unsupported input produces a limitation or status, not a fabricated score.
- Secret scans never echo matched values.
- Tests/docs/coverage signals have distinct meanings in JSON and Markdown.
- Source-level security analysis states language/framework coverage, rule provenance, and partial/unknown limits; dependency scanning remains distinct.
- Layer-specific and data-layer conclusions cite evidence and keep inference/review questions separate from measured facts.
- Observability and standards presence is not misreported as operational effectiveness or compliance.
- Frontend source signals distinguish implementation/test evidence from actual accessibility and usability outcomes.

## 8. Phase 4 — Git history, contribution density, and process signals

**Goal:** describe contributor concentration and visible engineering practices using local Git metadata and repository artifacts.

### Tasks

1. **Define analysis window and privacy model.** Document default history window (initially all locally available history, with explicit `--since`/`--until` options), shallow-clone detection, author identity limitations, and what metadata is collected. Do not collect email addresses into report by default.
2. **Implement safe Git metadata collection.** Add `analyzers/git_history.py`. Prefer a well-maintained library only if it is portable; otherwise invoke Git read-only with argument arrays, timeouts, a 10,000-commit collection cap, and clear missing-Git status. Never fetch, checkout, or mutate the target repository. Test no Git, shallow repo, empty repo, commit cap, and command timeout.
3. **Compute contribution measures.** Calculate commits and changed-file counts by normalized author and time period. CodeScan reports anonymous UTC committer-year aggregates and seed-scoped IDs for encrypted detailed activity in the standard profile; `--minimal` or `--no-developer-tracking` omits detailed activity. Optionally compute file ownership concentration from changed lines only if the method is reliable. Label these as activity/concentration signals, not productivity, quality, or individual performance. Do not rank named developers in the report.
4. **Support explicit identity mapping.** Accept an optional user-provided mapping file path; do not auto-merge identities based on similar names. Keep raw author identifiers out of output unless explicitly configured. Test aliases and privacy defaults.
5. **Inspect process artifacts.** Detect PR/review templates, CODEOWNERS, CI workflows, branch policy docs, and common build/test pipelines. Say “configuration artifact detected,” not “process is followed.”
6. **Render history limits.** Add report sections for window, commit count, shallow/missing history, unmapped identities, and interpretation caveats. Missing API evidence is listed as unavailable.
7. **Build Git fixtures and docs.** Generate small temporary Git repositories in tests; cover time zones, date boundaries, merge commits, renames where supported, and authorship mappings. Update `docs/ANALYZERS.md` and `docs/PRIVACY.md`.

**2026-12-01 authorized extension:** P23 in phase 11 adds bounded nested developer attribution, monthly/product/area aggregates, generic-label charts and an explicit separate decoder export. Existing seeded encrypted identity support remains; scan-local pseudonyms provide a seed-free report mode. GitHub handles require verified commit associations or explicit mappings.

### Phase 4 acceptance

- History collection is read-only and bounded by timeout.
- Contributor concentration is aggregated with clear limits and no performance ranking.
- Shallow or missing history is visible and does not become a negative finding.

## 9. Phase 5 — Dependency, vulnerability, and license risk

**Goal:** discover dependencies and assess known vulnerabilities and license metadata by default, with clear provenance and an explicit minimized profile.

### Tasks

1. **Build ecosystem support matrix.** Map supported manifests and lockfiles to ecosystems and language coverage. Prioritize actual enterprise repo prevalence and reusable parsers; list unsupported formats explicitly.
2. **Implement offline dependency extraction.** Add `analyzers/dependencies.py` to parse declared constraints and resolved versions from lockfiles without executing package managers. Add fixtures for common manifests, malformed files, duplicate packages, and version ranges.
3. **Choose advisory data source.** Compare a maintained local scanner/database approach with an API. Document data licensing, freshness, identifiers, rate limits, and package metadata sent externally. The standard scan uses online OSV.dev and deps.dev lookups; offline/disabled checks are explicit overrides.
4. **Implement vulnerability adapter.** Normalize package, ecosystem, resolved version, advisory ID, source, severity as provided, affected range, fixed version, and database timestamp. Never infer a fixed version. Test using recorded advisory fixtures; ordinary tests make no network calls.
5. **Implement license evidence.** Read declared license files/metadata and package metadata when available. Report unknown/conflicting values for legal review; do not provide legal conclusions. Include source and confidence.
6. **Add cache and failure behavior.** Do not duplicate OSV-Scanner's local database cache until the scanner exposes a stable database timestamp and cache contract. Offline results whose database age is unavailable are marked partial with freshness unknown; this is the current scoped deferral. Online response caching and a CodeScan max-age policy are deferred from the initial release because a safe cache needs explicit retention, invalidation, and privacy rules. Network or database errors produce partial status with guidance, not an empty “no vulnerabilities” result.
7. **Document network/privacy behavior.** Update `docs/PRIVACY.md`, `docs/ANALYZERS.md`, and `docs/CLI.md`, including default data transfer and exact metadata transmitted.
8. **Use a diligence-first scan profile.** Enable online advisory lookup, package-license metadata, and seed-protected developer activity by default. Provide `--minimal` as the exception that disables all three and individual flags for custom profiles. Record `full`, `custom`, or `minimal` in report scope and show omitted/unavailable analyzer status distinctly from zero findings.

### Phase 5 acceptance

- [x] Offline dependency inventory works without package-manager execution.
- [~] Online advisory checks are default, attributable, and exercised without requiring ordinary live-network tests. The full Umbraco run completed advisory lookup (73 matches) and developer tracking. When OSV-Scanner's deps.dev gRPC lookup failed TLS/ALPN negotiation, the new HTTP batch fallback retrieved 1,610 exact package versions, 1,607 with license identifiers; eight non-exact declarations remain unqueried and three API responses had no identifier, so coverage is accurately marked partial. The minimized profile still needs acceptance. Offline cache age is unknown and online response caching/max-age are explicitly deferred, so reports do not claim cached freshness.
- [x] “No known findings in queried source” is distinct from “not checked.”
- [~] Latest-release comparison is explicitly deferred from this phase; dependency inventory documents that it does not query package registries or compare release versions.

Phase 5 can close for the initial release with these scoped limitations recorded. Revisit registry freshness and latest-release comparison as separately scoped capabilities before claiming them.

## 10. Phase 6 — Repository-management and issue-tracker adapters

**Goal:** add optional, read-only hosted evidence via common contracts, prioritizing one integration at a time.

### Tasks

1. **Write adapter contract and capability matrix.** Add `integrations/base.py` with explicit auth, configuration, capabilities, collection window, status, and normalized evidence. Document the ten requested products and their overlapping product boundaries in `docs/INTEGRATIONS.md`.
2. **Select first adapter using user value and testability.** Start with GitHub unless discovery establishes a stronger priority. Support explicit organization/repository, read-only scopes, pagination, rate limits, and user-selected date range. No automatic organization discovery.
3. **Add recorded API fixtures.** Redact tokens, user data, and private project details. Test pagination, permission denied, rate limited, deleted item, and partial API response. No live credentials in CI.
4. **Add PR/review/issue evidence.** Collect only defined metrics such as PR count, review events, reviewer distribution, issue status/activity, and linked CI metadata. Document sampling windows and missing permissions.
5. **Add Azure DevOps, GitLab, Bitbucket, Jira, Azure Boards, and YouTrack one adapter at a time.** Each adapter gets a capability page, minimum-scope setup, tests, and report status. Treat TFVC/TFS as its own protocol/platform case; do not claim compatibility merely because Azure DevOps is supported.
6. **Credential controls.** Read tokens from environment or supported OS credential store; never accept tokens as CLI argument, write them to reports, or log request headers. Provide redaction tests.
7. **Integration opt-in.** Add explicit flags/config selection; local-only is the default. Never upload scan outputs or source code.

### Phase 6 acceptance

- Every integration is opt-in, read-only, least-privilege, and reports its actual capability/access status.
- A failure or permission gap leaves useful local analysis intact.
- No secrets appear in logs, artifacts, fixtures, or exception output.

## 11. Phase 7 — Agent-assisted interpretation

**Goal:** let users apply different coding assistants to normalized findings without making CodeScan depend on a vendor.

### Tasks

1. Define a redacted input bundle based on `results.json`, finding IDs, and selected report sections. Exclude absolute paths and raw contributor identifiers unless explicitly enabled.
2. Create a vendor-neutral prompt/instruction contract: cite finding IDs, distinguish evidence from inference, ask questions for gaps, do not invent metrics, and label human review as required.
3. Add example integrations for Claude, Codex, Gemini, Factory Droid, Devin, and Cursor only where supported by their documented extension interfaces. Keep each integration optional and separate from core packaging.
4. Store agent-generated commentary in a separate artifact with tool/model name, prompt version, timestamp, and human-review status. Never mutate deterministic scan outputs.
5. Document data transfer, model-provider controls, safe sharing, and opt-in behavior. Add tests for redaction and finding-ID citations.

### Phase 7 acceptance

- Core scan remains fully functional without an AI tool or network access.
- Generated commentary is traceable and cannot overwrite measured findings.

## 12. Phase 8 — Release readiness and maintenance

**Goal:** ship and maintain a reliable Windows/Linux release suitable for analyst handoff.

### Tasks

1. Run a compatibility matrix for supported Windows/Linux and Python versions, Unicode paths, CRLF, permissions, large repositories, shallow clones, and offline use. Add representative synthetic fixtures, not sensitive customer repositories.
2. Review path traversal, symlink behavior, subprocess timeouts, resource bounds, error redaction, report injection/Markdown escaping, and dependency licenses. Record review outcomes.
3. Build package artifacts reproducibly; add version/changelog policy, release workflow, checksums, installation and upgrade instructions. Sign artifacts only if release infrastructure supports it reliably.
4. Publish capability matrix: language detection vs metric support; platform integrations and required scopes; online/offline behavior; schema version compatibility.
5. Perform manual report review against a synthetic example and confirm every claim maps to evidence or an explicit inference label.
6. Define maintenance: analyzer accuracy/false-positive review, advisory database update cadence, API change monitoring, supported Python/platform policy, security report channel, schema deprecation process, and release cadence.
7. Update README with actual install, usage, limitations, and output examples. Remove placeholders only when implementation supports the stated behavior.

### Phase 8 acceptance

- Release builds and installs on Windows and Linux using documented steps.
- Security/privacy review and manual evidence review are complete.
- Maintenance owners and compatibility promises are documented.

## 13. Phase 9 — Open contribution bundles and extension standards

**Goal:** let outside contributors add language support and supported integrations through small, reviewable pull requests generated with the help of coding agents.

### Tasks

1. **Publish a metric standards document.** Create `docs/METRIC_STANDARDS.md` defining the shared metric vocabulary and record format. For every metric, document its name/ID, purpose, formula or detection rule, unit, required inputs, evidence shape, applicability, unsupported/unknown behavior, caveats, and at least one concrete example. Include inventory/LOC, tests and coverage, complexity, documentation signals, contributor concentration/activity, process maturity, source-level security, observability, standards evidence, application-layer context, data-layer/database evidence, and dependency/advisory/license measures. Distinguish raw measurements from heuristics and interpretations; prohibit a cross-language comparison unless the metric is demonstrably comparable.
2. **Define a language bundle contract.** Specify a self-contained, versioned bundle manifest with language name/ID, file extensions and ambiguity rules, detection tests, metrics supported, parsers/tools and versions, licensing, resource bounds, privacy notes, fixtures, expected outputs, and integration entry points. State which files may be contributed and which core contracts must remain stable. Define validation and compatibility rules for partial metric coverage.
3. **Provide an agent instruction template for language contributions.** Add a portable Markdown skill/agent/prompt document under `contrib/templates/` that instructs an agent to inspect language definitions and code samples, map them to `METRIC_STANDARDS.md`, implement only evidence-backed metrics, create synthetic positive/negative/unknown fixtures, document unsupported cases, run required checks, and produce a PR summary. Require citations to source documents for language-specific claims and forbid copying proprietary sample contents into fixtures.
4. **Define adapter contribution standards.** Extend the adapter contract documentation to cover repository management, source control, issue/backlog/work-item trackers, and future hosted evidence sources: target scoping, read-only behavior, minimum credentials, bounded pagination/timeouts/response sizes, normalized evidence, privacy/identity policy, sanitized errors, and recorded-response fixtures. Document how product-specific fields map to shared metrics without implying that missing API evidence is a negative practice signal.
5. **Provide an agent instruction template for adapters.** Add a second portable Markdown skill/agent/prompt under `contrib/templates/` that takes official API docs and synthetic or redacted samples, produces a capability proposal first, then adapter code/tests/docs only after the contract is satisfied. Require official-source citations in contribution docs and disallow real secrets or customer records.
6. **Identify other safe extension bundles.** Define contribution contracts/templates for dependency manifest ecosystems, analyzer rules, and report renderers where these can be added independently. Keep orchestration, schema migrations, cryptographic identity handling, and core security boundaries maintainer-reviewed rather than agent-generated extension points.
7. **Build bundle validation and contributor workflow.** Add a documented local validation command or script that validates bundle structure, metric IDs, fixture privacy, extension conflicts, and declared capabilities; add synthetic fixtures and CI checks. Publish PR checklist, compatibility/versioning policy, support expectations, and review criteria in `CONTRIBUTING.md`.
   Deliver the six-language gate alongside Phase 3: packaged JSON manifests, per-language/per-metric modules, exact positive/negative/malformed/ambiguity fixtures plus a common portable example, deterministic offline CLI validation and CI. Validation executes reviewed contributor code, never fixture code or target-provided plugins; document this trust boundary.
   **2026-11-30 extension:** version the manifest/measurement contract for capability profiles and allow supported, unsupported and not-applicable metrics with reasons. Validate imperative portable cases separately from SQL and infrastructure examples; require negative/malformed/ambiguity fixtures, exact output and per-rule coverage for all registered packs. Existing v1 packs remain compatible.
8. **Maintain an evidence-informed research library.** Curate primary research and standards in `docs/research/`, with short summaries of scope, population, findings relevant to CodeScan, and limits. Link research to metric standards and cite the relevant source when adding/changing a metric; do not treat a citation as proof that CodeScan's implementation is validated.

### Phase 9 acceptance

- A contributor can give the metric standards, bundle contract, and agent template to a coding agent with language docs or code samples and receive a structured, reviewable language-bundle PR.
- Adapter contributors have an equivalent contract and agent template for repository-management and issue/backlog systems.
- Metrics use consistent definitions and evidence fields, and unsupported/unknown is distinct from zero or absent.
- Bundles validate offline with synthetic fixtures, contain no secrets or copied proprietary sample code, and cannot bypass CodeScan's safety/privacy controls.
- Contributions remain opt-in by capability and do not change core behavior unless explicitly reviewed and accepted.
- Relevant research/standards and the limits of their applicability are documented alongside metric design.

## 14. Phase 10 — Standalone public-URL frontend assessment

**Goal:** provide a separate executable tool for assessing a public website without repository access or participation by the company being assessed. Keep its output and data model separate from `codescan scan`.

### Tasks

1. **Define the independent product and safety boundary.** Create a separate package/executable (working name `codescan-web`) that accepts one or more public HTTP(S) URLs and optional page paths. It must not require a Git checkout, source bundle, company-hosted credential, or write access. Define output directory, versioned JSON, Markdown, and CSV/snapshot schema, and explain that the tool loads the public page in a browser to measure the rendered result.
2. **Add URL/network safety.** Accept public targets only by default; reject loopback, private, link-local, reserved, and unsupported schemes; revalidate DNS results and every redirect to prevent SSRF and credential forwarding. Do not accept target-site credentials/cookies by default. Use an ephemeral sandboxed browser, isolated profile, strict time/response/resource limits, safe download handling, and no source/output upload.
3. **Implement free/open-source lab analysis.** Integrate Lighthouse CLI or library in a versioned local Chrome environment for mobile/desktop performance, accessibility, best-practices, and SEO audits. Preserve raw audit IDs and values, Lighthouse/browser versions, timestamp, device/network emulation, URL/page, and run status. No aggregate score alone; accessibility audit failures are signals that need human review.
4. **Add real-user field data when available.** Prefer the CrUX daily and History APIs as optional external sources for current/history field metrics. PageSpeed Insights may be offered as a one-off convenience/cross-check, but it already runs Lighthouse and its API documentation currently recommends CrUX APIs for field data; do not count the same Lighthouse lab result twice. Record API/source version, query time, page/origin scope, overlapping rolling window, device segment, percentiles, field-data availability, and limits. Keep lab and field results distinct. Treat missing CrUX data as unavailable, not as poor performance.
5. **Add accessibility/usability review.** Map tool findings to WCAG version/success criteria only where the tool provides reliable rule mapping. Capture manual checks and usability-study questions (keyboard flow, focus order, screen-reader/task behavior, text clarity, task success) as unanswered review items; do not claim full conformance or usability from automated scans.
6. **Support performance tracking.** Allow repeatable scheduled/manual snapshots and comparisons for the same URL/configuration. Store immutable timestamped runs and compare like-for-like metrics; disclose variance and environment changes. Use CrUX's own historical periods when available, noting they are overlapping rolling windows; Lighthouse snapshots are separate point-in-time lab runs. Do not imply causation from before/after snapshots.
7. **Evaluate optional search-interest context.** Google Trends/search-interest data may be a separately labeled optional context only if an appropriate, permitted access method exists. Explain that it is relative search interest, not traffic, site performance, accessibility, or usability; it is not required for the MVP.
8. **Document free-tier and data-source limitations.** Prefer local Lighthouse and open-source accessibility checks as the no-cost baseline. Document API keys/quotas/terms for external endpoints; do not promise unlimited free service. Explain that automated accessibility testing cannot establish accessibility and requires knowledgeable human evaluation.
9. **Test with controlled synthetic sites.** Add local fixtures for redirects, private-address/DNS rebinding cases, slow/oversized responses, script failures, consent overlays, responsive layouts, accessibility positives/negatives, missing field data, API errors, and repeat-snapshot comparison. Tests must not browse arbitrary public sites or use real user data.

### Phase 10 acceptance

- `codescan-web` runs independently of the repository scanner against explicitly supplied public URLs and writes its own versioned, shareable artifacts.
- It runs a reproducible Lighthouse lab audit and can retrieve optional CrUX field/history data when available, with clear source, timestamp, window, and environment distinctions; PSI is at most a one-off cross-check.
- Automated accessibility results are traceable, scoped, and explicitly non-conclusive; the report includes manual review questions and does not claim WCAG conformance.
- Repeated runs can be compared without mixing unlike environments or treating lab data as real-user outcomes.
- Network controls prevent local/private target access and redirects, execution is isolated/resource-bounded, and no target credentials or scan uploads are required.
- Google Trends is optional search-interest context only and cannot be confused with website performance or accessibility.

## 15. Phase 11 — Actionable HTML report presentation

**Goal:** deliver a free, offline-readable HTML report that helps private-equity investors quickly identify material technical risk, scope limitations, and management follow-up questions, then drill into the metric method and raw evidence. Keep the report honest about unknowns, coverage, and heuristic limits.

**Sequencing note:** At the user's direction, begin this report phase now so the report can evolve alongside later analyzer work. This moves presentation work ahead of remaining tasks in earlier phases; those tasks stay open and are not considered accepted by the report prototype.

The report follows this reader flow: (1) an investor risk brief with scope, inventory, priority evidence, and what to confirm; (2) the raw project description, separating observed facts from interpretation; and (3) navigable risk-area/metric details explaining each measurement and linking to its evidence. Finance-facing implications must remain cautious and no remediation costs or deal impact are inferred. The presentation contract is in `docs/REPORT_PRESENTATION.md`; competitive report lessons are in `docs/research/COMPETITIVE_REPORTING_REVIEW.md`.

**Current revision — 2026-11-30:** the user explicitly authorized a five-point metric priority scale: **1 red Must fix; 2 orange Strongly recommend fixing; 3 yellow Fix opportunistically; 4 light green Improve for best practice; 5 dark green Best practice**. This replaces the earlier 0–4/0–100 proposal and the initial report-wide score-free policy. Each product/analysis metric needs all five criteria, traceable evidence, a useful next action and a conditional improvement target; descriptive context is ungraded. Unknown, context-only and not-applicable metrics remain ungraded. There is no blended overall or group score. Add independently versioned `priority_assessments` (contract 1.0) alongside the unchanged legacy v1 `metric_assessments`; language capabilities keep their own contract. Prioritize project-origin quality evidence (path-based classification, not verified authorship) while retaining raw generated/vendor measurements and dependency exposure. The opening should make priority 1–3 metrics visible at a glance, with actionable drilldowns; strengths, unknowns, context and technical evidence start collapsed.

**CVE and complete-evidence revision — 2026-11-30:** expose validated CVE identifiers and links to their NVD overviews on critical advisory matches and in normalized JSON, preserving original advisory IDs and aliases. Add a complete in-report evidence browser with friendly labels, searchable/filterable records, pagination, nested details and an optional local JSON file picker. Embed the same normalized scan JSON for offline use; keep raw JSON a secondary expert view. This explicitly extends the initial native-disclosures/no-JavaScript preference: bundled inline JavaScript may power the evidence browser, while the static priority overview remains readable without it. No remote scripts or background requests are introduced; external CVE/advisory pages open only on deliberate navigation. Treat HTML as carrying the same full evidence exposure as JSON.

### Priority-report revision tasks

1. [x] **P1 — Investigate and correct partial results.** SQLFluff's erroneous T-SQL `DEFINITION` reservation is corrected in a copied dialect; parsed top-level T-SQL control blocks produce static measurements while stored routines, triggers and opaque execution remain partial. Dockerfile parsing accepts valid files without a terminal newline. The actual Ainstein SQL/Dockerfile inputs now complete. SQL/infrastructure focused checks pass 157 tests (+17 regressions), SQL 23/Dockerfile 6 conformance cases (+2 authored fixtures), scoped Ruff and mypy. License lookup excludes non-queryable pseudo packages from registry denominators and retries result-version failures individually; source-origin labels separate project/generated/vendor evidence. The license/origin focused suite passes 166 tests, and a read-only Ainstein lookup yields 698 identified licenses of 701 eligible versions with three explicit metadata gaps. Those gaps remain partial rather than clean results.
2. [x] **P2 — Implement versioned priority assessment engine and rubric.** `codescan.priorities`, `docs/PRIORITY_RUBRIC.md` and `schemas/priority-assessment-v1.schema.json` deliver all five criteria for fourteen product/analysis metrics, conditional targets, confidence/coverage and at most ten examples. Separate `priority_assessment_contract_version: "1.0"` / `priority_assessments` preserve legacy evidence compatibility. Modern source quality uses project-origin files while dependency exposure remains included. The focused engine/report suite passes 63 tests (50 engine cases) covering thresholds, absent/partial inputs, origins and serialization/privacy. Full integration is recorded in P4.
3. [x] **P3 — Render plain-language priorities and drilldowns.** HTML leads with sorted grade 1–3 metric rows and native detail sections for evidence, actions, conditional targets, examples and all five criteria. Grades 4–5, unknown/context records and raw technical evidence start collapsed. HTML/Markdown/JSON share the assessment records; scoring, presentation, assessment/output, CLI and README documentation is updated. A desktop Chromium review at 1365 × 900 CSS px showed all eight problem rows ending at 837 px, with no horizontal overflow, unique IDs, all fragment links resolving, one H1/main and all disclosures closed. At the user's direction, grade 2 uses bright orange `#fb923c` with dark `#431407` text, visibly distinct from red. Final-artifact mobile/axe and full rerun checks are recorded in P4; manual screen-reader acceptance stays open.
4. [x] **P4 — Rerun, reconcile and reopen Ainstein.** Final artifact: `../codescan-output/ainstein-2026-11-30-priorities-final/report.html`, reopened at `http://127.0.0.1:56499/report.html` with native open and headed Chromium navigation observed. The unchanged target yields 830 files/143,733 nonblank LOC and 619 source records: all 588 project-origin files complete; 31 generated records include one correctly partial oversized artifact. SQL and Dockerfile each complete 1/1. License identifiers cover 698/701 versions; `claygl@1.3.0`, `echarts-gl@2.0.9` and `exit@0.1.2` remain explicit metadata gaps. Sixteen priority records reconcile across HTML/Markdown/JSON: 2 red, 1 orange, 5 yellow, 2 light green, 2 dark green and 4 ungraded (including two contexts); fourteen rubrics supply seventy criteria. Final checks pass 795 tests, Ruff lint/format (256 files), strict mypy (139 source files), all 23 packs/134 conformance cases and independent Draft 2020-12 validation of all sixteen priority records. Axe-core 4.14.1 reports zero violations/incomplete checks at 1365 × 900 and 390 × 844 CSS px (36 passing rules), also with the first metric expanded on mobile. Browser review confirms no overflow, all eight problem rows ending at 837.86 px on desktop, one H1/main, unique IDs, valid fragment links, Space disclosure toggling and visible 3 px keyboard focus. Console is clear and the report makes no external requests. Codex usage remains 95%; no pause was needed. Manual screen-reader, platform, release and full SQL procedural/HANA/Sybase acceptance remain open independently.

5. [x] **P5 — Link critical CVE evidence.** `codescan.advisories` validates primary/alias CVE IDs and derives canonical overview URLs. Vulnerability JSON adds `cve_ids`, `cve_overviews`, `cve_status` and `advisory_url` while retaining all raw fields. HTML priority examples and critical-first previews and Markdown show linked CVEs, with explicit no-CVE fallbacks. Validation includes 23 new advisory tests, 116 focused CVE tests, 65 scan/CLI/integration checks and 13 HTML/dashboard checks. An end-to-end 105-advisory case retains its final critical CVE and hostile text with all source fields; full browser/runtime verification is P7.
6. [x] **P6 — Browse the complete evidence inside the report.** `renderers/evidence_explorer.py` provides complete embedded normalized evidence, friendly dataset views, search/filter controls, pagination, full nested details and local JSON import without upload. Scan serializes a single normalized result; compact embedded JSON preserves every parsed value. Ten static explorer tests, Node syntax, Ruff and mypy checks pass. Independent browser checks reconcile 153 complex project functions, five source-pattern candidates, three unidentified licenses and ten critical CVEs. Six malformed/oversized imports preserve the prior view; hostile valid data remains inert text and malicious serialized URLs cannot replace canonical links. Fixture pagination reaches records 51–60/60 and nested evidence 80/80; raw JSON retains all fixture records and `__proto__` metadata. Overview and generic evidence shortcuts restore the original dataset and clear the imported filename; a delayed 500 ms file read cannot overwrite a restored dataset. Final integration evidence is recorded in P7.
7. [x] **P7 — Verify, refresh and reopen the complete-evidence report.** Reopened `../codescan-output/ainstein-2026-11-30-evidence-browser/report.html` at `http://127.0.0.1:58873/report.html`: the native open command succeeds and the Codex panel request is queued. The final Ainstein scan has 830 files/143,733 LOC, 284 advisory matches and ten critical matches, all with linked CVEs in HTML and JSON; metric priorities are unchanged. The approximately 11.7 MB HTML embeds a complete value-equivalent representation of the 21,441,426-byte normalized JSON. Final checks pass 831 tests, Ruff lint/format (262 files), strict mypy (142 source files), all 23 packs/134 fixtures and full-data/CVE reconciliation. The final controller at 1365 × 900 and 390 × 844 CSS px shows ten critical matches of 284 with ten NVD links, zero axe-core 4.14.1 WCAG 2.0/2.1/2.2 A/AA/best-practice violations or incomplete checks, no document overflow, and no console errors/warnings. Prior expanded-record mobile checks also pass with keyboard focus working. All eight overview rows end at 837.86 px on desktop. Critical filtering and generic evidence navigation work with browser networking disabled; the report makes no external requests automatically. External CVE/advisory pages require deliberate navigation and network access. Direct `file://` automation is blocked in the test environment, so direct-file transport/platform and manual screen-reader acceptance remain open; broader platform/release and SQL procedural/HANA/Sybase gates remain separate. Usage is 94% remaining. The final phone-layout polish places file import/restore in a collapsed “Load a different saved scan” disclosure; it begins closed and controller IDs/JSON are unchanged. Repeated 1365 × 900 and 390 × 844 axe checks report zero violations/incomplete checks and no overflow. Opening the disclosure and loading a valid local fixture succeeds, keeps the original top ratings and shows an explicit import banner; the generic evidence navigation restores all 284 original advisories and clears the filename. All 54 focused report/CVE tests, Ruff (262 files) and mypy (142 source files) pass after this final markup change. The native open command succeeds again and the Codex panel open request is queued again. Eight follow-on usability proposals are documented in `docs/REPORT_USABILITY_BACKLOG.md` for discussion and remain unimplemented.

### Authorized nested-project revision — 2026-11-30

The user requested a report choice for nested projects, language/application composition at the top, metrics by language, and child-repository activity with separate or aggregate presentation according to project preference. The report order is **1. Composition; 2. Analysis; 3. What is missing**. This expands the previously root-only history scope. Preferences live in CodeScan-owned local configuration, never require editing the target, and are explicit in report metadata.

- [x] **P8 — Discover and choose scope.** Safe nested Git/credible application discovery, nonoverlapping file ownership, interactive overall/subprojects/both and separate/aggregate choices, persistent per-project preferences and actionable noninteractive flags are delivered. Checks cover 11 discovery/composition tests, 28 new preference cases and 31 current CLI cases (59 combined). Preferences use a canonical-root hash in CodeScan-owned user configuration outside the target, without storing the absolute target path or encryption seed. Ainstein has exactly seven child Git boundaries. The user selected an overall report with per-project breakdowns and aggregate activity with per-repository drilldowns; P10 records the selected rerun and confirms those saved choices were reused unattended. Output-subtree exclusion also has a regression check preventing ancestor directories from being pruned (seven discovery checks pass).
- [x] **P9 — Measure each scope.** Reconciled system/project/language composition, source-only per-language priorities and bounded per-repository history are delivered in `subprojects.py`, `report_context.py` and `repository_activity.py`. Checks pass: 11 discovery/composition, 21 activity, 13 report-context and 28 JSON/Markdown integration tests, plus scoped Ruff/mypy. Ainstein has 830 files/143,733 LOC across seven child Git scopes plus shared/root files and seven analyzed languages. Scope LOC sums exactly: root 8,599; AinsteinAIWebAPIs 11,560; Cube 6,194; finance 43,904; frontend 22,287; sports 8,884; SportsCube 24,756; ui-framework 17,549. All seven histories complete, yielding 1,390 observed repository-commit records and 7,859 numstat file-change entries; shared commits are not globally deduplicated and author identities are never summed. Source findings are filtered by language/deepest scope before grading, generated/vendor/unknown origins stay outside project-code priorities, and SQL/infrastructure callable N/A is retained. Dependency/license/test/documentation metrics remain at their supported scope. Full report delivery and acceptance are P10.
- [x] **P10 — Deliver the three-part report.** The three-part HTML/Markdown reader flow, nested overall/child collection layouts, scoped language metric priorities, repository activity preferences, missing-evidence handling and full evidence filtering are delivered. All 29 collection tests pass, including real both/subproject-only scans and exact nonoverlapping inventories; a regression prevents manifest-only children from inheriting whole-parent Git history. Final checks pass 952 tests, all 23 packs/134 conformance fixtures, Ruff lint/format (277 files) and strict mypy (148 source files); 42 focused checks pass after final safe-link/failure-display polish. The final Ainstein output is `../codescan-output/ainstein-2026-11-30-nested/report.html`, reopened at `http://127.0.0.1:53721/report.html` by a successful native open command (Codex panel request queued). Its 830 files/143,733 LOC reconcile across eight scopes: seven child repositories plus three shared/root files (8,599 LOC), six inventory language categories and seven analyzed profiles. Complete embedded HTML data equals the 21,940,449-byte normalized JSON; HTML is approximately 12.1 MB. All seven repository histories complete with 1,390 repository-commit records/7,859 file-change entries; aggregate author counts remain null. Saved overall/aggregate preferences are mode 0600, contain schema/enums only and are reused successfully by an unattended rerun without layout/activity flags. Browser checks at 1365 × 900 and 390 × 844 report zero axe 4.14.1 violations/incomplete checks, no body overflow, one H1/main, unique IDs and valid internal fragments. The expanded seven-row history table passes on mobile; Space toggles with visible 3 px focus, console is clear and no external requests occur. Scope/language filters reconcile frontend TypeScript branching (21 rows), finance/frontend/shared inventory (200/178/3), project/language/repository views (8/7/7), critical scope counts (shared/root 2, SportsCube 1, ui-framework 7, finance 0) and finance history (118 commits). Usage remains 92%. Manual screen-reader/direct-file/platform/release and full SQL procedural/HANA/Sybase acceptance stay open independently.

### Authorized Composition code-map revision — 2026-11-30

- [x] **P12 — Functional code map.** Delivered `composition_graph.py`, bundled D3 7.9.0 with ISC license/provenance, seven balanced LOC rank sizes, directed static call-site counts and application-clustered responsive HTML. Source files/modules are the implemented structural grouping under the user's file-based bucket rule; business capabilities are not inferred. Explicit Python/JS/TS bindings and selected Java/C#/PHP static calls resolve conservatively; shadowing, aliases, namespace ambiguity, safe source reads and collection caps have regressions. JSON/HTML retain identical nodes/links/coverage, while filters, zoom, one graph Tab stop with arrow navigation, node details and a full paginated table support drilldown. Validation: 1,020 tests, 23 packs/134 fixtures, Ruff/format (284 files), strict mypy (150 source files), successful isolated wheel build with bundled D3/license, plus 29 focused report checks after final layout/keyboard polish. Fresh Ainstein output `../codescan-output/ainstein-2026-11-30-code-map/report.html` contains 962 inventory files/151,043 LOC and all 585 eligible source-file nodes/89 directed links, with 1,149 of 17,052 observed calls resolved (219 cross-file and 930 same-file), zero collection omissions and explicit partial coverage. All seven size buckets have 83–84 files; actual embedded JSON reconciles exactly. Final 1365 × 900 and 390 × 844 Chromium checks show all nodes/links, no overflow and zero axe violations; ArrowRight/Enter selects the correct file and focuses details. A 1,008-node/4,032-link fixture separately verifies visual caps, pagination to the final file, search and responsive execution. Manual screen-reader/platform/release gates remain open independently.

### Authorized continuous code-map revision — 2026-11-30

- [x] **P13 — Continuous module sizes and details.** Continuous LOC diameter with a real 32 CSS-pixel floor, graph contract 1.1, darker weighted edges, no visible node labels, inferred role provenance, LOC/callable counts and separate incoming/outgoing module lists are delivered. Pannable packing centers the largest node and preserves keyboard/table access. Validation: 1,031 full tests, Ruff/format and strict mypy pass. Fresh Ainstein has 585 nodes/89 links; desktop measurements show 32–160px diameters, at least 12px gaps, no SVG text labels, dark slate edges, disabled minimum zoom-out and zero axe violations/overflow. A real small-node mouse click opens the correct module; connected-node details retain the correct outgoing target, and mobile has reliable targets/no labels/no overflow/zero axe violations. Later P14 adds the coordinated project tree.

### Authorized project-tree revision — 2026-11-30

- [x] **P14 — Deterministic project file tree.** Delivered the complete deterministic inventory_files collection and a native lazy project tree beside the cloud. Tree connector/file colors share the graph's application scale; mapped selections reveal filtered/capped nodes and open the same module details, while unmapped files show inventory facts and explicitly unassessed calls. Narrow searches expand matching folders; sibling pages bound large directories. Binary/generated/unsupported files, docs-only scopes and isolated analyzer failures retain their inventory tree. Validation: 1,038 full tests, 12 final renderer/integration checks, Ruff/format (284 files), strict mypy (150 source files), and final Ainstein desktop/mobile browser review pass. Output ../codescan-output/ainstein-2026-11-30-code-map-tree/report.html reconciles 962 files/151,043 LOC with 585 graph nodes/89 links and 377 unmapped tree entries; embedded graph/tree and full-scan JSON equal saved JSON. Actual tree selection of frontend/src/components/Copilot/ratings/CashFlow.tsx changes the graph filter to frontend, selects the correct node, and gives identical tree row/branch/node color rgb(71,85,105). Unmapped .csproj selection reports unassessed calls; Space toggles native folders. At 1365×900 and 390×844, targets remain at least 32px (rounding tolerance), SVG labels are absent, body overflow is absent and axe reports zero violations. Reload reproduces every node coordinate/radius exactly; no external requests occur. Usage is 90% remaining. Manual screen-reader/platform/release/SQL gates remain separate.

### Authorized force-directed overview revision — 2026-11-30

- [x] **P15 — Force-directed application overview and top legend.** Delivered deterministic per-application D3 force simulations with fixed seeded 320-tick layouts, measured application envelopes arranged without overlap, full-radius graph fitting, zoom in/out, clipped darker weighted edges and selected-connection emphasis. The shared application legend appears directly below the heading before the tree, controls and chart. Tree/table/keyboard selection provides an inspection view; full-fit supersedes the earlier minimum on-screen overview size. Final Ainstein browser checks show all 585 nodes/89 links inside the viewport, seven nonoverlapping application areas, active zoom-out and zero visible node labels. Measured nonadjacent edge crossings fall from 773 in the packed layout to 16; arbitrary graph planarity is not claimed. Coordinates repeat exactly after reload; rapid view switching and keyboard toggling work. Desktop/mobile fit and axe checks pass. The saved measured evidence is unchanged; report.html/report.md were refreshed at the existing Ainstein output. Full suite: 1,047 tests; final targeted graph/tree/Mekko suite: 21 tests; Ruff/format (286 files) and strict mypy (151 source files) pass. Manual screen-reader/platform/release/SQL gates remain separate.

### Authorized Mekko view revision — 2026-11-30

- [x] **P16 — Node graph / Mekko view toggle.** Delivered native Node graph / Mekko controls sharing the top legend, complete file tree, filters and module details. Mekko uses all matching mapped modules: application widths equal mapped LOC shares and file heights equal within-application shares. Exact geometry, deterministic order/no mutation, zero-LOC behavior and 2,000-individual-segment aggregation preserving all LOC have seven JavaScript geometry/markup tests. Actual Ainstein has 84,712 mapped LOC across seven applications and 582 positive-line rectangles; three zero-line modules retain tree/table access. Browser area shares sum to 0.9999999999999983 (maximum file-share error 2.43e-17), all chart colors match graph colors, zoom controls hide correctly, rectangle selection opens the same module details and frontend filtering yields 129 positive-line modules. Both views pass 1365×900 and 390×844 axe/overflow checks; rapid switching and native keyboard toggling work. Full suite passes 1,047 tests, with 21 final focused checks, Ruff/format and strict mypy. Measured JSON remains unchanged and the existing Ainstein report is refreshed.

### Authorized project-scope interaction revision — 2026-11-30

- [x] **P17 — Scoped tree expansion and action-button view switch.** Delivered exact project-path tree synchronization and one always-visible Show Mekko / Show node graph button immediately left of Zoom in. Dropdown selection clears stale tree search, opens only the selected project and ancestors, closes other branches and preserves the complete inventory; selected branches beyond the first 100 siblings are revealed without unbounded expansion. All-applications/shared-root resets collapse branches. Mekko hides only the three graph controls; returning restores them, fits the graph and resets tree expansion to dropdown scope. Final checks pass 1,047 tests, 21 focused graph/tree/Mekko tests, Ruff/format (287 files) and strict mypy (151 source files). Ainstein at 1365×900 and 390×844 confirms correct button text/placement, no radios, graph-only control visibility, frontend-only expansion after a conflicting finance branch/search, keyboard activation, all-project collapse, no overflow and zero axe violations. Seven independent synthetic browser scenarios cover nested api/api-old paths, a selected branch beyond 100 siblings, pending-search cancellation, root unmapped facts, full unique pagination and rapid project changes. The saved scan evidence is unchanged and the existing report is refreshed. Separately, docs/COMPOSITION_CLASSIFICATION_REVIEW.md records the Other/unrecognized breakdown and pnpm inventory/license coverage gap as discussion items; taxonomy and pnpm parsing changes are not claimed implemented.

### Authorized developer reporting and decoder revision — 2026-12-01

- [x] **P23a. Bounded nested developer evidence.** Collect author-attributed commit/month/repository and changed-directory-area aggregates across selected Git roots with one generic-label namespace per report. Reuse bounded inert Git execution; preserve date, shallow, cap, malformed, binary, rename, merge and alias semantics. Keep names/emails and GitHub handles out of shareable evidence; retain decoder inputs separately in memory. Delivered developer_report.py, 21 new collection fixtures and 5 legacy identity checks; Ruff and strict mypy pass.
- [x] **P23b. Developer familiarity dashboard.** Show the full generic roster, commits over time by product/aggregate/selected developers, commit bars by repository/developer and top changed areas per developer. Keep full data in readable tables/JSON, preserve stable labels during filtering and state that contribution evidence is not time, productivity, verified expertise or ownership. Delivered offline SVG controls and complete native evidence with 16 focused fixtures and expanded desktop/mobile axe/overflow checks; count-preserving chart aggregation and unavailable totals are tested.
- [x] **P23c. Private decoder export.** Add an explicit private CSV export matching generic labels to Git identities and verified or explicitly mapped GitHub handles. Do not guess accounts from author names/emails. Keep the decoder outside shared reports and support bounded opt-in GitHub association lookup with visible unresolved/conflicting states. Delivered developer_decoder.py with 73 passing resolver/privacy/CSV/identity-rebinding tests, Ruff/format and strict mypy.
- [x] **P23d. Integration and Ainstein verification.** Wire seed-free pseudonym mode plus existing seeded/encrypted compatibility into CLI/scan/JSON/HTML/Markdown, validate privacy and totals on fixtures, refresh Ainstein with fresh read-only nested history, verify charts/filters/accessibility and produce the requested separate decoder. Preserve real coverage gaps. Keep broader release/manual acceptance open; save and pause below 20% usage. Delivered and reopened ../codescan-output/ainstein-2026-12-01-developers/report.html with fresh bounded local history (10 accounts/7 repositories/1,390 commit records/7,859 file-change entries), unchanged source snapshot and separate private decoder. All ten GitHub handles remain explicitly unresolved because origins are Azure DevOps. Public artifact privacy and all embedded/saved data reconcile. Full validation passes 1,365 tests, Ruff/format, strict mypy, 23 pack gates and expanded desktop/mobile browser checks. docs/DEVELOPER_ACTIVITY.md covers CLI, schemas, interpretation, private mappings and source provenance; broader manual/release gates remain open.

### Authorized sortable composition revision — 2026-12-01

- [x] **P22 — Sortable Composition tables and format counts.** Add accessible per-column ascending/descending sorting to file-purpose/origin, application/project and language/file-format tables, including project and Other breakdowns. Default every table to numeric LOC descending, preserve all evidence/filter links and raw numeric sort keys, and replace the format KPI with primary and other counts from the shared grouping rule. Verify numeric/text ordering, stable ties, keyboard/aria states, desktop/mobile rendering and refresh/reopen Ainstein without changing saved scan evidence. Delivered all 28 Composition tables/125 columns with per-column numeric/text toggles, visible indicators, next-action labels, aria-sort and preserved row nodes/links. Static and JS defaults are LOC descending; Other participates in sorting. KPI now reads 11 primary languages / file formats, 22 other. Ainstein desktop/mobile review verifies every column in both directions, keyboard activation, zero axe violations/overflow and unchanged JSON/CSV hashes. Full suite: 1,250 tests, Ruff/format (297 files), strict mypy (155 source files); independent review passes.

### Authorized compact composition revision — 2026-11-30

- [x] **P21 — Compact language/file-format composition.** Show supported rule-pack languages and formats representing at least 1% of whole-system all-file nonblank LOC. Aggregate every remaining format into one Other row with an accessible, initially collapsed complete breakdown; apply consistently to system/project HTML and Markdown composition while preserving normalized evidence and parser-coverage meaning. Delivered shared grouping from exact global format LOC, registered rule availability and dedicated HTML rules, including consistent project selection and full collapsed Other detail. Ainstein shows 11 formats + Other (22 formats/218 files/1,756 LOC); all eight scope aggregates reconcile and all 33 normalized rows remain. JSON/CSV hashes unchanged; HTML/Markdown refreshed and report reopened. Full suite: 1,241 tests, Ruff/format (294 files), strict mypy (154 source files); independent review and desktop/mobile disclosure/keyboard/axe/overflow checks pass. Broader manual acceptance remains open.

### Authorized inventory classification and pnpm revision — 2026-11-30

- [x] **P18 — Meaningful inventory categories.** Introduce a deterministic versioned file classifier distinguishing source code, configuration/data, dependency metadata, documentation, generated/build output, third-party files, binary/assets and genuinely unknown formats. Preserve raw inventory language labels and total file/LOC counts; add known file formats, classification provenance, reconciled category totals and source-only LOC at system/project scope. Present categories and formats at the top of Composition, with full file drilldown and coverage kept separate from format recognition. Include the same metadata in JSON/CSV/tree details and Markdown, without changing parser capability claims. Delivered classifier 1.0 with raw language preserved, conservative .NET origin rules and full inventory drilldowns; 1,193 tests, Ruff/format and strict mypy pass.
- [x] **P19 — pnpm dependency and license inventory.** Add bounded inert pnpm-lock.yaml parsing for reviewed v5/v6/v9 formats, scoped packages, peer variants, exact versions and multi-manifest provenance. Deduplicate registry coordinates; retain non-registry selectors without querying them as published versions. Reject malformed/unsafe/oversized inputs with visible partial status, preserve isolation, and route eligible pnpm packages into the existing license lookup with regression/contributor fixtures. Delivered reviewed v5.0–5.4/v6.0/v9.0 parsing and real scan/HTTP-lookup integration, within the 1,193-test passing suite; all 23 pack conformance gates pass.
- [x] **P20 — Rerun and verify Ainstein.** Run the normal online advisory/license profile with saved overall/aggregate preferences and no target-code execution. Reconcile inventory/category/format/project/JSON/CSV totals, inspect each pnpm manifest and merged license coverage, preserve genuine missing-license records as partial, verify browser interactions/accessibility and reopen the new report. Update the classification review with delivered behavior and remaining limits. Delivered and reopened ../codescan-output/ainstein-2026-11-30-categories-pnpm/report.html: 962 files/151,043 LOC, 88,172 source LOC, zero unrecognized formats, 1,594 dependencies and 1,588 identified licenses from 1,592 eligible versions. All four registry gaps and two non-registry records remain visible; online advisory matches total 285. Independent reconciliation covers eight scopes, CSV/JSON/categories/tree and embedded evidence; desktop/mobile category/license/tree/view navigation, axe and overflow checks pass. Full suite passes 1,193 tests, Ruff/format, strict mypy and 23 pack gates. docs/COMPOSITION_CLASSIFICATION_REVIEW.md records results and limits. Latest usage remains above the 20% pause threshold.

### Authorized report-label revision — 2026-11-30

- [x] **P11 — Rename report sections.** The final labels are **Composition**, **Analysis**, and **What is missing**, with the third label unchanged per the user's clarification. Reports, collection indexes, navigation and documentation agree; stable evidence anchors are retained. Ainstein HTML/Markdown are refreshed, and all 952 tests, Ruff/format and strict mypy pass. The user-requested commit/push is the delivery operation after this completed implementation; unrelated local artifacts stay excluded.

### Tasks

1. [x] Define the reader flow, status vocabulary, interaction, accessibility, privacy, and output constraints in `docs/REPORT_PRESENTATION.md`.
2. [x] Define evidence taxonomy and display policy in `docs/REPORT_SCORING.md`. The user-authorized 2026-11-30 metric priority scale supersedes the earlier 0–4/0–100 proposal; metric-specific criteria and coverage determine whether a priority can be assigned, with no blended score.
3. [x] Define a versioned per-metric assessment contract that maps supported raw measurements/findings to positive evidence, mixed evidence, attention candidate, insufficient evidence, not assessed, and not applicable. Require metric-specific rules, evidence, confidence, and denominators. Never invent scores for descriptive-only signals or produce a blended codebase score. Contract: `docs/METRIC_ASSESSMENT_CONTRACT.md`; schema: `schemas/metric-assessment-v1.schema.json`. The score-free v1.0 records are serialized and rendered for a narrow supported subset.
4. [x] Map the current analyzer catalog to the assessment contract. Identify which metrics can receive an assessment status now, which need validated thresholds, and which must remain descriptive/not assessed. Keep inferred recommendations distinguishable from analyzer facts. Initial map is in `docs/METRIC_ASSESSMENT_CONTRACT.md`.
5. [~] Implement a self-contained HTML renderer and write `report.html` alongside Markdown, CSV, and JSON. The renderer consumes the same scan evidence, preserves legacy score-free v1.0 records and delivers independently contracted metric priorities through P2–P4 above. Broader manual screen-reader acceptance remains open.
6. [~] Deliver the reader-facing flow for composition, metric priorities and missing evidence. P8–P10 implement “Composition → Analysis → What is missing,” nested project choices, language/project composition and metric breakouts, repository activity preferences and direct scoped follow-up. Final Ainstein reconciliation and desktop/mobile browser checks are complete under P10. Formal manual reader/screen-reader acceptance remains open; repository clues do not establish runtime exposure, financial materiality or investment recommendations.
7. [x] Add a raw project-description view for language/LOC, dependencies, application-layer clues, analyzer status, and scan scope. Include conventional test/documentation counts, per-artifact coverage values, repository organization evidence, and explicit limits on combining coverage artifacts.
8. [x] Add metric detail sections with finding rationale, evidence, limitations, analyzer coverage, and stable internal navigation. The initial four evidence-state metrics and finding links are delivered; the current priority expansion and its verification remain tracked separately in P2–P4.
9. [~] Make interactions accessible and low-noise with semantic headings/landmarks, keyboard-visible focus, responsive layout, text in addition to color, and native expandable evidence. Chromium review at 390 and 1365 CSS px found no horizontal overflow; the investor table reflows as labeled cards on mobile, taxonomy and findings start closed, and Space toggles the index. A 2026-11-19 DOM review found one H1, labeled regions, headed tables, unique IDs, named links, and summaries on each disclosure; first Tab reaches the skip link with a visible 3 px outline. Axe-core 4.14.1 reported zero violations/incomplete checks against WCAG 2.0/2.1/2.2 A/AA and best-practice tags on the self-scan, 500-finding synthetic fixture, and a 17,990-file Umbraco CMS scan at both viewports. Scrollable table groups are keyboard-focusable with visible focus. Manual screen-reader review remains open.
10. [~] Escape repository-controlled strings and attributes; do not embed source excerpts/secrets; keep public-URL reports separate. Visible text normalizes invalid Unicode and HTML-forbidden C0/C1 controls, is escaped, and is capped at 2,000 code points; anchors are normalized; static evidence and dependency/advisory/license lists cap at 100; P6 adds direct navigation to complete paginated in-report records, with raw JSON as a secondary export. Regression coverage checks hostile markup, C1 normalization, clipping, and 101-item evidence/dependency/advisory/license collections. `docs/PRIVACY.md` now itemizes exposure by artifact and gives a sharing checklist. A 2026-11-23 bounded review parsed the current Umbraco results.json (17,990 file paths, 1,618 dependencies, 1,610 package-license records, 73 vulnerability records, and 16 findings) and scanned all four generated artifacts. It found no email-like values, absolute paths in structured path fields, target checkout/output paths, private-key headers, AWS access-key patterns, or bearer-token patterns; no source-excerpt fields or nonempty raw author/email identity fields were present. `/Users/` text hits were repository-relative paths under the project’s `Users/` directory, not user home paths. This does not establish general secret/privacy safety; manual review remains. The current HTML/Markdown also now label identity mapping exclusion as not applicable when no in-root mapping file was provided.
11. [~] Maintain synthetic report fixtures and validate reconciliation, summary-to-evidence navigation, output safety, accessibility, and report density as investor-facing content evolves. Existing regression cases cover assessment states, recommendations, coverage details, analyzer/finding links, hostile text, clipping, evidence caps, and distinct analyzer states. The current diligence summary and mobile table have renderer assertions. A refreshed synthetic report with 500 findings and 115 file records is 425,437 bytes; at 390/1365 CSS px there was no horizontal overflow, all 500 details were closed, all 1,046 internal links resolved, and Chromium had no console messages. Axe-core reported zero violations/incomplete checks on the self-scan and synthetic report at both viewports. An earlier browser review of the Umbraco report rendered 17,990 files, 1,618 dependency records, and 15 findings; its 166,418-byte HTML had no overflow, 95 valid internal links, and zero axe violations/incomplete checks at 390/1365 CSS px. An earlier regenerated Umbraco report has 16 findings and is 232,899 bytes; that particular artifact has not had browser/axe review repeated. P4 records the earlier 795-test priority baseline; P10 records the current 952-test full run, 42 final focused checks and nested-artifact browser/axe verification; manual screen-reader acceptance remains open.
12. [x] Document initial HTML usage, status meanings, limitations and artifact compatibility in README and output documentation. The priority-contract revision is part of P3. README points users to `docs/PRIVACY.md` before they email or upload scan artifacts.

### Phase 11 acceptance

- `report.html` is the primary local deliverable and opens offline without contacting a service.
- Readers can move from an at-a-glance summary to raw project description, then from each metric status to its method and underlying evidence.
- Strengths and opportunities are traceable and metric-specific. Unknown, unsupported, not assessed, and not applicable are not rendered as failures or zero.
- No blended quality score is shown; numerical scores/ratings appear only where a reviewed metric rule supports them.
- The report is usable with keyboard and assistive technology, does not rely on color alone, and safely escapes repository-controlled text.
- HTML, Markdown, CSV, and JSON outputs reconcile with the same normalized scan result.

## 16. Phase 12 — Optional analyzer bundles and report consolidation

**Goal:** let a coding agent prepare and run a curated set of pinned open-source analyzers in Docker/Podman or approved isolated tool environments, then consolidate attributable, redacted evidence into the same CodeScan report without making the local baseline depend on optional tooling.

The initial candidate reviews are in [`docs/CONTAINER_ANALYZERS.md`](../CONTAINER_ANALYZERS.md) and [`docs/ANALYZER_TOOL_CATALOG.md`](../ANALYZER_TOOL_CATALOG.md). The catalog separates static analysis, networked advisory/credential verification, image inspection, and tools that execute tests or modify source. The current `container-tool-bundle-v1` schema covers OCI images only; a reviewed native-tool execution contract remains necessary before native packages are orchestrated. Containers and isolated tool environments reduce host conflicts but are not blanket sandboxes. Never build the target, execute its tests, install target dependencies, or run its scripts as a side effect of static scanning. Keep existing OSV and developer-tracking defaults. Preserve upstream findings without converting raw scanner counts into CodeScan scores.

### Tasks

1. **Define the tool registry and bundle contract.** Record execution mode (pinned OCI image, isolated native tool, or separately managed service), immutable image/package lock, tool/version, architecture, upstream/license/rule/data provenance, output format, network behavior, supported languages/assets, resource needs, and report adapter. Specify an explicit native-only profile and optional bundles. Draft schema `schemas/container-tool-bundle-v1.schema.json` and non-runnable `examples/container-tools/diligence-proposal.json` capture OCI candidate metadata; `schemas/analyzer-recommendation-plan-v1.schema.json` defines an inert target-specific plan, not a runnable bundle. The native-tool contract, lock/installation approach, schema stability, and adapter-specific review remain open. The wider candidate set is in `docs/ANALYZER_TOOL_CATALOG.md`.
2. **Add container runtime preflight and preparation.** Read-only `codescan tools preflight [--format text|json]` reports local Docker/Podman availability without pulling images; remote Docker contexts are skipped. `codescan tools recommend PATH --format json` performs local-only filename/extension discovery and emits the inert recommendation schema; advisory checks and test execution require explicit opt-in. `codescan tools list [--catalog FILE]` now reports bundle and tool metadata from a packaged proposal or caller-supplied JSON; it never treats catalog approval as execution support. Remaining work is `codescan tools prepare --bundle NAME` with digest-pinned image downloads, cache checks, local mirrors, and an understandable review summary. Do not silently install a runtime or pull `latest`; scans fail clearly when required images are unavailable unless explicit pull-on-scan is selected.
3. **Build least-privilege execution modes.** For OCI tools, use read-only source mounts, bounded output/temp mounts, unprivileged identity, dropped capabilities, no-new-privileges, default seccomp, no host namespaces, no credentials/environment passthrough, network disabled by default, and bounded CPU/memory/PIDs/time/output; do not mount the host container socket for source scans. For native tools, use a pinned isolated environment, never `npx`/package-manager auto-fetch, and treat project configuration/plugins as executable unless proven otherwise. Any tool that runs tests, builds, providers, or mutates files requires a separate explicit execution profile, disposable checkout, no credentials, and strict resource/network controls.
4. **Prototype the priority candidates.** Evaluate ScanCode for file-level license/copyright evidence; SonarQube Community Build as a separately started heavy service subject to bundled-analyzer licensing; Checkov for discovered IaC; Trivy for container/IaC and non-overlapping security evidence; and Semgrep only with rule-license-approved packs. Also evaluate the scoped candidates in `docs/ANALYZER_TOOL_CATALOG.md`: scc for inventory cross-check; Gitleaks/TruffleHog for secrets; Syft/Grype and pip-audit/npm audit for attributed dependency corroboration; Python tools (Ruff, Pyright, Bandit, Radon, Vulture, Interrogate); TypeScript/JavaScript tools (tsc, type-coverage, ESLint, Knip, Madge); Hadolint and Kubernetes/YAML tools when those assets exist. Keep pytest/Vitest coverage, diff-cover over generated coverage, mutmut, and Stryker in the explicit target-execution tier. Maintain candidate status, licensing, network, and overlap in the catalog; do not run every tool on every target.
5. **Add normalized external tool run and finding records.** Preserve tool, version, image digest, rules/database provenance, input scope, coverage, status, duration, sanitized errors, upstream rule IDs/severity/help references, and stable evidence links. Prefer SARIF 2.1.0 and add explicit adapters for other formats (SPDX, CycloneDX, or tool JSON).
6. **Redact and bound results before report output.** Prevent raw logs, secret matches, source excerpts, absolute paths, and tokens from entering shareable output by default. Preserve a safe local analyst path only under an explicit opt-in and document artifact handling.
7. **Render attributable results and coverage.** Distinguish CodeScan-native and external results, preserve per-tool semantics, show partial/not-assessed coverage, link evidence to normalized JSON, and avoid severity remapping, duplicate inflation, or unsupported aggregate scores.
8. **Add recorded fixtures and resource/security validation.** Use synthetic repos and recorded outputs to cover each adapter, malformed and oversized output, secret redaction, path/symlink escape, nonzero exit, timeout, image mismatch, missing image, network denial, and deduplication semantics. Validate runtime controls without executing target code.
9. **Document user-agent operation and maintenance.** Provide an agent prompt/runbook for checking runtimes, selecting tools by detected languages/assets, summarizing install/data/execution choices, preparing pinned tools, scanning, handling partial results, and reviewing outputs before sharing. Document image/package updates, vulnerability response, provenance, platform support, and per-tool/rule/data license notices.

### Phase 12 acceptance

- A coding agent can prepare a named, pinned analyzer bundle and run it on supported hosts without manually interpreting vendor output; execution mode and environment are visible.
- Static source scanning uses least privilege and is bounded; the project and its build/test scripts are never executed implicitly. Test/coverage/mutation tools require separate explicit opt-in and disposable isolated execution.
- Every external finding names its tool, version, rule/data provenance, scope, status, and original evidence; shareable artifacts redact secrets and source text.
- Unsupported or incomplete tool coverage is visible as not assessed/partial; empty outputs are not described as proof of safety.
- The HTML report consolidates eligible findings while preserving upstream semantics and linking to normalized raw evidence; no aggregate score is created without approved contracts.
- Existing native scan, OSV lookups, developer tracking, and outputs remain usable without a container runtime or optional analyzer installs.

## 17. Testing practices for every phase

- Use TDD for behavior: write a small failing test for the expected public behavior, implement the smallest change, then refactor.
- Keep unit tests focused on pure transformations, parsing boundaries, and model contracts. Use fixture repositories for discovery and integration behavior.
- CLI tests invoke the public command and inspect exit status and output artifacts; avoid testing private helper call sequences.
- Use recorded responses for API and advisory tests. No ordinary test contacts external services or requires real credentials.
- Add a regression test whenever a false positive or data-loss bug is found.
- Assert privacy properties explicitly: no secret values, tokens, absolute user paths, or source excerpts appear unless a documented opt-in says otherwise.
- Keep test fixtures synthetic and small; bound performance tests separately from ordinary CI.
- Required local check before each phase commit: formatter/linter, type checker, and full pytest suite. CI is authoritative across operating systems.

## 18. Commit and review cadence

Use frequent commits with a conventional, descriptive message, for example `feat(inventory): count physical and blank lines`. Each commit should leave the branch understandable and tests green. For a task requiring a broad interface change, first commit the contract and migration tests, then implementation. At each phase boundary, review the diff against acceptance criteria, update docs and phase summary if scope changed, and write a short phase completion note in the PR or commit description.

## 19. Definition of done for the initial MVP (end of Phase 2)

- A user can install and run CodeScan on Linux or Windows without credentials.
- `codescan scan PATH --output DIR` creates `report.html`, `report.md`, `files.csv`, and `results.json`.
- CSV rows include relative path, detected language, LOC, blank lines, and bytes; summaries reconcile with rows.
- The report states scope, skipped/unreadable inputs, analyzer statuses, and limitations.
- The default scan does not run target code, follow symlinks outside the root, or send data over the network.
- User-facing docs explain installation, invocation, output interpretation, and privacy limits.
- CI verifies the same contracts on both operating systems.

## 20. Next Steps — optional post-launch enhancements

- [Keith's idea] Expand the analyzer and integration set based on real engagement needs and analyst feedback.
- [Keith's idea] Add a secure, standardized export bundle for email and project data-room handoff.
- [Claude's idea] Add scan-to-scan comparison to highlight changes in architecture, tests, contributors, and dependency risk.
- [Claude's idea] Add configurable organization profiles for thresholds and report emphasis while retaining raw measurements and evidence.
