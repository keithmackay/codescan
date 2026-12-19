# Command-line reference

For everyday use, open the platform launcher or run `codespyglass` in an interactive
terminal. The [end-user guide](GETTING_STARTED.md) walks through installation,
folder selection and extra checks. `codespyglass start [PATH]` explicitly starts the
same wizard; no-argument noninteractive use prints help and never waits for input.

`codespyglass tools available PATH` lists reviewed native checks matching the folder.
`codespyglass tools prepare ID...` explicitly downloads and verifies selected native
tools. `codespyglass scan PATH --extra-tool ID` runs an already prepared tool, without
installing anything during the scan. Repeat `--extra-tool` for several profiles.
The older `tools list`, `recommend` and container `preflight` commands retain their
inert proposal/research meaning; candidates are not automatically executable.
See [native profiles and limits](NATIVE_TOOLS.md).

## Advanced commands

```shell
codespyglass --version
codespyglass scan PATH [--output DIR] [--exclude PATTERN] [--include-hidden] [--force] [--since YYYY-MM-DD] [--until YYYY-MM-DD]
codespyglass scan PATH [--minimal]
codespyglass scan PATH --report-layout overall|subprojects|both [--activity-view separate|aggregate] [--save-project-preferences]
codespyglass scan PATH --vulnerability-scan offline --no-license-scan --no-developer-tracking
codespyglass tools preflight [--format text|json] [--timeout-seconds SECONDS]
codespyglass tools list [--catalog FILE] [--format text|json]
codespyglass tools recommend PATH --format json [--exclude PATTERN] [--include-hidden]
codespyglass scan PATH --developer-mapping MAP.json
codespyglass decrypt-identities ENCRYPTED_FILE
codespyglass integrate github OWNER/REPOSITORY --output hosted/github.json [--encrypt-developer-identities]
codespyglass agent-guide [--output GUIDE.md] [--force]
codespyglass agent-bundle RESULTS_JSON --output agent-bundle.json [--finding-id FINDING_ID]
codespyglass agent-commentary BUNDLE.json RESPONSE.md --output commentary.json --assistant NAME --prompt-version VERSION
```

`codespyglass tools preflight` checks whether Docker or Podman is installed and whether a local runtime is available. It performs version/context probes only: it does not install a runtime, pull images, contact an explicitly configured remote Docker context, or scan a project. Docker is checked using its local `default` context; remote endpoints are reported as skipped. Podman is forced into local mode. Remote-runtime selection variables are removed from the probe environment and each probe is bounded by `--timeout-seconds` (1–30, default 5).

Use `--format json` for a machine-readable preflight record with host platform and per-runtime status/version, including explicit `image_pull_performed: false` and `project_scanned: false` fields. A successful preflight command exits zero even when no runtime is installed; inspect `local_runtime_available` in JSON or the text status.

`codespyglass tools recommend PATH --format json` inventories local filenames/extensions and emits an inert recommendation plan using [`analyzer-recommendation-plan-v1`](../schemas/analyzer-recommendation-plan-v1.schema.json). It does not read source contents, check tool availability, contact services, install tools, or execute repository configuration. Use `--exclude` and `--include-hidden` to match intended source scope. Networked advisory tools and test runners are marked as requiring explicit opt-in; destinations and tool versions are not checked. The output is a heuristic selection aid, not a scan result or authorization to run tools. Digest-pinned container preparation and execution remain planned; reviewed native profiles use the separate `available`/`prepare`/`scan --extra-tool` workflow.

`codespyglass tools list` shows analyzer bundles and each tool's declared candidate/approval status, version, digest, applicability, and license-review state. It uses the bundled diligence proposal by default; `--catalog` selects another catalog JSON. The list is metadata only: execution is unavailable even if a custom catalog declares an approved bundle. It performs no tool, network, or runtime checks.

An overall scan writes `report.html`, `report.md`, `files.csv`, and `results.json`. Nested report layouts are described below. Open `report.html` for the offline interactive report; it bundles CSS, a local evidence-browser script and complete normalized evidence. Native priority details work without JavaScript; the enhanced browser supports search, filters, pagination and readable full records without opening raw JSON. Its optional JSON file picker reads a local result file without uploading it. CVE/advisory overview links open external pages only when selected. `report.md` remains the lightweight text alternative. By default the output directory is `PATH/codespyglass-output`; use `--output` to choose another location. If the output directory is inside the scan root, CodeSpyglass excludes it from inventory and all file-based analyzers, including on later `--force` scans. The excluded output path is recorded in report scope. Existing report artifacts are protected unless `--force` is supplied. Repeat `--exclude` to omit matching relative glob patterns from CodeSpyglass's file-based analyzers. A pattern without `/` matches a path component at any depth; `/` anchors it to the project root; `**` spans zero or more directories. Backslashes are normalized to `/`, so patterns behave consistently on Windows and Linux. Excluding a directory also skips its subtree. Hidden files and folders are excluded by default; `--include-hidden` includes them. Conventional CI and automation configuration is always included, even without `--include-hidden`: `.github/workflows/**`, `.github/actions/**`, `.github/dependabot.yml|yaml`, `.gitlab-ci.yml|yaml`, `.gitlab/ci/**`, `.circleci/**`, `.buildkite/**`, `.azure-pipelines/**`, `.drone.yml`, `.travis.yml`, `.woodpecker.yml|yaml` and `.woodpecker/**` (`CONVENTIONAL_CI_PATHS` in `src/codespyglass/discovery.py`). These match at the scan root and below any non-hidden folder, so a nested project's own CI files count too. Only the listed hidden components are admitted: other hidden files (`.github/secret.txt`, `.env`, `.npmrc`, a hidden file inside `.github/workflows`) stay excluded, discovery descends into `.github` and the like only far enough to reach those paths, and a matching `--exclude` still wins. Every file-based reader that uses discovery (inventory, language packs, optional tools such as Gitleaks, tool recommendations, the dependency scope) sees the admitted files. CodeSpyglass does not forward these patterns to OSV-Scanner; see its independent ignore behavior in [OSV-Scanner integration](OSV_SCANNER.md).

The report automatically prioritizes supported metric evidence on the user-authorized scale: **1 red Must fix; 2 orange Strongly recommend fixing; 3 yellow Fix opportunistically; 4 light green Improve for best practice; 5 dark green Best practice**. Open an action row to see what was observed, what to fix, examples and the conditional target for a better grade. The report first shows system/project/language composition (Composition), then priorities and language-specific metric rows (Analysis), then information gaps and incomplete checks (What is missing). Grades 1–3 lead the scoring section; strengths and supporting technical records start collapsed. Unknown/context/N/A metrics remain ungraded, including lookups omitted by `--minimal`; there is no combined score. Modern source-quality priorities use project-origin files while raw language results retain generated/vendor files and their coverage. Dependency exposure remains included. See [the rubric](PRIORITY_RUBRIC.md) and [output contract](OUTPUT_SCHEMA.md).

Invalid paths, invalid option combinations, and protected existing output use exit code `2`. Output-writing failures use exit code `1`. Individual analyzer failures are recorded in the artifacts; the scan continues and returns `0` when the artifacts are written successfully.

CodeSpyglass skips common generated/vendor folders and does not follow symlinks. Standard scans make online OSV.dev and deps.dev lookups; `--minimal` suppresses these and developer tracking. CodeSpyglass does not execute target project code. The report identifies the selected profile and individual analyzer statuses.

`report.html`, `report.md`, and `results.json` record the scan scope: whether hidden files were included, explicit `--exclude` patterns, default ignored directories, and symlink handling. Without `--include-hidden`, the scope also records the conventional CI paths admitted by convention (`conventional_ci_paths`), how many files they admitted (`conventional_ci_files_admitted`) and how many a user `--exclude` removed (`conventional_ci_files_excluded`). When the CI configuration pack finds nothing because `--exclude` removed the CI files, its status says how many were excluded and why rather than "nothing to parse".

Git analysis reads at most 10,000 commits per repository and has a 20-second command timeout. Nested collection additionally caps repository count at 100, captured command output at 16 MiB and total activity collection at 120 seconds. Reaching the commit limit produces partial status and labels contribution measures as a sample. `--since` and `--until` bound Git activity by UTC committer date; the ending date includes the entire UTC day. Yearly activity is grouped by UTC committer year. The selected window is recorded in the report and JSON artifacts. This option does not fetch missing or shallow history.

Standard local scans include pseudonymous developer activity and prompt twice for a seed using a non-echoing terminal prompt. Names/emails are written only to an encrypted identity map. `--no-developer-tracking` or `--minimal` omits these metrics. On `integrate`, identity pseudonymization remains opt-in with `--encrypt-developer-identities`; it writes an adjacent encrypted identity map. `decrypt-identities` prompts for the seed and emits a CSV mapping to standard output. See [Developer identity workflow](DEVELOPER_IDENTITIES.md) and [hosted integration documentation](INTEGRATIONS.md) for handling details.

`agent-guide` prints (or writes with `--output`) the guide an AI agent follows to run an assessment for a user; it is the packaged copy of the top-level `AGENT_GUIDE.md` and needs no network. `agent-bundle` builds a separate bundle from `results.json` without making network requests. Findings are the default section; repeat `--finding-id` to narrow them and use `--section analyzers` to include analyzer statuses. Absolute paths, emails, and developer IDs are redacted by default. Review the result before sharing; see [Agent bundle format and privacy](AGENT_BUNDLE.md).

`agent-commentary` saves an assistant response separately from scan outputs. It records assistant/model, prompt version, UTC timestamp, human-review status, and bracketed finding references validated against the bundle. It redacts absolute paths, emails, and `DEV-...` IDs from the response, but does not guarantee removal of every secret or sensitive detail. Review the response before sharing; see [Attributed agent commentary](AGENT_COMMENTARY.md).

Standard local scans default to online OSV vulnerability lookup and deps.dev package-license lookup and require an installed OSV-Scanner executable. CodeSpyglass prints a data-transfer notice before scanning. `--vulnerability-scan offline` uses its pre-downloaded local advisory database and performs no network requests; pair it with `--no-license-scan` because deps.dev lookup is online-only. `--vulnerability-scan disabled` omits advisory matching. `--no-license-scan` omits package-license metadata. `--minimal` disables all three default diligence areas (advisories, package-license metadata, and pseudonymous developer activity); individual flags support custom profiles. Local license-file detection is offline and does not interpret terms. Use `--osv-scanner` to select a binary. `--lookup-timeout SECONDS` (default 600, at most 86400) limits the OSV-Scanner run and each deps.dev HTTP license request; a run that hits it is reported partial with the limit named. The scan never installs tools or invokes remediation commands. Guided setup and `tools prepare` can explicitly download reviewed native profiles. See [OSV-Scanner integration](OSV_SCANNER.md).

## Nested projects and reporting preferences

`--developer-pseudonyms` adds a nested developer dashboard without a seed or
retained identity map. `--minimal --developer-pseudonyms` explicitly enables
local developer evidence while leaving advisory/license lookups disabled.
`--developer-decoder PRIVATE.csv` additionally exports the current generic labels
and recorded Git identities outside the target and public report directories.
`--resolve-github-handles` opts into bounded GitHub commit-account lookup for that
decoder; `--developer-handle-mapping PRIVATE.json` instead supplies exact canonical
Git name/email-to-handle mappings. Never reuse a prior report's dev numbers as
mapping keys. The decoder selects scan-local mode unless
`--encrypt-developer-identities` explicitly retains the seeded encrypted map.
See [developer reporting, limits and mapping format](DEVELOPER_ACTIVITY.md).

`--report-layout overall|subprojects|both` chooses one overall report with per-project breakdowns, independent child bundles, or both. `--activity-view separate|aggregate` chooses repository-level activity or combined repository-commit records with per-repository drilldowns. Discovery recognizes nested Git/worktree markers and conservative package-root clues; it does not run package managers or project configuration.

When nested scopes are found, an interactive terminal asks for missing choices and remembers the result locally. Unattended overall/both scans must supply explicit or saved layout and activity preferences; a missing choice returns actionable instructions. Subproject-only layout defaults activity to separate when unspecified. Explicit flags override saved values for the current run; add `--save-project-preferences` to retain those overrides. Preferences are keyed by a hash of the canonical root in CodeSpyglass-owned user configuration, outside the scanned checkout; `CODESPYGLASS_CONFIG_DIR` can choose an absolute configuration directory. No absolute target path or encryption seed is stored in the preference JSON.

`overall` uses the four normal output files. `subprojects` writes a top-level HTML collection index, `collection.json` and a reconciled system `files.csv`; child bundles live at `subprojects/<project-id>/`. `both` adds those child bundles and `collection.json` to the normal overall bundle. A dedicated output folder is required for collection layouts. Existing planned artifacts are checked before child work begins; use `--force` only to replace intended CodeSpyglass outputs. Child scopes retain parent excludes/dialect choices, exclude deeper child boundaries and keep shared/root files separate.

Repository activity is still collected when developer identity tracking is disabled. It contains anonymous account counts and local history measurements, not author names, emails or pseudonyms. Combined commit records are not globally unique across clones/worktrees, and author counts are not summed. Shallow/capped/failed/unreviewed repositories keep explicit partial or missing coverage. See [nested reporting](NESTED_PROJECTS.md) for exact boundaries, limits, preference locations and output contracts.

## Language pack inspection and validation

`codespyglass languages list [--format text|json]` shows all 23 registered packs, detection rules, parser provenance and capability declarations without scanning a target.

`codespyglass languages validate [PACK_ID] [--format text|json] [--fixtures-root PATH]` runs deterministic offline conformance checks for any registered pack. Omit the ID to validate all packs. Exit 0 means pass, 1 means a contract/fixture failure, and 2 means invalid CLI arguments. `PATH` contains per-language fixture directories; by default use a development checkout's `tests/fixtures/languages`. Fixtures are not shipped in runtime wheels. The validator imports contributor implementation modules, like pytest; use trusted code or isolated PR CI, not an untrusted target checkout.

All scan profiles include these local packs for eligible files; `--minimal` still disables online lookups/developer tracking only. Pack coverage/values appear in `results.json` under `language_analysis`, with the same descriptive summary in HTML/Markdown. See [the contract](LANGUAGE_BUNDLE_SPEC.md) and [contributor checklist](../CONTRIBUTING.md).

## Capability profiles and infrastructure (contract 2.0)

`codespyglass packs list|validate` is the provider-neutral alias of `languages list|validate`. Both inspect/validate all 23 registered packs, including infrastructure, under contract 2.0 while accepting legacy v1 manifests. `--fixtures-root` still points to a directory containing pack fixture folders. CI runs `codespyglass packs validate --format json`.

`codespyglass scan PATH --sql-dialect postgres` explicitly selects a SQL dialect. Repeat `--sql-dialect-for 'legacy/**=tsql'` to override by relative path glob; the last matching override wins. Without either flag, CodeSpyglass infers a dialect only when strong local signals clearly point to one: a database driver in a dependency manifest (for example `pg`, `psycopg`, `asyncpg`, `pgx`, `mysql2`, `Microsoft.Data.SqlClient`, `oracledb`, or `sqlx` with a `postgres` feature), a database server image in a compose file, Dockerfile or chart values file (`postgres`, `mysql`, `mariadb`, `mssql/server`, ...), dialect-only syntax in `.sql` files (`CREATE INDEX CONCURRENTLY`, `jsonb`, `$1` placeholders, `AUTO_INCREMENT`, `GO` batches, `VARCHAR2`, ...), or a dialect-specific suffix (`.pgsql`, `.tsql`, `.plsql`). The leading dialect must score at least 3 and at least twice the runner-up. An inferred dialect is labelled `inferred` with its evidence in `scope.sql_dialect_basis`/`scope.sql_dialect_evidence`, each SQL file's `dialect_basis`, the `language.sql` analyzer message, the `SQL-DIALECT-INFERRED-001` finding and the report's scan scope. When the signals are weak or point to more than one dialect, SQL stays unparsed (partial/unknown measurements, never a clean zero); the `SQL-DIALECT-UNSELECTED-001` finding, each file's reason and the brief's code-health area name the candidates seen and the flag to set. An explicit `--sql-dialect` or a matching `--sql-dialect-for` always wins over inference. HANA/Sybase are explicit unsupported selections. `--c-header-language c|cpp` includes ambiguous `.h` files under the chosen parser; `.C` follows C++ filename convention. Selected SQL/header options are recorded in scan scope. None of these flags executes target code or connects to databases.

Recognized static infrastructure is analyzed locally in every scan profile. Conventional CI configuration in hidden folders (for example `.github/workflows`) is included by default; `--include-hidden` adds other hidden inputs. Templates, Jenkins/Groovy, procedural SQL bodies and computed configuration values have the documented partial/unsupported limits; no rendering/build/deployment commands execute. See [capability profiles](CAPABILITY_PROFILES.md) and [coverage](ENTERPRISE_PACK_ROADMAP.md).
