# Guided assessment implementation plan

Status: implementation authorized on 10 December 2026, starting with G0; original plan drafted 9 December 2026. The [specification](../specs/GUIDED_ASSESSMENT_SPEC.md) defines the requested experience. P34 delivered the planning documents; P35 now implements them and records gate evidence in PHASES_SUMMARY.md. Unchecked gates remain open.

## 1. Delivery approach

Reuse the existing installers, wizard, contact storage, analyzers and website backend. Add a coordinator and distribution layer around them. Preserve the independent command-line contracts and tool evidence schemas.

Deliver the first integrated workflow for reviewed static repository checks and public, unauthenticated websites. Add target build/test execution only through a separate future isolation and authorization project. A language/tool appearing in an inert recommendation catalog does not make it executable.

The first production gate includes all of: a real standalone download, managed supported prerequisites, folder navigation, saved project choices, combined results, bounded recovery and local diagnostic export. A working source checkout or the one-off Ainstein collection is not acceptance of that gate.

## 2. Dependency order and parallel work

```mermaid
flowchart TD
    G0["G0: Freeze contracts and release decisions"] --> G1["G1: Verified release artifacts"]
    G0 --> G3["G3: Session and project profile models"]
    G0 --> G8["G8: Support export schema and preview"]
    G1 --> G2["G2: Standalone bootstrap lifecycle"]
    G1 --> G4["G4: Managed component preparation"]
    G3 --> G5["G5: Shared wizard and folder navigation"]
    G3 --> G6["G6: Execution, checkpoints and recovery"]
    G4 --> G6
    G5 --> G6
    G6 --> G7["G7: Combined report and publication"]
    G2 --> G9["G9: Clean-machine release acceptance"]
    G7 --> G9
    G8 --> G9
```

After G0, distribution, session/wizard, and support-schema work can proceed in parallel. The recovery and reporting teams use synthetic component outcomes until preparation is integrated. Freeze shared interfaces first; avoid simultaneous ownership of the same CLI/wizard files.

## 3. G0 — Contracts and decisions

Owner: product/architecture with release and analyzer maintainers.

- [ ] Approve the specification's first-delivery scope and explicit exclusions.
- [ ] Freeze the release/component capability matrix, initial supported OS/architectures and the meaning of core-only versus full-workflow support.
- [ ] Select Windows self-extracting bootstrap technology through a small spike: no separately installed .NET/Python/Node requirement, signed downloaded-file launch, native folder selection, safe embedded-archive extraction and normal-user execution.
- [ ] Freeze initial manifest pinning, signing/key rotation, hosting, rollback and publication responsibilities. Prove the initial verifier works without assuming Python/Node is already installed.
- [ ] Freeze `ReleaseManifest`, `ComponentSpec`, `ProjectAssessmentProfile`, `AssessmentPlan`, `StageResult`, `SessionManifest`, `SupportBundle` and guided collection schemas.
- [ ] Decide portable Git provisioning, retention defaults and the new command's partial-report exit semantics. Do not advertise unavailable component/platform combinations.
- [ ] Map current global preferences into per-project defaults without losing explicit declines or duplicating the P33 contact store.

**Acceptance:** reviewed schema examples include a successful run, partial website failure, cancellation, source-changed resume and bootstrap-only failure. The schema rejects raw credentials, arbitrary diagnostic strings and unknown support fields. Every later gate has a stable contract and compatibility policy.

## 4. G1 — Immutable releases and component registry

Primary touchpoints: `pyproject.toml`, `uv.lock`, `install/`, `src/codespyglass/data/`, new release-building workflow and release schemas.

- [ ] Build immutable CodeSpyglass wheel/runtime payloads from the reviewed revision, with version, hashes, dependency locks, licenses/notices and public build provenance.
- [ ] Measure the locked core download/cache footprint. Keep the current built-in parser dependency set initially unless a reviewed per-language split provides a demonstrated benefit; lazy optional-tool/browser preparation must not depend on that optimization.
- [ ] Produce version-specific Windows self-extracting and ZIP payloads plus macOS/Linux scripts. Keep the initial payload limited to bootstrap functions and recovery messages.
- [ ] Define signed release/channel manifests and launcher-pinned initial manifest digests. Reject invalid signatures, expired/replayed new metadata, untrusted downgrade, unapproved sources, platform mismatch and archive traversal/link entries. Distinguish user-approved local rollback to an already verified, compatible, non-revoked release and cached offline use from acceptance of stale network metadata.
- [ ] Define the reviewed component registry for core Python, native extras, Node/npm, browser packages/Chromium and any advertised managed Git distribution.
- [ ] Keep new runtime releases separate from existing runs; retain last-known-good verified application versions for rollback.
- [ ] Sign and timestamp the Windows distribution/scripts with the approved publisher. Publish detached verification material for script/IT distribution; document the initial download trust boundary accurately.

**Acceptance:** a clean machine can inspect and verify every required asset from a small launcher, without Git metadata or a previously extracted source tree. Tampered or mixed-version assets never execute. An absent platform pin produces a specific unsupported-component result. Release credentials are absent from all artifacts.

## 5. G2 — Standalone bootstrap, update and early failure handling

Primary touchpoints: existing platform wrappers/bootstrap scripts; proposed `install/release_loader.*` and a minimal native Windows bootstrap.

- [ ] Detect OS/architecture and obtain the exact verified application payload into user-owned storage.
- [ ] Reuse managed uv/Python setup, but key application environments by release identity rather than the location of the source checkout.
- [ ] Implement exclusive preparation locks, bounded downloads, staging, readiness probes and atomic activation. Recover only verified orphaned owned staging.
- [ ] Add cached reuse, install resumption, user-approved update, last-known-good rollback and explicit cache/output relocation.
- [ ] Keep saved settings, contacts and final reports through upgrades and application rollback. Preserve schema compatibility or block unsupported downgrade clearly.
- [ ] Show progress/cancellation before the Python wizard exists. Capture a minimal allowlisted bootstrap failure record using facilities actually available at that stage.
- [ ] Provide a copyable error summary if storage or the diagnostic writer itself is unavailable.

**Acceptance:** fresh, repeated and cached-offline launch works from any current directory, including paths with spaces/Unicode. Interruptions at each install boundary cannot leave a false-ready installation. Concurrent launches cannot delete each other's state. A core install failure gives a bounded next action/support record without touching the assessed project or changing OS policy.

## 6. G3 — Session and per-project profile model

Primary touchpoints: `setup_preferences.py`, `project_preferences.py`, existing contact modules; proposed `assessment_profiles.py`, `assessment_session.py` and versioned schemas.

- [ ] Store project-specific selected/declined tools, website mappings, devices, online metadata choices, SQL choices and report scope outside the target.
- [ ] Migrate existing global last-folder/tool choices as defaults; retain existing report-layout/activity preferences and P33 contact behavior.
- [ ] Capture a frozen effective plan with component versions, permissions, dependencies and execution budgets. User profile edits cannot mutate it.
- [ ] Assign opaque run/stage/target identifiers; retain actual paths and input fingerprints only in private local state.
- [ ] Persist bounded event/state records and immutable per-attempt artifact references. Validate state/schema/version transitions and interrupted-stage recovery.
- [ ] Define source identity over relevant contents, dirty/untracked changes, nested repositories, exclusions and settings; do not rely on Git HEAD alone.
- [ ] Define immutable captured-input manifests, capture intervals and stage-specific identities, including edits during capture/execution and separately pinned Git references. Do not claim an ordinary copy is an atomic filesystem snapshot.

**Acceptance:** two projects restore different selections and URLs; new language/tool discovery is reviewed; explicit declines remain declined. Corrupt/migrated settings do not leak into a scan silently. A source, URL or profile change invalidates the correct dependent results while preserving the earlier attempt as historical evidence.

## 7. G4 — Common prerequisite and network preparation

Primary touchpoints: `optional_tools.py`, `optional_tool_adapters.py`, `web_runtime.py`, `network_tls.py`; proposed component/preflight interfaces.

- [ ] Normalize readiness into `ready`, `preparation_required`, `unsupported`, `needs_user_action` and `failed`, with registry-derived actions and sizes where known.
- [ ] Prepare selected Node/npm and browser components by pinned artifact/lock, using absolute managed executable paths. Test the boundary where the current POSIX launcher resets PATH.
- [ ] Reuse reviewed native tool provisioning and static snapshots. Reject target package-manager configuration, plugins and lifecycle scripts.
- [ ] Detect browser system-library/support requirements before a long run; provide a supported administrator action or omission, never silent OS package installation/elevation.
- [ ] Apply a coherent verified OS-trust/proxy policy across downloader, uv, Python, Node/npm and browser. Do not assume Python's native TLS fix automatically configures the other runtimes.
- [ ] Preflight confirmed website targets and selected hosted services after user consent. Distinguish invalid certificate/hostname/private target, transient connection failure, zero/daily quota and invalid/restricted credentials.
- [ ] Support private entry of an existing authorized hosted-service key and an optional OS credential reference. Do not silently create projects/keys, enable services or change billing. Partial (P37, 2026-12-16): hidden, skippable guided entry, validation and owner-only `.env` storage exist for the Azure DevOps token and Anthropic API key (`src/codespyglass/credential_prompts.py`, `src/codespyglass/env_file.py`); website-service keys (PageSpeed) and an OS credential reference are not done.
- [ ] Finish selected downloads/preparation before local performance measurements. Reuse verified caches; never infer permission to download a newly discovered tool from an old profile.

**Acceptance:** a supported clean machine with no host Node/npm/browser/Git setup can prepare the advertised selected components. Core/static work survives optional browser/system-library/hosted-service failures. PageSpeed zero quota produces one diagnosis and setup action, not repeated unchanged calls. A missing/unadvertised Git distribution yields a precise history gap.

## 8. G5 — One guided setup and folder navigator

Primary touchpoints: `setup_wizard.py`, `cli.py`, `web_cli.py`, contact/preferences helpers; proposed platform folder adapters.

- [ ] Start both launcher and agent-driven scans with composable report-section choices; unselected independent analyzers, network services and processes must not run. Preserve shared prerequisites and explicit Not requested evidence.
- [ ] Add native Windows/macOS folder adapters and optional Linux desktop adapters without relying on Tk being present in managed Python.
- [ ] Add terminal directory navigation and path/drag-and-drop fallback for systems without a usable GUI. No shell evaluation of user paths.
- [ ] Show detected languages/applications and relevant reviewed checks, including separate reasons for recommendation and prerequisites.
- [ ] Add confirmed public-site/application mapping, device/check choices and explicit No public website / Skip choices.
- [ ] Reuse saved contact confirmation/replacement and project selections. Highlight changed applicability and network requirements.
- [ ] Present one understandable final plan: folder, contact, nested reporting, selected checks, downloads and external destinations. Start approves that plan's preparation and execution together while the engine keeps those stages separate.
- [ ] Expose equivalent deterministic unattended inputs. Invalid/missing necessary choices fail before analysis; no invisible prompt.

**Acceptance:** an ordinary user completes the supported first-run path without a command-line dependency installation. Folder cancellation, wrong paths, missing GUI, nested projects, unknown SQL, no public website and changed saved selections have clear flows. Selecting static checks never runs project tests/builds or installs project dependencies.

## 9. G6 — Execution, checkpoint/resume and recovery

Primary touchpoints: `scan.py`, `scan_collection.py`, `optional_tools.py`, `web_assessment.py`; proposed `assessment_runner.py`, stage/recovery registry and session journal.

- [ ] Wrap existing scanners as coordinator stages with stable dependency/input/output contracts and preserved raw normalized evidence.
- [ ] Factor optional execution and publication boundaries currently composed inside `write_scan` so the coordinator can retry a native tool without rerunning core analysis. Keep the direct entry point composing the same behavior for compatibility; avoid duplicate OSV lookups or duplicate optional execution.
- [ ] Feed core/static tools the same protected captured inputs where feasible. Validate as-read/before-and-after identity; mid-run edits require bounded recapture/replan or explicitly partial stage-specific observations, never a silently mixed stable-source claim.
- [ ] Permit bounded independent work, but establish a measurement barrier: no competing CodeSpyglass preparation/download/CPU-heavy analysis during local speed profiles. Acquire a local performance lease across CodeSpyglass sessions.
- [ ] Preserve successful stages when another fails; represent blocked, skipped, partial and cancelled units accurately.
- [ ] Implement only the specification's bounded safe recoveries, with per-stage attempt and total-time budgets. Preserve all attempts and never choose a best score after retry.
- [ ] Resume unchanged successful units only after version/input/artifact verification. Initially rerun an interrupted core scan as one unit rather than adding fragile analyzer-level caching.
- [ ] Implement rerun failed checks, change-and-replan, rerender report and safe discard. Profile changes require a new frozen plan and invalidate dependent work.
- [ ] Stop owned descendants on cancellation/timeout and clean disposable snapshots/profiles. Retain useful completed results and private unfinished-state metadata.

- [x] Defect fixed 2026-12-17 (P35c10): the guided repository-plus-website run was rejected with `invalid_input` because the wizard sent plan-owned keys as repository options; the runner's per-key allowlist is unchanged in intent and now also validates value types. Option journaling is unaffected: options are never journaled and a retry with options is refused.

**Acceptance:** fault injection at every state boundary proves truthful outcomes, bounded retry counts and preservation of completed work. A failed optional website does not erase repository results. Interrupted `running` state never becomes completed. Resume detects dirty/untracked/nested/exclusion changes and cannot silently mix observations from unlike website configurations.

## 10. G7 — Combined report and transactional publication

Primary touchpoints: current repository/website/evidence/remediation renderers; proposed collection schema and generic assessment assembler.

- [ ] Implement the specification's new guided collection bundle and `assessment.json`, with unmodified current repository/website child schemas.
- [ ] Render Composition, Analysis and What is missing with shared contact, actual source dates and per-application/site/device details.
- [ ] Keep execution coverage separate from technical risk. Preserve five-point repository priorities, upstream 0–100 website scores and native tool evidence; no blended score or guessed missing value.
- [ ] Put useful priorities and selected/completed/gap counts at the top; provide nearby failure details, next actions and readable complete evidence. Portable retry/export controls show trusted-launcher instructions or existing local artifacts; new execution/export generation stays in the validated launcher/session UI, with no report-to-shell or privileged HTTP bridge.
- [ ] Represent PageSpeed API and any explicitly imported/manual hosted observation as distinct provenance, including absent raw export/rounded precision. P32's Ainstein artifact becomes a regression example, not the implementation.
- [ ] Build and validate a complete new generation before publishing the completion manifest/pointer and opening the report. Preserve previous generations and valid JSON if HTML fails.
- [ ] Preserve direct `codespyglass scan` / `codespyglass-web` outputs and add migration/release documentation for the guided bundle change.
- [x] Portable cross-links between the child repository and website reports of one guided bundle (P39, partial G7 delivery; the G7 checklist and acceptance stay open). When a guided run publishes both a repository assessment and website assessment(s), the repository `report.html` and `evidence.html` (or the project-collection index for `subprojects`) link to each website report (one link per site and device, labelled by the site's host), and each website report links to the repository assessment, its evidence page and, for partial repository results, shows `(partial)`. Links are relative (`../websites/<id>/<device>/report.html` from `code/`, `../../../code/report.html` from a website folder), come from the frozen plan and the repository outcome inside `run_composed_assessment`, and are passed to the pure renderers as `SiblingReportLink` records (`src/codespyglass/report_links.py`); with no links the output is unchanged and plain `codespyglass scan` / `codespyglass-web` never link. Child reports are digest-recorded when each stage finishes and cannot be edited afterward, so the repository stage (which runs first) links from the plan, and a website stage that fails writes an unreferenced, key-free "no results were produced" page so that link never dangles; the combined index is minted later with a new generation id, so it links to the children but the children do not link back to it. Evidence: `src/codespyglass/report_links.py`, `report_header.py`, `html.py`, `evidence_explorer.py`, `website.py`, `scan.py`, `scan_collection.py`, `web_assessment.py`, `assessment_runner.py`; tests `tests/unit/test_report_cross_links.py` (default output unchanged, both directions resolved against a real composed run and a moved copy, several sites, single-sided runs, failed website/repository, partial state, hostile labels, digests) and the adjusted fakes in `tests/unit/test_assessment_runner.py`. Not verified in a browser or on Windows.

**Acceptance:** report/component JSON reconciles exactly, all portable relative links work, no unexpected external requests occur, and desktop/mobile/keyboard/axe checks cover expanded failures and evidence. Publication interrupted between any two artifact writes cannot expose a mixed generation as complete. Failed browser opening gives the saved report location rather than invalidating analysis.

## 11. G8 — Local diagnostic preview and export

Primary touchpoints: new `support_bundle.py`, support schema/renderer/CLI; reuse error codes but not the existing agent-bundle payload.

- [ ] Implement a strictly allowlisted, bounded support record with public component identities, safe stage/error/action categories and a fresh random package ID.
- [ ] Produce a readable local preview and exact field manifest. Export only fixed known filenames; never recursively archive a run or config folder.
- [ ] Exclude contact/target identities, source/findings, target dependencies, paths/URLs, fingerprints, cookies/headers/secrets, raw child/provider output and stack locals. Version 1 has no optional target-specific fields or reproduction attachments.
- [ ] Defer any broader reproduction context to a separately reviewed schema/consent design; no checkbox can enable credentials, seeds, cookies, raw logs, source or identity maps. Keep support export distinct from benchmark publication.
- [ ] Keep sending/upload/issue creation out of the first implementation. Users explicitly share the downloaded package through their chosen channel.
- [ ] Add retention/cleanup controls limited to verified owned drafts and inactive unfinished sessions; preserve completed reports and contact settings.
- [ ] Test minimal bootstrap-only records and inability to write a package, including a small copyable console summary.

**Acceptance:** hostile strings and secrets in every error path cannot enter the default archive through raw messages or metadata. Preview and archive JSON match exactly. Export works offline, performs no background requests, contains no hidden filesystem metadata and never sends anything automatically.

## 12. G9 — Clean-machine release and end-user acceptance

- [ ] Publish a component/OS support matrix from actual artifacts and tests, not from the uv/Python matrix alone.
- [ ] Exercise real browser-downloaded Windows artifacts with publisher/MOTW/policy behavior and normal-user accounts; validate supported macOS/Linux entrypoints without a source checkout.
- [ ] Test no preinstalled Python/Node/Git/Docker, cold/warm caches, Unicode/spaces paths, installation from another working directory and launcher relocation.
- [ ] Test enterprise proxy/trusted inspection CA, invalid CA/hostname, blocked downloads, missing system libraries, disk/permission failures and offline cached operation.
- [ ] Run the fault, privacy, resume and report scenarios below on the relevant supported platforms; include real browser smoke tests in addition to Node fixture tests.
- [ ] Provide end-user quick start, uninstall/cache relocation, offline limits, update/rollback, support export and troubleshooting documentation.
- [ ] Complete license/notice, publisher-key, privacy and platform release reviews. Keep a production signing prerequisite visibly open if credentials/ownership are not available.

**Acceptance:** a new user can complete the selected supported workflow or reach a truthful actionable partial/recovery result without developer intervention. No unfinished signing, platform or support-sharing work is labeled accepted because unit tests passed.

## 13. Acceptance scenarios

| ID | Scenario | Required evidence |
|---|---|---|
| A01 | Clean standalone download | Full guided flow without source checkout or manually installed advertised runtimes. |
| A02 | Archive/manifest tampering | No unverified asset executes; clear integrity failure and safe owned-state handling. |
| A03 | Cached/offline run | No downloads; only eligible cached checks run; online omissions are explicit. |
| A04 | Unsupported platform/component | No guessed fallback build; correct component-level scope/gap. |
| A05 | Folder picker unavailable/cancelled | Usable navigator/path fallback; cancellation causes no scan. |
| A06 | Two projects and changed languages | Independent restored profiles; newly applicable checks reviewed; declines preserved. |
| A07 | Contact first/reuse/replace/cancel | P33 semantics and private storage preserved; no contact in support export. |
| A08 | No public website or declined network | No corresponding downloads/requests; correct Not requested coverage. |
| A09 | Multiple apps/sites/devices | Explicit associations; correct deduplication and independent observations. |
| A10 | Wrong website/certificate/private redirect | No target substitution or security bypass; other safe checks survive. |
| A11 | PageSpeed quota/auth failures | Specific action, bounded/no pointless retries, no cloud mutations. |
| A12 | Browser/system dependency failure | Repository/other eligible tools still produce usable results. |
| A13 | Interrupt or concurrent preparation | Active state protected; incomplete installation never ready. |
| A14 | Crash after each stage/publication write | Correct resume; no mixed generation marked complete. |
| A15 | Source/profile/URL changed on resume | Affected result reuse rejected; older evidence retained and dated. |
| A16 | Analyzer crash, timeout or oversized output | Owned processes stop; successful evidence and scope limits remain. |
| A17 | Full disk / unwritable output | Alternate-location/recovery path; minimal copyable error when no file can be written. |
| A18 | Report rerender/browser open failure | Results preserved; rerender without rescanning; saved path usable. |
| A19 | Hostile error/support payload | Strict allowlist; zero secret/PII/path/raw-output leakage in preview and export. |
| A20 | Cleanup/upgrade/rollback | Only owned eligible state removed; source, settings and final reports preserved. |
| A21 | Local performance scheduling | CodeSpyglass's own download/CPU/browser jobs do not compete with timed profiles. |
| A22 | Legacy direct CLI compatibility | Existing repository/web schemas and direct command behavior remain valid. |
| A23 | Inputs edited during capture or execution | Tracked, untracked and nested-file edits cannot produce a silently mixed stable-source claim; recapture/replan or partial stage-specific evidence is explicit. |

Use synthetic fixture projects covering Python, JavaScript/TypeScript, Java, C#, PHP, static SQL dialects, infrastructure and a no-web backend, plus nested repositories and unsupported formats. Keep public live-service smoke tests outside deterministic fixtures; do not make CI depend on an anonymous Google quota or a real client site.

Contributor validation should retain `codespyglass packs validate` and add a proposed `codespyglass workflow validate` gate for component manifests, state transitions, recovery decisions, privacy/support fixtures and generated-bundle links. Publish example manifests, a conformance checklist and exact failure expectations before accepting third-party preparation/recovery adapters.

## 14. Rollout and discussion points

Recommended rollout: opt-in preview using existing trusted source launchers → internal full standalone release on the first validated OS matrix → signed public release after G9. Do not advertise the source-preview workflow as the final downloadable installer.

No calendar or cost estimate is committed by this plan. G0 should size packaging/signing, cross-platform runtime supply and clean-machine testing after the short feasibility spikes; existing analyzer work is reused, while release engineering and recovery are the main new scope.

Decisions needing review are publisher/release ownership, initial platform coverage, Git supply, retention and whether partial reports should satisfy unattended jobs by default. Recommended defaults are per-user installation, seven-day inactive unfinished-state cleanup, normal partial-report success with an optional strict-completeness flag, and local support export without automatic sending.

All G0–G9 checkboxes remain open until implementation and the stated acceptance evidence exist. Planning completion does not complete the older Phase 8/10/12 release or analyzer gates.
