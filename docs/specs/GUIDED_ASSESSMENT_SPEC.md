# Guided installation and assessment specification

Status: implementation authorized on 10 December 2026; original contract drafted 9 December 2026. This document specifies new work; it does not claim that the complete workflow already exists. See the [implementation plan](../plans/GUIDED_ASSESSMENT_PLAN.md) for delivery gates.

## 1. Outcome

A user downloads a small launcher, runs it, chooses the folder to assess, confirms the proposed checks, and receives one navigable report. CodeSpyglass obtains its own required components, remembers appropriate choices, and explains progress in ordinary language.

The workflow must end with a usable assessment, a clearly identified partial assessment, or a saved failure with a concrete recovery action and a diagnostic package the user can choose to share. A failed check cannot become a good score, a bad score, or an unqualified success.

“Automatic recovery” means repairing CodeSpyglass-owned installation/run state and retrying safe operations within the selected scope. It does not authorize modifying the assessed software, production websites, operating-system security policies, cloud accounts, credentials, or billing.

## 2. What exists and what must be added

This assessment includes the current working tree, including the completed but uncommitted P32/P33 changes.

| Area | Existing capability | Required addition |
|---|---|---|
| Launch | Windows, macOS and Linux wrappers bootstrap from an already extracted CodeSpyglass source tree. | A standalone small download that obtains an authenticated CodeSpyglass release without requiring the repository ZIP. |
| Python | Hash-pinned uv, managed Python, locked dependencies and user caches. | Release-level verification, transactional application installation/update, recovery and component inventory. |
| Folder selection | Optional Tk Browse dialog and quoted/pasted path fallback. | Reliable platform adapters and an interactive folder navigator when a graphical dialog is unavailable. |
| Discovery | Languages, formats, nested projects, SQL choices and matching reviewed native extras. | A shared discovery snapshot and one project-specific assessment plan covering code, websites and extras. |
| Preferences | Global last folder, selected native tools and online choice; separate project report preferences. | Versioned project-specific check selections, website mappings, devices and download/network choices. |
| Contact | Saved local contact, confirmation/replacement, explicit unattended reuse. | Reuse this behavior; do not add a second contact store. |
| Extra tools | Reviewed native static tools prepare explicitly and contribute normalized evidence. | A common prerequisite/recovery interface and consistent execution status across all components. |
| Website | Independent Lighthouse, axe and optional PageSpeed backend/CLI. | Managed Node/npm, integrated website setup and generic combined reporting. |
| Combined output | Repository extras are integrated; the Ainstein website collection was assembled as a specific deliverable. | A generic assessment session and report assembler, rather than relying on one-off scripts. |
| Recovery | Bounded subprocesses, verified downloads and some typed errors. | Durable checkpoints, stage retries, stale-lock recovery, transactional report publication and support export. |

Evidence: [launchers](../../install/bootstrap.sh), [Windows bootstrap](../../install/bootstrap.ps1), [wizard](../../src/codespyglass/setup_wizard.py), [setup preferences](../../src/codespyglass/setup_preferences.py), [project preferences](../../src/codespyglass/project_preferences.py), [contact storage](../../src/codespyglass/contact_config.py), [native extras](../../src/codespyglass/optional_tools.py), [website runtime](../../src/codespyglass/web_runtime.py), [website assessment](../../src/codespyglass/web_assessment.py), and [P24 verification](../SETUP_VERIFICATION_2026-12-02.md).

## 3. User journey

### First use

1. **Download and start.** The download page offers the correct platform launcher and shows the publisher/release. The user runs it without installing Python, Node, Git or Docker manually for the advertised supported assessment profiles.
2. **Prepare CodeSpyglass.** Install the verified core into user-owned storage. Show the current step, approximate download size when known, progress and Cancel. This initial core preparation must work before the richer wizard is available.
3. **Choose report pieces first.** Once the verified core starts, ask which report sections to run before target discovery, contact prompts or optional preparation. Offer repository/website/custom presets and explicit section IDs; omitted independent work is not executed. Agent-driven setup asks the same question before launching an unattended run.
4. **Choose the working folder.** Open the native folder chooser. If unavailable, offer an interactive directory navigator and a paste-path option. Validate readability and the output/configuration locations.
5. **Confirm the contact.** Preserve P33: use saved name/email/optional phone only after confirmation in interactive runs. Choosing No collects and saves a complete replacement. First entry saves it locally.
6. **Review what was found.** Show languages/formats, application boundaries and whether Git history is present. Ask the existing nested-report and activity questions only where relevant. SQL dialect remains an explicit choice; `.sql` alone does not establish a dialect.
7. **Choose websites.** Ask for the public website associated with the system or each application, or choose “No public website” / “Skip website checks.” Candidate URLs may be suggested with their source, but never silently selected. Confirm the exact hostname and application association.
8. **Review the proposed assessment.** One screen shows the core assessment, relevant optional checks, website profiles, downloads, external services and important coverage limits. Restore this project's earlier choices and highlight newly applicable checks. Users can accept the recommended static checks or change selections without a series of technical installation questions.
9. **Prepare and run.** The user starts the reviewed plan. CodeSpyglass validates prerequisites, obtains selected components and runs the independent stages. It fixes known owned-state problems within the recovery rules below.
10. **Read the report.** Open the combined report automatically. Show completion/coverage separately from software quality. Where something is missing, show the reason, next action and a retry option.
11. **Get help if needed.** Offer a local, reviewable diagnostic package beside unresolved failures. The user decides whether and where to share it.

### Later use

The launcher reuses verified installed components, offers the last working folder and restores that project's selections. It confirms saved contact details, shows changes in detected languages/checks/website mappings, and asks the user to start the current plan. New checks or changed network permissions cannot become authorized solely because a previous profile exists.

An unfinished run offers **Resume**, **Start a new assessment**, or **Discard unfinished assessment**. Discarding a run cannot delete the project, saved contact or earlier completed reports.

## 4. Distribution and installation

### Downloads

| Platform | Recommended deliverable | User action |
|---|---|---|
| Windows | Publisher-signed self-extracting `.exe` containing a small bootstrap payload. Also provide a normal ZIP with the signed executable and an optional signed PowerShell entry point. | Download and run the executable; the ZIP alternative requires extraction first. |
| macOS | A versioned `.sh` launcher with a short instruction to run the downloaded file. An optional signed/notarized application wrapper can be considered after the initial release. | Run `bash` on the downloaded script; no Homebrew or manual virtual environment setup. |
| Linux | The same shell workflow with platform detection. | Run the downloaded script in a terminal; graphical desktop integration is optional. |

A normal ZIP file cannot execute or extract itself. The Windows self-extracting experience therefore uses an executable containing an archive; the ZIP is an alternative delivery container. Do not promise that an unsigned downloaded script will double-click successfully under every desktop or organization policy.

### Installation contract

- Install per user, outside both the application source download and the assessed folder. No baseline administrator rights, global PATH changes or global package-manager changes.
- Separate installed application versions, component caches, private settings, unfinished sessions and final reports. Moving the launcher must not orphan the installation or reset project preferences.
- A version-specific initial launcher pins its release manifest digest and approved sources. Verify that digest before executing downloaded content. Each artifact also has an expected digest and platform identity. An initial script cannot establish its own authenticity merely by downloading a checksum from the same mutable location: document the trusted HTTPS/publisher-signed initial-download boundary and publish independently verifiable signatures for IT distribution.
- Installed updates use a signed release manifest verified against an already trusted release key. Reject untrusted downgrade/replayed channel metadata. An explicit local rollback may select an already verified, compatible last-known-good release that has not been revoked; it is not permission to accept stale network metadata. Expiry/freshness gates acceptance of new metadata; offline reuse of an already verified installation follows the documented offline policy and cannot erase a known revocation. Never mix releases during a run or follow an unverified mutable branch archive.
- Stage, verify and smoke-test a component before atomic activation. Interrupted or corrupt staging cannot appear ready. Use process/OS locks rather than treating the age of a lock directory as proof that its owner died.
- Obtain only the components needed for the selected plan. The final report records actual component versions, not an assumed version from the launcher filename.
- Install the reviewed application/dependency wheels rather than compiling missing components on the user's machine as a generic fallback. The first release may retain current built-in parser dependencies in the locked core; splitting parser downloads by detected language is a later size optimization, subject to measurement and compatibility review.
- Keep signing credentials in the release environment, never in user downloads. Windows signing/timestamping and PowerShell policy behavior require real downloaded-file acceptance tests; signing does not guarantee acceptance by every enterprise policy. See [SignTool](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool) and [PowerShell execution policies](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_execution_policies).
- Do not change execution policy, disable Gatekeeper/SmartScreen, remove security controls, or silently elevate to make installation appear successful. A permitted alternate launcher or an IT-approved distribution is a documented recovery route.

### Supported platforms

Publish a release-specific **component capability matrix**, not one blanket “Windows/Mac/Linux supported” claim. Initial full-workflow candidates are Windows x64, macOS Apple Silicon/Intel and supported glibc Linux x64. Freeze exact vendor-supported OS versions in the release manifest after validation. Windows ARM64, Linux ARM64 and musl are supported only for the combinations with reviewed artifacts and passing acceptance; core-only capability must be distinguished from browser/tool capability.

If a selected component has no reviewed compatible build, explain that before download and offer to omit it. Never substitute an arbitrary executable, architecture, package version or container.

## 5. Managed prerequisites and ancillary checks

One reviewed component registry must describe platform/architecture, version, immutable source/digest or package lock, license/notices, runtime dependencies, input applicability, execution/network mode, adapter/schema, limits and readiness probe.

| Component | When required | Provisioning policy |
|---|---|---|
| uv / Python / CodeSpyglass | Core assessment | Reuse existing managed installation work and add verified application release acquisition. |
| Node/npm | Local website checks | Prepare a pinned user-scoped runtime; do not depend on Homebrew, global npm or an inherited PATH. |
| Playwright/Chromium/Lighthouse/axe | Selected local website checks | Install the reviewed package lock and matching browser; verify actual browser readiness and preserve sandboxing. |
| Reviewed native extras | Matching selected inputs | Reuse pinned native profiles and normalized adapters. |
| Git | Selected history analysis with repository metadata | Resolve a vetted compatible executable, or prepare a reviewed managed distribution where advertised. Otherwise show a history gap; source inventory must remain available. The portable Git supply/licensing approach is a release-gate decision. |
| Docker/Podman, language builds/tests | Only a future separately approved execution profile | Not baseline dependencies and not implicitly installed or executed. |

Browser packages require matching browser binaries; Linux can also require system libraries. Detect missing libraries and offer administrator instructions or omission rather than silently installing OS packages. The whole workflow must remain useful when optional browser preparation cannot complete. See [Playwright browser preparation](https://playwright.dev/docs/browsers).

Language detection offers only **implemented, reviewed executable profiles**. Wider catalog suggestions are identified as unavailable/planned, not presented as working checkboxes. Explain briefly why each check applies. Baseline “ancillary tests” means static analyzers and public-site checks, not running arbitrary code from the project.

Installing project dependencies, running pytest/Vitest/build scripts, launching containers, probing credentials or authenticating to the assessed application requires a separate future execution contract with explicit scope, reviewed isolation, side-effect/network controls and acceptance tests. A previous static-tool choice never grants this permission.

## 6. Configuration and input scope

Use three separate concerns:

1. **User settings:** contact and general preferences. Reuse P33 contact storage and its confirmation/replacement semantics.
2. **Project profile:** versioned settings keyed to the canonical selected folder, stored outside it. Include report layout, activity view, SQL choices, selected/declined tools, website-to-application mappings, device profiles and external-service choices.
3. **Frozen run plan:** the exact effective choices, tool versions, scope, permission decisions and input identity for one attempt. Changing a profile cannot change an already running plan.

Snapshot the confirmed run contact in private session/report metadata. Later edits to the saved contact cannot rewrite historical reports; support exports still exclude that snapshot.

Migrate existing global selected tools as defaults for the first project profile; preserve explicit declines and tools temporarily inapplicable. Re-evaluate applicability on later discovery. Newly detected languages or changed tool/network requirements must be surfaced for review. Unsupported/missing capability remains visible rather than becoming a quiet zero.

Website association is explicit. A backend-only or offline project may have no public site. Multiple applications can share a confirmed site, and one application can have multiple confirmed public targets. Deduplicate identical URL/device/configuration observations without implying that a public homepage represents an entire application or authenticated journey.

Do not mine `.env`, credentials or arbitrary source strings to choose a website. Allowlisted documentation/deployment hints may suggest candidates without executing configuration. Reject credentials in targets and preserve public-target/DNS/redirect controls. `ainstein.com` and `ainsteinai.com` illustrate why a different hostname requires confirmation.

Report contact is intentionally present in local reports. API keys, proxy credentials, encryption seeds and login cookies are not stored in project profiles, run plans or report JSON. By the owner's decision (P37, 2026-12-16; plain-text storage explicitly confirmed by the owner on 2026-12-17), the Azure DevOps token and Anthropic API key entered in the guided flow are remembered in a plain-text, owner-only `.env` file in the CodeSpyglass configuration directory, not in the OS credential facility; CodeSpyglass also reads `GITHUB_TOKEN`/`GH_TOKEN` there and a `.env` in the launch folder, never one inside the assessed project. The file is outside every profile, plan, report, journal and support package and is never written into the contact JSON. Moving these values to the OS credential facility with an opaque reference remains a possible hardening, not a current requirement. Credential prompts appear only after the user selects the hosted-flow or ai-review section, use hidden input and can always be skipped. Unattended runs need explicit saved-contact/profile/download/network choices and cannot block on an invisible prompt.

## 7. Website and hosted-service behavior

Automate local Lighthouse and axe once a valid public URL and compatible runtime are selected. Preserve mobile and desktop observations separately. Schedule local performance measurements one at a time, with no competing CodeSpyglass downloads or CPU-heavy analyzers during their measurement window. Other applications can still affect results; record conditions and retain the normal variance caveat.

PageSpeed is an optional hosted service. Preflight authorization/quota and disclose that the public URL is sent to Google. Anonymous quota zero, daily exhaustion, invalid/restricted key and API-disabled responses need setup or quota availability; repeated identical calls or alternate API hostnames are not recovery. Continue local work and report the hosted gap. See [Google's setup guide](https://developers.google.com/speed/docs/insights/v5/get-started) and [REST reference](https://developers.google.com/speed/docs/insights/rest).

The normal public PageSpeed website is a separate manual route, not a guaranteed automated fallback. The report may link to it or accept an explicitly sourced observation/export. Visible UI observations must retain their provenance, rounded precision and incomplete detail; never label them as a successful API response or full raw audit. No private frontend key extraction or hidden endpoint reuse.

Keep local/hosted results, browser versions, device/throttling profiles, lab measurements and real-user field data distinct. Missing CrUX data is unavailable, never zero. Do not average these scores with repository five-point ratings or count duplicate tool findings as unique problems.

## 8. Run coordination and durable results

The shared engine coordinates existing scanners rather than duplicating their analysis logic. Its units are input/discovery validation, selected preparation, core repository scan, native extras, each website/device/tool, consolidation and report publication.

Each unit records a state (`pending`, `running`, `succeeded`, `partial`, `blocked`, `failed`, `skipped`, or `cancelled`), timestamps/duration, dependencies, input/configuration fingerprint, public component/schema versions, bounded attempt count, reason/action codes and verified artifact references. These are execution states, not software grades.

- Commit stage state before and after work. On restart, an interrupted running unit becomes pending, never succeeded.
- Checkpoint at component boundaries initially; rerun an interrupted core repository scan as a whole. Analyzer-level caching is a later optimization.
- Verify inputs before reusing a result: Git HEAD alone omits dirty/untracked files, nested repositories and exclusions. Maintain protected local content-based input identity for relevant files and configuration. Do not publish that identity in support exports.
- Protect input identity during execution too. Prefer one immutable CodeSpyglass-owned source snapshot and observed content manifest shared by core/static tools. Record the capture interval; ordinary file copying is not an atomic filesystem snapshot. Detect changes during capture and between stages using relevant content manifests/as-read digests and before/after checks. If stable capture is unavailable or checks detect edits, retain per-stage identities, mark the observation partial/non-reusable as appropriate and offer a bounded recapture/replan. Never publish mixed inputs as one stable source identity. Pin Git-history references separately and retain their observation interval.
- A source/configuration change invalidates affected repository units. URL/device/tool changes invalidate corresponding website units. Website reuse always discloses its observation time and offers fresh measurement.
- Keep collection/publication time separate from component observation times. A resumed or rerendered report must not label retained older evidence as newly measured.
- Preserve all attempts and their limits. Never select the highest performance score from retries.
- Bound concurrency and owned subprocesses; make cancellation available and show a heartbeat at least every five seconds during long stages.
- Normalize successful outputs before publication. Generate a fresh report generation, validate its schemas/digests/relative links, then atomically publish a completion pointer/manifest. Keep previous report generations intact.

The user should be able to rerun a failed component or regenerate HTML without repeating valid unchanged work. An unavailable optional dependency cannot erase the repository results.

## 9. Recovery contract

| Problem | Automatic action within the selected scope | If not resolved |
|---|---|---|
| Temporary download/network failure | Up to two retries within a total stage budget; bounded backoff. | Retry, choose an approved mirror/cache, or omit the affected optional component. |
| Incomplete/corrupt owned install | Quarantine owned staging and prepare the same reviewed version again. | Block that component with the exact category and recovery action. |
| Digest mismatch | Discard the unverified temporary download; one clean download from the reviewed source. | Stop the component; never learn a replacement hash from the failed asset. |
| Stale lock | Recover only after ownership/location validation and proof no process owns the OS lock. | Wait or cancel; never delete an active installation. |
| Native runtime/browser crash | One bounded retry using a fresh owned process/profile. | Retain evidence and continue independent units. |
| TLS/hostname/private-target rejection | Diagnose using verified system trust and allowlisted codes. | Confirm target or request site/network repair. No TLS bypass or silent hostname switch. |
| Quota zero, invalid key or missing cloud authorization | Explain the specific setup action; no unchanged retry loop. | Continue other checks; user can configure authorized access later. |
| Genuine temporary provider rate limit | Respect a valid retry delay within the remaining budget. | Record a hosted-service gap. |
| Unsupported inputs or missing language coverage | Continue eligible analysis and record omissions. | Show the affected files/metrics/capability gap. |
| Tool timeout/resource cap | Stop owned processes and retain completed evidence. | Offer an explicitly chosen larger supported profile, not removed limits. |
| Permission/disk/output failure | Clean only verified disposable owned state; preserve checkpoints. | Offer a different safe location; never chmod/delete the project or silently elevate. |
| Report rendering failure | Preserve normalized results; retry rendering only. | Open a simple recovery page or show paths/actions without inventing a completed report. |
| No GUI/browser available | Use directory navigation/path entry and save the offline report. | Display a copyable local file path; auto-open failure does not invalidate analysis. |

Classify failures by their dependency impact. A core bootstrap failure prevents analysis; produce bootstrap diagnostics. An optional website/tool failure produces a report with gaps. A readable subset of a project can produce a partial report with exact coverage. Required-check mode may stop dependent work, but must preserve completed independent evidence.

Disk exhaustion or an unwritable user profile can also prevent writing diagnostics. Provide a small copyable console summary in that case; do not promise that a support ZIP is always possible.

## 10. Report and diagnostic deliverables

### Assessment bundle

Recommended new guided-run layout:

```text
assessment-<run-id>/
  report.html                 # combined entry point
  assessment.json             # versioned session/results index
  code/                       # current repository report bundle, unchanged internally
    report.html
    evidence.html
    results.json
    ...
  websites/<target-id>/<device>/
    report.html
    results.json
  support/                    # only explicitly prepared local diagnostic exports
```

The direct `codespyglass scan` and `codespyglass-web` contracts remain compatible. The new guided collection gets its own schema and release/migration documentation; do not silently redefine repository `results.json` as a mixed collection.

The combined page follows the familiar **Composition → Analysis → What is missing** flow. Put selected/completed check counts and urgent actionable findings near the top. Link to readable evidence and per-application/site/device details. Failures expand nearby with their reason, usable evidence, next step and retry action. Preserve repository risk colors, upstream website scores and unknown/grey states without an invented blended score. All pages share the supplied contact and correct source dates.

The portable report is an unprivileged document. Its retry/support controls expand nearby instructions with a validated run ID, or link to an already generated local preview/download. Executing retries, reading private session state and creating new support exports belong to the trusted launcher/session UI after its normal validation. The first delivery introduces no report-to-shell command execution, privileged local HTTP bridge or automatic custom-protocol handler. Any future browser-based live control channel needs a separately reviewed authentication/origin/action contract.

### Developer support

An unresolved failure offers **Prepare diagnostic package**. Creation is local; show a readable preview and exact outgoing field manifest before export. No automatic email, issue creation, upload or benchmark publication is implied.

Use a dedicated strict-allowlist schema, not a recursive ZIP of the run directory or the agent-interpretation bundle. Default contents are a fresh package UUID, public CodeSpyglass release identifier, coarse OS/architecture, public component/profile/schema versions, stage states, durations/attempt counts, allowlisted failure/action/exit/status categories, omission counts and public installation-pin verification outcomes. “Key configured” may be a boolean; never its value.

Exclude contact details, usernames/machine names, paths, target URLs/IPs, repository remotes/commits, developer identities, target dependency inventory, source/findings/snippets, browser profiles/traces/screenshots/HTML, cookies, headers, environment dumps, raw child/provider output and stack locals. Project fingerprints and other stable target identifiers stay local. Version 1 has no optional target-specific identifiers or reproduction attachments: additional context requires a separately specified future schema/consent decision. Credentials, encryption seeds, cookies, raw logs, source and identity maps cannot be enabled through a diagnostic checkbox. A public hostname can still identify confidential diligence work.

Construct an archive from fixed known filenames. Validate bounded typed fields against the registry; string-pattern redaction alone is insufficient. Preview and export must match exactly, escape hostile text and make no background requests. Support-sharing consent is separate from future benchmark-publication consent.

## 11. Retention and completion

Recommended defaults: remove disposable source snapshots/browser profiles after their unit finishes; offer unfinished session/diagnostic-draft cleanup after seven days, excluding active locked sessions; keep completed reports and saved contacts until the user removes them. Provide Keep longer and organization overrides. Cleanup touches only validated owned directories and is not a claim of encryption or secure erasure.

Human completion labels are **Completed**, **Completed with gaps**, **Needs your action**, **Not requested**, and **Cancelled — results saved**. Retain original analyzer states underneath. No website requested is different from a selected website that failed.

For unattended use, recommend exit `0` for a published report, `1` for failed required work or strict-completeness failure, `2` for invalid input/setup choice, and `130` for cancellation. A machine-readable completion manifest is authoritative; exit zero alone does not establish complete coverage. Freeze these semantics before exposing the new command.

## 12. Recommended decisions and remaining choices

Recommended for the first delivery: native/terminal wizard reuse, public unauthenticated websites, reviewed static extras, per-user install, per-project choices, sequential local performance tests, local diagnostic export only, partial-report preservation, and explicit hosted-service setup. Retain the independent scanners beneath the coordinator.

Resolve before implementation gates: publisher/signing ownership and release hosting; exact full-workflow platform matrix and portable Git supply; bootstrap verifier implementation and key lifecycle; whether a managed graphical app is a later enhancement; and the seven-day unfinished-state retention default. These are proposed decisions, not completed release capabilities.

Out of initial scope: automatic production certificate/DNS fixes, cloud key/account creation, bypassing organization policy, authenticated application journeys, arbitrary project test/build execution, automatic support uploads, whole-site crawling and a complete offline first-install distribution. A separately built offline bundle is a later delivery option; cached offline runs remain supported where their selected components exist.
