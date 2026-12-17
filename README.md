# CodeScan

## Description

CodeScan assesses a software project from a working folder and opens an offline HTML report. A guided launcher handles installation, folder selection and optional extra checks; the advanced command-line interface remains available. It produces an offline HTML report, a Markdown text report, and CSV/JSON evidence for codebase size and language, code quality, tests, documentation, development process maturity, contributor concentration, dependency vulnerabilities, and license risk. The MVP prioritizes useful local scans on macOS, Windows and Linux, with optional adapters for repository hosting and issue tracking platforms. AI-agent skills and adapters can enrich analysis while the core scan remains usable without a particular assistant. Outputs are designed to be shared by email or placed in a project data room for further review.

## Start here

1. Download this repository as a ZIP and extract it into a folder you will keep.
2. Open **CodeScan.cmd** on Windows or **CodeScan.command** on macOS; on Linux run **bash codescan.sh**.
3. Choose report sections first, then the working folder and any optional checks; CodeScan opens the report when complete.

The launchers install a verified, pinned runtime and locked dependencies into your
user cache. No Python setup, manual virtual environment, Docker, Git or admin
access is needed for baseline scanning. The CodeScan application folder and the
code folder you analyze are separate.

**[End-user installation and scanning guide](docs/GETTING_STARTED.md)** covers
first use, section selection, folder selection, extra tools, offline operation and troubleshooting.

For agent-assisted setup, use the [pull, install and assess prompt](docs/agents/INSTALL_AND_ASSESS_PROMPT.md).

The guided flow can combine selected repository and public website checks in one
assessment index. Remaining work is tracked in the [guided assessment
specification](docs/specs/GUIDED_ASSESSMENT_SPEC.md) and [implementation
plan](docs/plans/GUIDED_ASSESSMENT_PLAN.md), including standalone signed release
packaging and clean-machine acceptance. Current local bootstrap prototypes and
open acceptance gates are documented in [Development releases](docs/DEVELOPMENT_RELEASES.md).

A later phase is specified in the [delivery evidence and quarterly work classification specification](docs/specs/DELIVERY_WORK_CLASSIFICATION_SPEC.md) and [plan](docs/plans/DELIVERY_WORK_CLASSIFICATION_PLAN.md). The local quarterly work-mix report and classification overlay are implemented. The versioned tracker evidence contract and offline contributor validator are also available; authenticated provider history, estimate/actual comparisons, and guided-report attachment remain in progress.

## Executive brief (example branch)

`report.html` opens with a one-screen brief: an overall grade, a scorecard by area, what is good,
the biggest risks and a numbered fix list. The full assessment stays one click away. The brief
adds local Git working-practice insights (branch lifetime, review flow, knowledge concentration,
change hotspots) and a module dependency map. Two opt-in flags add more: `--hosted github` pulls
pull-request and issue flow, and `--llm claude-cli` adds an AI review that sends file paths, measured
values and commit subjects to the model provider (add `--llm-excerpts` to also send bounded source excerpts). See [executive brief, insights and AI review](docs/EXECUTIVE_BRIEF.md)
for what each option reads, sends and stores.

## Assess a public website

For direct website-only CLI runs (outside the guided combined flow), no source
code or website login is needed. Install Node.js 22.19 or newer, then prepare
the optional tools once:

```bash
bash codescan.sh web tools prepare
bash codescan.sh web --interactive --open
```

On Windows use `CodeScan.cmd web` with the same arguments. Installed Python packages also provide `codescan-web` directly. Local Lighthouse and axe-core run by default; `--all` additionally sends the public URL to Google PageSpeed Insights. Each selected check has its own findings, coverage, versions and limits in a portable HTML/JSON report. See [Website assessment](docs/WEBSITE_ASSESSMENT.md) for unattended runs, API keys, installation prerequisites and license details.

## Advanced installation and language coverage

Manual installation requires Python 3.11 or newer:

```shell
python -m pip install .
codescan start
```

For development, install `python -m pip install -e ".[dev]"`.

Parser-backed callable packs cover Python, JavaScript, Java, C#, TypeScript, PHP, Go, Ruby, C++, C, Kotlin, Bash/POSIX shell, PowerShell, Rust and Scala. The SQL family adds thirteen explicitly selected static dialects, and seven infrastructure packs cover Terraform/HCL, Kubernetes, Helm, Dockerfile, CloudFormation, Bicep and CI. Metrics declare supported, unsupported and not-applicable capabilities; unavailable evidence is never a clean zero. See the [coverage roadmap](docs/ENTERPRISE_PACK_ROADMAP.md), [capability profiles](docs/CAPABILITY_PROFILES.md) and [contributor checklist](CONTRIBUTING.md).

```shell
codescan packs list
codescan packs validate
codescan packs validate sql --format json
codescan scan PATH --minimal --sql-dialect postgres --sql-dialect-for 'legacy/**=tsql'
```

`languages list|validate` remains supported. SQL is never assigned a dialect from `.sql` alone. HANA/Sybase and full procedural-body analysis remain explicit gaps; Helm/templates and project commands never execute. Hidden workflow files require `--include-hidden`. The [review backlog](docs/PROJECT_REVIEW_2026-11-29.md) retains licensing, platform/release and resource-isolation decisions.

## Usage

```shell
codescan --version
codescan start
codescan scan PATH --output OUTPUT_DIR
# Exceptional minimized profile omits online lookups and developer tracking
codescan scan PATH --minimal --output OUTPUT_DIR
# Unattended nested scan: choose system layout and activity presentation
codescan scan PATH --report-layout overall --activity-view aggregate --save-project-preferences --output OUTPUT_DIR
codescan integrate github OWNER/REPOSITORY --output hosted/github.json
```

Without `--osv-scanner`, a scan uses `osv-scanner` from `PATH`, otherwise the binary from `codescan tools prepare osv`. Advanced `codescan scan` defaults enable online OSV vulnerability lookup, package-license metadata lookup, and pseudonymous developer activity by default. It prompts for an encryption seed; names and emails are written only to the separately encrypted identity map. Use `--minimal` to omit all three, or individual `--vulnerability-scan disabled`, `--no-license-scan`, and `--no-developer-tracking` flags to tailor a scan. Reports label the profile (`full`, `custom`, or `minimal`) and expose analyzer status so omitted or unavailable evidence is not mistaken for a clean result. Online lookups send dependency metadata to OSV.dev and deps.dev; see [privacy guidance](docs/PRIVACY.md) and [OSV-Scanner integration](docs/OSV_SCANNER.md).

Guided setup offers reviewed optional checks matched to the folder: Gitleaks and scc for general code, Ruff/Bandit for Python, Hadolint for Dockerfiles and managed OSV dependency checks. Tools are explicitly prepared with pinned hashes. Static extras run on bounded owned copies, while OSV uses the existing advisory adapter; project packages, builds, tests and plugins are not executed. Upstream findings remain attributed separately from CodeScan ratings. See [native tool profiles](docs/NATIVE_TOOLS.md).

Interactive runs ask for a run contact before analysis: name and email are required; phone is optional. The assessment and complete evidence pages share the same project/date/contact header, including a mailto email link and relative links to each other. Unattended scans can supply `--contact-name`, `--contact-email` and optional `--contact-phone`; legacy unattended omission remains supported. Interactive runs save the contact locally and ask whether to use it next time; choosing No replaces it with newly entered details. Unattended runs can explicitly select `--use-saved-contact`. Contact configuration stays outside the scanned project and is excluded from benchmark previews.

An overall scan writes `report.html`, the separate complete browser `evidence.html`, `report.md`, `files.csv`, and normalized `results.json`. Keep the bundle together when sharing. Critical advisory matches also produce a linked `remediation.html` action plan, grouped by app/project with explicit review status; see [review and sharing standards](docs/REMEDIATION.md). Nested scans offer `overall`, `subprojects` or `both` layouts and separate or aggregate repository activity. Interactive choices are remembered outside the target checkout; unattended scans use explicit flags or saved preferences. Separate layouts add a collection index and independent child report bundles. See [nested projects and saved preferences](docs/NESTED_PROJECTS.md). Review the [artifact-by-artifact privacy and sharing guidance](docs/PRIVACY.md) before emailing or uploading reports; paths, dependency versions, findings, and repository structure can be sensitive.

The HTML report follows **1. Composition → 2. Analysis → 3. What is missing**. Language composition and LOC percentages appear first, including per-project breakdowns. Metric priorities then use **1 red Must fix; 2 orange Strongly recommend fixing; 3 yellow Fix opportunistically; 4 light green Improve for best practice; 5 dark green Best practice**. Open a metric for evidence, a next action and its conditional improvement target. Supported source metrics are graded independently by language and project; global dependency/testing/documentation evidence is not assigned to languages by guesswork. Child Git histories are reviewed even when the parent folder has no repository. Aggregate activity retains per-repository drilldowns and never sums author identities.

Critical advisory details include linked CVE IDs when supplied. The linked evidence.html page embeds complete JSON behind searchable/filterable views and record details; readers can also load a local result file without uploading it. Main-report metric and finding drilldowns still open nearby. Displayed line counts use rounded thousands (k); raw data and scoring thresholds stay exact. Review HTML as carefully as full JSON before sharing. Unknown/context/N/A evidence stays ungraded; no combined score is produced. Source-quality priorities focus on project-origin files, while raw metrics retain generated/vendor evidence and dependency exposure remains included. See the [metric priority rubric](docs/PRIORITY_RUBRIC.md) and [scoring policy](docs/REPORT_SCORING.md).

Seeded mode uses a seed-scoped encrypted identity map; see [Developer identity workflow](docs/DEVELOPER_IDENTITIES.md). Hosted integrations for GitHub, GitLab, Bitbucket Cloud, Azure DevOps Git and TFVC, Azure Boards, Jira Cloud, and YouTrack are separately invoked, explicitly scoped, and write their own JSON artifacts; reviewer/author pseudonymization is available with `--encrypt-developer-identities`.

The [developer dashboard](docs/DEVELOPER_ACTIVITY.md) adds generic contributor
rosters, product/developer filters, monthly commits, commits per repository,
changed-area summaries and a sortable language/year additions/removals table
across nested repositories. Use `--developer-pseudonyms`
for seed-free report-local labels and `--developer-decoder PRIVATE.csv` for an
explicit separate identity decoder. GitHub handles require a verified commit
association or an exact private Git identity mapping; no handles are guessed.

For a reviewed quarterly work-purpose mix, the separate `codescan delivery`
commands keep **Innovation**, **KTLO**, **Maintenance**, and **Unknown** labels
in a private append-only overlay without changing Git history. Unknown remains
in the denominator and weak commit-message signals are not auto-classified.
See [quarterly delivery-work classification](docs/DELIVERY_WORK_CLASSIFICATION.md)
for commands, the static stacked chart, privacy handling and current scope. To
validate a normalized tracker evidence contribution before submitting it, run
`codescan delivery validate /path/to/evidence.json`; the validator is local
only. The schema and [minimal valid example](examples/delivery-tracker/minimal-snapshot.json)
are available for contributors.

The [public benchmark proposal](docs/PUBLIC_BENCHMARKS_PROPOSAL.md) describes
opt-in aggregate comparisons of size, languages, quality, coverage and scan
duration. CodeScan does not publish benchmark contributions. New JSON results
separate local analysis time from advisory lookup and optional-tool time.

Use `codescan benchmarks preview REPORT_DIR/results.json --output PRIVATE_DIR/benchmark-preview.json`
to review the exact proposed fields in JSON and a readable HTML page, entirely
locally. Public library/version/CVE records require a separate explicit selection
and reviewed catalog; no upload occurs. See [benchmark preview instructions](docs/BENCHMARK_PREVIEW.md).

The `agent-bundle` command creates a selective, redacted JSON bundle without sending it anywhere; `agent-commentary` validates references and stores an attributed assistant response separately. See [agent bundle documentation](docs/AGENT_BUNDLE.md) and [commentary artifact/privacy](docs/AGENT_COMMENTARY.md). See the [hosted integration capability matrix](docs/INTEGRATIONS.md).

LOC means nonblank physical lines; NUL-containing binary files have zero LOC and are marked in inventory. Language is inferred from file extension. Additional hosted providers remain planned.

Composition separates source code, configuration/data, dependency metadata,
documentation, generated/build output, third-party files, assets/binary and
genuinely unknown formats. All-file and classified source-code LOC remain
separate, with per-project breakdowns and category links to the complete file
inventory, largest first. Recognized formats do not imply analyzer coverage.
Format tables show languages with CodeScan rules and formats representing at
least 1% of system LOC; an expandable Other row contains the rest. Project tables
use the same format selection, with complete detail retained in JSON.
Dependency and license inventory now includes supported v5/v6/v9
`pnpm-lock.yaml` files; merged package coordinates retain all source manifests.
See [dependency coverage and limits](docs/DEPENDENCIES.md).

Composition also includes an [offline D3 code map](docs/COMPOSITION_GRAPH.md).
Source files/modules use continuous LOC-proportional base diameters. A deterministic
force-directed overview groups modules by application and fits the viewing window,
with zoom in/out. A toggle switches to a Mekko chart of application/file LOC shares.
The shared application legend sits above the chart and tree.
Darker, thicker links show more resolved static call sites. Filter or select a module for its inferred
role, LOC and incoming/outgoing calls. A collapsible project file tree uses matching
colors, includes unmapped files and opens the same module details. The complete
file table is also available. Unresolved calls and coverage limits are shown
explicitly. The graph is descriptive, not runtime traffic or a risk score.

## License

Proprietary. See the repository owner for licensing terms.
