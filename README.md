# CodeScan

## Description

CodeScan is a portable, script-first command-line tool for assessing a software project from a working folder. It produces an offline HTML report, a Markdown text report, and CSV/JSON evidence for codebase size and language, code quality, tests, documentation, development process maturity, contributor concentration, dependency vulnerabilities, and license risk. The MVP prioritizes useful local scans on Linux and Windows, with optional adapters for repository hosting and issue tracking platforms. AI-agent skills and adapters can enrich analysis while the core scan remains usable without a particular assistant. Outputs are designed to be shared by email or placed in a project data room for further review.

## Installation

Requires Python 3.11 or newer.

```shell
python -m pip install .
```

For development, install `python -m pip install -e ".[dev]"`.

Parser-backed language packs cover **Python, JavaScript, Java, C#, TypeScript and PHP**, including JSX/TSX. They share callable syntax metrics and explicit per-language coverage; security rules remain narrow, language-specific review candidates. C/C++, Go, Ruby and SQL have inventory detection but no equivalent language pack yet. See the [language contract](docs/LANGUAGE_BUNDLE_SPEC.md), [metric definitions](docs/METRIC_STANDARDS.md#language-pack-syntax-profile-v1), and [contributor checklist](CONTRIBUTING.md).

Contributors can run the offline gate before submitting changes:

```shell
codescan languages list
codescan languages validate
codescan languages validate typescript --format json
```

The [project review and discussion backlog](docs/PROJECT_REVIEW_2026-11-29.md) records remaining updates, including public contribution licensing, platform/release gates, resource budgets and further language-specific coverage.

## Usage

```shell
codescan --version
codescan scan PATH --output OUTPUT_DIR
# Exceptional minimized profile omits online lookups and developer tracking
codescan scan PATH --minimal --output OUTPUT_DIR
codescan integrate github OWNER/REPOSITORY --output hosted/github.json
```

The standard local scan enables online OSV vulnerability lookup, package-license metadata lookup, and pseudonymous developer activity by default. It prompts for an encryption seed; names and emails are written only to the separately encrypted identity map. Use `--minimal` to omit all three, or individual `--vulnerability-scan disabled`, `--no-license-scan`, and `--no-developer-tracking` flags to tailor a scan. Reports label the profile (`full`, `custom`, or `minimal`) and expose analyzer status so omitted or unavailable evidence is not mistaken for a clean result. Online lookups send dependency metadata to OSV.dev and deps.dev; see [privacy guidance](docs/PRIVACY.md) and [OSV-Scanner integration](docs/OSV_SCANNER.md). The local scan writes `report.html`, `report.md`, `files.csv`, and normalized `results.json`. Review the [artifact-by-artifact privacy and sharing guidance](docs/PRIVACY.md) before emailing or uploading reports; paths, dependency versions, findings, and repository structure can be sensitive. The HTML report is an evidence-first presentation; numeric scores remain disabled until metric-specific scoring rules are reviewed. See the [report taxonomy and scoring rubric](docs/REPORT_SCORING.md). Developer IDs use a seed-scoped encrypted identity map; see [Developer identity workflow](docs/DEVELOPER_IDENTITIES.md). Hosted integrations for GitHub, GitLab, Bitbucket Cloud, Azure DevOps Git and TFVC, Azure Boards, Jira Cloud, and YouTrack are separately invoked, explicitly scoped, and write their own JSON artifacts; reviewer/author pseudonymization is available with `--encrypt-developer-identities`. The `agent-bundle` command creates a selective, redacted JSON bundle without sending it anywhere; `agent-commentary` validates references and stores an attributed assistant response separately. See [agent bundle documentation](docs/AGENT_BUNDLE.md) and [commentary artifact/privacy](docs/AGENT_COMMENTARY.md). See the [hosted integration capability matrix](docs/INTEGRATIONS.md). LOC means nonblank physical lines; NUL-containing binary files have zero LOC and are marked in inventory. Language is inferred from file extension. Additional hosted providers remain planned.

## License

Proprietary. See the repository owner for licensing terms.
