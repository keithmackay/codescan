# Reviewed native optional tools

The guided setup and `codespyglass tools available PATH` offer the reviewed native
subset, not every candidate in the broader tool catalog. The older container
proposal stays inert. No catalog entry alone authorizes execution.

`codespyglass tools prepare ID...` is an explicit download/installation step.
`codespyglass scan PATH --extra-tool ID` runs only already prepared tools and never
downloads a missing executable. Missing, unsupported, invalid or incomplete
tools yield visible status records while core analysis continues. With
`CODESPYGLASS_OFFLINE=1`, preparation reuses verified cached tools and never downloads
missing ones. Advisory/license network choices remain explicit scan options.

## Pins and profiles

`src/codespyglass/data/native-tools-v1.json` records exact versions, platform-specific
official asset URLs/SHA-256 digests and upstream license references. Reviewed
profiles currently use OSV-Scanner 2.7.1, Gitleaks 8.30.1, scc 4.1.0, Ruff 0.17.6,
Hadolint 2.15.1 and Bandit 1.9.4. Bandit uses an isolated environment with the full
hashed wheel lock in `bandit-1.9.4-requirements.lock`; source builds are disabled.
The bootstrap pins uv 0.13.10 and Python 3.12.12 separately.

Only enumerated platform assets are installed. Native archive hashes are verified
before extraction; subsequent use checks the executable/cache integrity marker.
Bandit also checks its environment tree and the trusted CodeSpyglass interpreter
reference. Neither versions nor architectures are silently substituted. Upstream
license metadata is provenance, not legal approval of every component/rule.

| Profile | Managed static command policy |
|---|---|
| Ruff | Isolated settings, no cache/fixes, selected E4/E7/E9/F correctness rules, JSON output |
| Bandit | Fresh pinned environment, isolated Python, owned YAML/INI settings, ignore source suppression pragmas, JSON output |
| Gitleaks | Current-file snapshot only, owned default-rules config and ignore policy, 100% output redaction, no archive/recursive decoding or credential verification |
| scc | Owned snapshot, project ignore/config discovery disabled; independent scoped counts with built-in exclusions disclosed |
| Hadolint | Owned settings, no suppression pragmas, JSON output; original Dockerfile/ShellCheck rule references retained |
| OSV | Existing CodeSpyglass advisory/license adapter and original coverage; no duplicate external findings |

The profile does not execute target packages, builds, tests, templates or plugins.
Inputs are bounded regular text copies with relative paths; symlinks, oversized
files, tool config/ignore policy and credential-file inputs outside the reviewed
profile are not passed through. Each omission remains explicit. The copy holds at
most `--tool-max-files` files (default 50,000) and `--tool-max-bytes` bytes (default
512 MiB), and no file over 2 MiB. Files are copied first-party first (source,
configuration and metadata; then tests, documentation and assets; then generated;
then declared-vendored and third-party), by the same path classification as the
inventory's file categories. Target working
files are never modified. Tool environments and output/temporary files are owned
by CodeSpyglass outside the selected folder.

Native processes retain host privileges. Clean environments, input copies and
wall-time/output bounds (plus CPU/file-size bounds on POSIX) reduce exposure but
do not establish an OS sandbox or network denial. The current profiles intend offline static analysis; only the
explicit metadata profile uses the network during scanning. Runtime/license/data
download behavior must remain visible and reproducible.

## Result contract

JSON adds `external_tool_contract_version: "1.0"` and `external_tool_runs`.
Each normalized run retains tool/version/license, status/reason, original rule
and severity, safe relative file/line, overview references, descriptive metrics,
elapsed time, matched/supplied/omitted file counts, configuration and adapter
provenance, execution/network boundary and limitations. Snapshot runs also record
`snapshot_limits`, `snapshot_bytes`, `omitted_by_limit` (`files`, `file_bytes`,
`snapshot_bytes`), `omitted_by_policy`, `unreadable_files`,
`first_party_eligible_files`, `first_party_scanned_files`,
`first_party_omitted_files`, `first_party_omitted_by_limit`,
`first_party_coverage_percent` (scanned over eligible first-party text files; binary
and policy-omitted files are not eligible) and `snapshot_priority` (tier order with
matched and scanned counts). A run that hit a limit is partial and its `reason`
names each limit with its count. A secret-scanning run (Gitleaks) that omitted
first-party files carries `coverage_limitation`, listed first in its limitations and
shown in the Security area of the brief. Supplied files are not a
claim that every tool parsed every file. Unsupported upstream records and safety
limits cause partial coverage.

Adapters drop secret matches, source snippets, raw logs, private executable paths
and arbitrary interpolated diagnostic messages. Shareable descriptions come from
owned rule/profile explanations. Complete normalized records remain available in
the report evidence browser; previews are explicitly bounded. Original tool
severities do not become CodeSpyglass metric grades, and overlapping tools do not
silently inflate a blended score.

## Maintenance and verification

Updating a tool requires exact official release hashes or a regenerated full
wheel lock, platform/member checks, upstream license/rule/data references and
recorded positive/negative/malformed/oversized/redaction fixtures. Verify no
target config/plugin execution, no target writes, no run-time auto-install,
bounded process failures and truthful skipped/partial states. Run host smoke
tests with synthetic code only; normal tests do not download or install tools.

The CI managed-launcher job exercises first and cached/offline startup from a
different working directory on Windows, macOS and Linux. The [verified matrix](https://github.com/keithmackay/codespyglass/actions/runs/47002930953)
passes all three operating systems, six tool preparations and five static scans.
Additional architectures/configurations still require actual execution evidence;
a manifest entry alone is not proof of platform support.
