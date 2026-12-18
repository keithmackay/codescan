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

Each extra tool reads an owned copy (snapshot) of the matching files, never the
folder itself. `--tool-max-files N` (default 50,000; 1 to 1,000,000) and
`--tool-max-bytes SIZE` (default 512 MiB; 1 MiB to 16 GiB, given in bytes or with a
`KiB`, `MiB` or `GiB` suffix, for example `--tool-max-bytes 2GiB`) cap that copy; a
file over 2 MiB is never copied. Files are copied in priority order: first-party
source, configuration and project metadata, then first-party tests, documentation
and assets, then generated files, then declared-vendored (`--vendored`) and
third-party files, so on a large repository the team's code fits first. The copy is
written to the system temporary folder, so the size cap is also the most disk space
a tool run can use; files are copied rather than hard-linked because the copy is
made read-only. When a cap is reached the run is partial and its reason names each
limit with counts; `results.json` records `omitted_by_limit` (`files`, `file_bytes`,
`snapshot_bytes`), the first-party omitted count and first-party coverage. A secret
scan (Gitleaks) that omitted first-party files also shows "Secret scanning covered X
of Y files; first-party coverage N%" in the Security area of the brief.

## Advanced commands

```shell
codespyglass --version
codespyglass scan PATH [--output DIR] [--exclude PATTERN] [--vendored PATTERN] [--include-hidden] [--force] [--since YYYY-MM-DD] [--until YYYY-MM-DD]
codespyglass scan PATH [--minimal]
codespyglass scan PATH --extra-tool ID [--tool-max-files N] [--tool-max-bytes SIZE]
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

An overall scan writes `report.html`, `report.md`, `files.csv`, and `results.json`. Nested report layouts are described below. Open `report.html` for the offline interactive report; it bundles CSS, a local evidence-browser script and complete normalized evidence. Native priority details work without JavaScript; the enhanced browser supports search, filters, pagination and readable full records without opening raw JSON. Its optional JSON file picker reads a local result file without uploading it. CVE/advisory overview links open external pages only when selected. `report.md` remains the lightweight text alternative. By default the output directory is `PATH/codespyglass-output`; use `--output` to choose another location. If the output directory is inside the scan root, CodeSpyglass excludes it from inventory and all file-based analyzers, including on later `--force` scans. The excluded output path is recorded in report scope. Existing report artifacts are protected unless `--force` is supplied. Repeat `--exclude` to omit matching relative glob patterns from CodeSpyglass's file-based analyzers. A pattern without `/` matches a path component at any depth; `/` anchors it to the project root; `**` spans zero or more directories. Backslashes are normalized to `/`, so patterns behave consistently on Windows and Linux. Excluding a directory also skips its subtree. Hidden files and folders are excluded by default; `--include-hidden` includes them. CodeSpyglass does not forward these patterns to OSV-Scanner; see its independent ignore behavior in [OSV-Scanner integration](OSV_SCANNER.md). Repeat `--vendored PATTERN` (same syntax) for folders that are vendored copies of upstream projects: their files are classified as third-party (`file_category: third_party`, source origin `vendor`, basis "Declared vendored path (--vendored).") and leave code-quality and risky-pattern priorities, developer activity, Git insights and project language metrics, while their dependency manifests stay in the inventory and advisory scope with `origin: "vendored"`; vendored advisories are counted and listed separately. Generated/build rules and conventional third-party folders still win inside a vendored folder. Nested-project reports receive the patterns re-rooted to each child.

The report automatically prioritizes supported metric evidence on the user-authorized scale: **1 red Must fix; 2 orange Strongly recommend fixing; 3 yellow Fix opportunistically; 4 light green Improve for best practice; 5 dark green Best practice**. Open an action row to see what was observed, what to fix, examples and the conditional target for a better grade. The report first shows system/project/language composition (Composition), then priorities and language-specific metric rows (Analysis), then information gaps and incomplete checks (What is missing). Grades 1–3 lead the scoring section; strengths and supporting technical records start collapsed. Unknown/context/N/A metrics remain ungraded, including lookups omitted by `--minimal`; there is no combined score. Modern source-quality priorities use project-origin files while raw language results retain generated/vendor files and their coverage. Dependency exposure remains included. See [the rubric](PRIORITY_RUBRIC.md) and [output contract](OUTPUT_SCHEMA.md).

Invalid paths, invalid option combinations, and protected existing output use exit code `2`. Output-writing failures use exit code `1`. Individual analyzer failures are recorded in the artifacts; the scan continues and returns `0` when the artifacts are written successfully.

CodeSpyglass skips common generated/vendor folders and does not follow symlinks. Standard scans make online OSV.dev and deps.dev lookups; `--minimal` suppresses these and developer tracking. CodeSpyglass does not execute target project code. The report identifies the selected profile and individual analyzer statuses.

`report.html`, `report.md`, and `results.json` record the scan scope: whether hidden files were included, explicit `--exclude` patterns, declared `--vendored` patterns (`scope.vendored_patterns`), default ignored directories, and symlink handling.

Git analysis reads at most 10,000 commits per repository and has a 20-second command timeout. Nested collection additionally caps repository count at 100, captured command output at 16 MiB and total activity collection at 120 seconds. Reaching the commit limit produces partial status and labels contribution measures as a sample. `--since` and `--until` bound Git activity by UTC committer date; the ending date includes the entire UTC day. Yearly activity is grouped by UTC committer year. The selected window is recorded in the report and JSON artifacts. This option does not fetch missing or shallow history.

Standard local scans include pseudonymous developer activity and prompt twice for a seed using a non-echoing terminal prompt. Names/emails are written only to an encrypted identity map. `--no-developer-tracking` or `--minimal` omits these metrics. On `integrate`, identity pseudonymization remains opt-in with `--encrypt-developer-identities`; it writes an adjacent encrypted identity map. `decrypt-identities` prompts for the seed and emits a CSV mapping to standard output. See [Developer identity workflow](DEVELOPER_IDENTITIES.md) and [hosted integration documentation](INTEGRATIONS.md) for handling details.

`agent-guide` prints (or writes with `--output`) the guide an AI agent follows to run an assessment for a user; it is the packaged copy of the top-level `AGENT_GUIDE.md` and needs no network. `agent-bundle` builds a separate bundle from `results.json` without making network requests. Findings are the default section; repeat `--finding-id` to narrow them and use `--section analyzers` to include analyzer statuses. Absolute paths, emails, and developer IDs are redacted by default. Review the result before sharing; see [Agent bundle format and privacy](AGENT_BUNDLE.md).

`agent-commentary` saves an assistant response separately from scan outputs. It records assistant/model, prompt version, UTC timestamp, human-review status, and bracketed finding references validated against the bundle. It redacts absolute paths, emails, and `DEV-...` IDs from the response, but does not guarantee removal of every secret or sensitive detail. Review the response before sharing; see [Attributed agent commentary](AGENT_COMMENTARY.md).

Standard local scans default to online OSV vulnerability lookup and deps.dev package-license lookup and require an installed OSV-Scanner executable. CodeSpyglass prints a data-transfer notice before scanning. `--vulnerability-scan offline` uses its pre-downloaded local advisory database and performs no network requests; pair it with `--no-license-scan` because deps.dev lookup is online-only. `--vulnerability-scan disabled` omits advisory matching. `--no-license-scan` omits package-license metadata. `--minimal` disables all three default diligence areas (advisories, package-license metadata, and pseudonymous developer activity); individual flags support custom profiles. Local license-file detection is offline and does not interpret terms. Use `--osv-scanner` to select a binary. The scan never installs tools or invokes remediation commands. Guided setup and `tools prepare` can explicitly download reviewed native profiles. See [OSV-Scanner integration](OSV_SCANNER.md).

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

`codespyglass scan PATH --sql-dialect postgres` explicitly selects a SQL dialect. Repeat `--sql-dialect-for 'legacy/**=tsql'` to override by relative path glob; the last matching override wins. Missing dialect yields partial/unknown SQL measurements. HANA/Sybase are explicit unsupported selections. `--c-header-language c|cpp` includes ambiguous `.h` files under the chosen parser; `.C` follows C++ filename convention. Selected SQL/header options are recorded in scan scope. None of these flags executes target code or connects to databases.

Recognized static infrastructure is analyzed locally in every scan profile. Use `--include-hidden` to include hidden workflow inputs. Templates, Jenkins/Groovy, procedural SQL bodies and computed configuration values have the documented partial/unsupported limits; no rendering/build/deployment commands execute. See [capability profiles](CAPABILITY_PROFILES.md) and [coverage](ENTERPRISE_PACK_ROADMAP.md).
