# Delivery work evidence and classification implementation plan

Status: implementation authorized 14 December 2026. P36b1's offline local-Git slice is delivered; P36b2 is active. The guided section picker now exposes **all sections**, quarterly delivery work, and issue-tracker evidence. Delivery work is a recommended local-only section; trackers remain opt-in. Phase 6 already supplies current-evidence adapters for Jira Cloud, Azure Boards, YouTrack, GitHub, GitLab, Bitbucket and Azure DevOps repositories. These do not yet satisfy this plan's historical linkage, estimate/actual or effort-unit requirements. P36b2 will extend the existing adapters and add Linear/Zendesk capabilities only after their evidence and access gates pass. This plan implements the [delivery specification](../specs/DELIVERY_WORK_CLASSIFICATION_SPEC.md).

## 1. Delivery approach and dependencies

Extend the existing bounded hosted adapters and local Git collector through new typed interfaces; preserve current `codespyglass integrate`, repository reports and P27 activity semantics. Ship each provider capability only after its own conformance gate. Linkage/classification can be useful while estimate/actual comparison remains explicitly unavailable for a provider.

The analysis core must work over normalized local fixtures without credentials, network or an agent. Reuse guided project profiles, stage/result manifests and report attachment contracts after those contracts are frozen. Standalone delivery validation and analysis need not wait for every guided installer/platform gate; do not fork contact, credential, retry or identity stores.

```mermaid
flowchart LR
    D0["D0: Contracts and methods"] --> D1["D1: Evidence models and validation"]
    D0 --> D2["D2: Canonical Git evidence"]
    D1 --> D3["D3: Provider history and effort adapters"]
    D1 --> D4["D4: Historical reconstruction and accounting"]
    D2 --> D5["D5: Work links and classification"]
    D3 --> D4
    D3 --> D5
    D4 --> D6["D6: Cohorts and quarterly metrics"]
    D5 --> D6
    D6 --> D7["D7: Reports and guided attachment"]
    D7 --> D8["D8: Privacy, scale and contributor acceptance"]
```

Parallel ownership after D0: contracts/validator, Git evidence, and provider research/fixtures. After D1, provider adapters and historical reconstruction can proceed independently against synthetic snapshots. Keep shared schema/transport ownership explicit to avoid incompatible implementations.

## 2. D0 — Freeze method and provider scope

**Approved first-slice defaults (14 December 2026):** use Innovation, KTLO, Maintenance / modernization, and Unknown; include Unknown in every denominator; show twelve completed UTC quarters plus a separately labeled current quarter; record human-reviewed classifications in a versioned, append-only overlay keyed by repository identity and commit OID; never write tags/notes/refs into a target repository; use commit counts without LOC weights. The offline local-Git census and overlay can ship independently. Provider history, issue links, estimate/actual comparisons, and company-wide cross-repository scope stay ungraded until their own evidence gates pass.

- [ ] Approve the four-category definitions, Unknown policy, confidence labels, deterministic rule precedence and append-only override authority.
- [ ] Freeze twelve completed UTC quarters, optional quarter-to-date, fixed `as_of`, local-ref scope, non-merge eligibility and exact-object deduplication. Record the difference from existing repository-commit counts.
- [ ] Freeze estimate baseline/fallback, completion-cohort/reopen policy, actual-effort boundaries, zero/missing semantics and allowable aggregation formulas.
- [~] Freeze versioned evidence contracts. Initial tracker pack schema/model is now `schemas/delivery-tracker-evidence-v1.schema.json` and `src/codespyglass/delivery_evidence.py`; it defines scoped work items, field meaning and native units, effective/recorded history, actual-effort observations, exact commit links, and truthful current-snapshot/partial/unavailable states. The full collection, classifier and quarterly-summary contracts remain open.
- [ ] Set measured request/history/commit/output/time budgets and a checkpoint policy; a bounded partial three-year sample must never appear complete.
- [ ] Confirm endpoint/version/license/retention/authentication capabilities for each initial product. Explicitly resolve the researched Zendesk audit-scope documentation inconsistency through current official clarification or an approved test tenant.
- [ ] Establish reviewed field IDs/context, state mappings, units/calendars, mirror/rollup policies and per-organization mapping ownership; names alone are insufficient.

**Acceptance:** signed-off synthetic examples cover current-only data, old issues active in-window, changed estimates, mixed units, missing logs, overlapping products and a fully reconciled four-category quarter. Unsupported capabilities are represented without fabricated values.

## 3. D1 — Typed evidence, imports and contributor validator

Suggested new modules: `delivery/models.py`, `delivery/capabilities.py`, `delivery/validation.py` and versioned schemas. Final paths are a D0 decision, not existing APIs.

- [~] Add typed evidence records, strict bounds, version migration/rejection and safe decimal/duration serialization. Initial `WorkItemRef`, `FieldDefinition`, `WorkItemEvent`, `EffortObservation`, `WorkLink` and `TrackerEvidencePack` models are implemented with strict shape/time/unit checks, bounded JSON parsing and duplicate-key rejection. Remaining: conformance fixtures, explicit provider capability manifests, migrations, normalization/accounting records and contributor CLI validation.
- [ ] Add a provider capability manifest: product/deployment/API versions, endpoints/read operations, minimum auth, field/effort/link capabilities, pagination, correction/deletion semantics, limits, privacy and source documentation review date.
- [ ] Define optional CSV/JSON import packs with provenance, unit declarations and explicit snapshot-versus-history distinctions. Reject current-only imports masquerading as historical events.
- [~] `codespyglass delivery validate PACK` is implemented as a no-network/no-credential first contributor gate over the versioned normalized pack. Golden fixtures, machine-readable reason codes, cross-provider capability rules and full contributor acceptance remain open; this does not change `codespyglass packs validate`.
- [ ] Publish synthetic golden fixtures, exact expected outputs/reason codes and a contributor checklist before third-party adapters are accepted.

**Acceptance:** validation rejects unknown schema fields where unsafe, invalid periods, unbounded strings, credential fields, duplicate IDs, ambiguous units and false history-complete claims. A conforming current-only pack can pass while truthfully declaring historical estimates unsupported; supported capabilities require their full mandatory fixtures.

## 4. D2 — Canonical bounded Git evidence

Primary touchpoints: `developer_report.py`, existing safe Git execution helpers and new delivery commit normalization. Keep raw existing metrics unchanged.

- [ ] Pin selected refs at capture start; preserve read-only local HEAD default and explicit additional-ref consent. Do not fetch, checkout, inspect arbitrary hooks or enable external diff/textconv.
- [ ] Collect bounded commit IDs/parents/UTC committer time and scoped-change eligibility, with robust traversal through backdated ancestors and malformed/missing-object states.
- [ ] Deduplicate exact object-format/OID identities across repositories/worktrees/clones; retain memberships and disclosure of overlapping product breakouts. Do not heuristically collapse cherry-picks.
- [ ] Implement the specified merge/empty/out-of-scope exclusion counters, separate merge/revert traces and inclusion of eligible tests/docs/infra/binary/rename changes.
- [ ] Reuse P27's recorded AI-coauthor semantics and version metadata. Add bot and changed-artifact traces only from explicit reviewed evidence, with unknowns; no inferred human/AI hours.
- [ ] Reconcile old repository-commit records to unique observed, excluded and eligible delivery commits without changing historical language/year totals.

**Acceptance:** real temporary Git fixtures cover shared histories, nested repos, multiple refs, merges with conflict changes, squash/rebase/cherry-pick, revert, empty commits, unusual timestamps, partial/shallow/capped history and missing Git. Every eligible commit is counted exactly once in the enterprise union.

## 5. D3 — Provider history, links and effort adapters

Primary touchpoints: existing `integrations/` transport/auth/error boundaries; new delivery adapter contracts. Do not pack structured effort into legacy `HostedEvidence.detail` or silently broaden default collection.

| Wave | Adapter work | Provider-specific acceptance |
|---|---|---|
| A | Extend Jira Cloud with field discovery, issue changelogs, work logs and direct linkage evidence. | Page full history/logs; old active issues included; late estimates not backdated; inaccessible/restricted/deleted logs recorded; seconds and point fields distinct. |
| A | Extend Azure Boards with field/process metadata, revisions/updates and relations. | Configured hours/days/unknown units retained; declared Completed Work kept distinct from logs; moves/types/revisions/caps handled; new auth uses Entra-compatible design. |
| A | Extend YouTrack with period fields, activities, work items and available VCS relationships. | Minute durations and work dates preserved; configured period calendar recorded; corrected/deleted/inaccessible events and incomplete history explicit. |
| A | Extend GitHub Issues/PR linkage and optional explicitly mapped Projects fields. | Issue/PR distinction; qualified references; selected-repository permissions; unknown Projects estimate history/actuals remain unsupported. |
| B | Extend GitLab issue/MR time and linkage evidence. | Current seconds/time totals correct; per-entry/history capabilities require pinned endpoint fixtures; no cumulative double counting or uncontrolled rendered-note parsing. |
| B | Add Linear GraphQL adapter. | Schema/IssueHistory proof, pagination/complexity limits, team label IDs/scales, creation-history gaps, archived/private visibility and current-only fallback tested; no invented time logs. |
| B | Add Zendesk Support adapter. | Audit access scope proven; custom field IDs/units approved; archived/shared-account omissions visible; repeated cumulative updates and unchanged last-update fields cannot double count; support time remains separate. |
| C | Publish external tracker/time-source contribution templates and an import adapter. | Same capability/privacy/error fixtures, unit/provenance contract and no credentials/network in contributor validation. New products remain unavailable until accepted. |

- [ ] Resolve linked IDs independent of creation date; collect overlapping activity plus bounded pre-window history needed for reconstruction. Respect explicit cross-project scope rather than expanding silently.
- [ ] Share bounded authenticated transport and typed error categories. Verify configured origins, TLS, pagination/redirect destinations and no credential forwarding; allow explicitly configured intranet trackers without weakening public website controls.
- [ ] Freeze provider cutoffs and collection intervals, checkpoint pagination safely, reconcile updates/deletions and mark non-atomic/incomplete captures truthfully. Access denial or throttling never becomes zero activity.
- [ ] Minimize requested fields: no titles, comments, customers or work-log prose unless required by an explicitly selected local rule; discard permitted transient text after normalization.

**Acceptance:** each declared provider capability passes synthetic replay, pagination, rate-limit/auth denial, oversized/malformed response, inaccessible/deleted item, correction/deletion, current-only, history gap and redaction fixtures. An approved disposable-tenant smoke check is optional release evidence, never a normal CI dependency or permission to use client data.

## 6. D4 — Historical reconstruction and effort accounting

Suggested interfaces: `estimate_as_of(item, field, cutoff, history)` returning typed value/state/provenance; `actual_as_of(item, source, cutoff)` returning method/unit/coverage; names freeze in D0/D1.

- [ ] Reconstruct typed field state only over anchored complete intervals, preserving event ties/order and late-entry ambiguity. Add explicit first-active-transition and first-linked-commit-proxy baselines.
- [ ] Retain baseline, per-commit contextual estimate, final/current estimate and drift separately. Do not multiply issue estimates by commit-link count.
- [ ] Normalize exact duration units; require documented calendars for days/weeks and preserve point/weight scales without hours conversion. Keep explicit zero distinct from unset/removed/inaccessible.
- [ ] Apply stable-ID work-log corrections/deletions; distinguish additive entries from cumulative snapshots and declared totals. Do not mix these sources without reconciliation or claim past actual values from overwritten current entries/deletion IDs without revision evidence.
- [ ] Implement leaf/parent rollup, mirrored-item, shared support/engineering and external time-source accounting boundaries; unresolved duplication is excluded from comparable totals with a reason.
- [ ] Preserve logged versus declared versus support-handling provenance. Keep elapsed cycle time and time-in-state separate; prohibit inferred actual hours from code/activity signals.

**Acceptance:** time-travel fixtures prove that post-start estimates/current labels never leak into historical values; incomplete anchors/history fail closed to unavailable. Units, logs, cumulative corrections, rollups and cross-provider mirrors reconcile exactly.

## 7. D5 — Link graph, deterministic rules and overrides

- [ ] Normalize verified provider links, PR membership, manually approved maps and namespace-qualified metadata candidates with relationship type and validation state.
- [ ] Implement versioned historical field/type/label/initiative mappings; current-only classifications remain visibly retrospective hypotheses outside primary supported counts.
- [ ] Implement deterministic precedence, narrow reviewed metadata rules, consistent multi-link inheritance and Unknown for conflicts, mixed purposes, weak hints and missing evidence.
- [ ] Store append-only manual overrides with reviewer/rationale/scope/time, prior decision and withdrawal. Reclassification produces a new generation; previous evidence remains reproducible.
- [ ] Keep tests/docs/infra, automation, revert and AI traces orthogonal. Do not make `feat`, `fix`, `refactor`, a dependency path or test-only change a universal purpose rule.
- [ ] Expose every matched rule, winning evidence/conflict, temporal basis and confidence; tentative suggestions remain Unknown. No unapproved agent/LLM fallback or category-mix target.

Note (2026-12-18, P37w): the scan report now carries a separately labelled, rule-based *estimated* work mix that does use prefixes, paths and line counts. It is outside D5: it never fills this plan's supported or reviewed decisions, and reviewed overlay labels take precedence over it for their commits. The owner confirmed that product decision on 2026-12-18. Open: whether a `--overlay` path should be honoured by scans.

**Acceptance:** deterministic fixtures yield identical decisions independent of input order; key collisions, cross-project references, multiple PRs, squashes, parents, conflicting links and withdrawn overrides retain exact lineage and never double count a commit.

## 8. D6 — Quarterly shares and estimate/actual cohorts

- [ ] Implement twelve completed half-open UTC quarters and optional separately labeled quarter-to-date from a frozen `as_of`. Fiscal/trailing-day modes, if added, are explicit alternatives.
- [ ] Derive all four category counts and shares from the same deduplicated eligible union; retain Unknown in the primary denominator. Distinguish zero observed activity from incomplete/unavailable collection.
- [ ] Publish linkage/classification/history coverage, Unknown reasons and all exclusion/duplicate counters by quarter and selected scope. Recompute consistently under explicit bot/path/product filters.
- [ ] Implement completed-at-cutoff unique leaf-issue cohorts, assigning each issue once to its latest completion after its last reopen; retain earlier cycles, lifecycle actuals through cutoff and separate open/reopened/cancelled coverage. Calendar-spend totals remain independently named.
- [ ] Compute only unit/accounting-compatible estimate/actual differences and ratios, zero-estimate behavior, pair counts and robust summaries. No points-hours ratios or per-person grades.

**Acceptance:** `Innovation + KTLO + Maintenance + Unknown = eligible` in every quarter/filter; ratio denominators and comparison pair sets reconcile to CSV/JSON. Boundary timestamps, leap years, no activity, missing quarters, late corrections and overlapping product memberships have golden expected results.

## 9. D7 — Reports and guided collection attachment

- [ ] Add versioned delivery JSON/CSV and an offline accessible chart/table with scope/coverage before interpretation; keep existing repository/website child schemas intact.
- [ ] Provide exact counts, same-basis filters, readable evidence and nearby Unknown/comparison exclusion reasons. No-JavaScript output retains complete data.
- [ ] Show historical estimate baseline method, actual-source method, observation cutoff and units beside comparisons; elapsed time cannot appear under an actual-hours heading.
- [ ] Add quarter→commit→work-item/rule drilldowns using pseudonymous IDs; private links/keys/hashes require an explicit local-evidence/export choice.
- [ ] Integrate as an optional guided stage/report attachment and per-project mapping profile once shared contracts are available. Provider failure preserves local code/site results and completed delivery work.
- [ ] Support rerender and reclassification from immutable normalized snapshots without contacting providers again; a refresh creates a new observation generation.

**Acceptance:** HTML, CSV and JSON reconcile exactly across filters; no external requests occur on report opening. Desktop/mobile/keyboard/no-JavaScript and automated accessibility review pass. Unknown is visible and no productivity/innovation quality grade is generated.

## 10. D8 — Privacy, scale and contributor acceptance

- [ ] Verify pseudonym scope, explicit cross-provider identity mapping and separate encrypted decoder behavior; avoid collecting authors/assignees for aggregate-only requests.
- [ ] Test hostile titles/messages/work-log text/URLs and secret-bearing errors against every report, import, cache and diagnostic boundary. Credentials and raw customer/source text never enter default exports.
- [ ] Reconcile three-year synthetic histories beyond normal caps, many-to-many graphs and large revision/work-log sets; benchmark bounded memory/time and checkpoint recovery without silently trimming denominator rows.
- [ ] Publish provider capability pages, field/state/unit mapping examples, reviewable rule/override manifests and the exact local contributor validation command/expected failures.
- [ ] Retain live-provider checks outside deterministic CI; require fresh official documentation review and declared API/deployment compatibility for releases.
- [ ] Document interpretation, missingness/bias, uneven commit sizes, merge/rebase/import effects, incomplete time logging and pseudonymization limits. No allocation of effort from activity counts.

**Acceptance:** all supported capabilities pass the shared validation corpus and provider-specific cases. A new contributor can demonstrate conformance before submission without accounts or credentials. A provider with missing history can ship only its accepted smaller capability profile.

## 11. Required acceptance scenarios

| ID | Scenario | Required result |
|---|---|---|
| W01 | Old issue created before window, active inside it | Included by verified links/activity; bounded baseline history requested separately. |
| W02 | Estimate edited after work start or after commit | Earlier as-of value retained or unavailable; late/current estimate never backfilled. |
| W03 | Partial changelog, creation edits coalesced, timestamp tie | Explicit interval/ordering gap; no invented precise baseline. |
| W04 | Hours, minutes, seconds, days, points, zero/unset | Exact valid conversions; calendar required; no points-hours ratio or implicit one-point default. |
| W05 | Work log corrected/deleted; cumulative field repeats | Stable-ID accounting and cutoff reconciliation; no snapshot/log double count. |
| W06 | Parent rollup, tracker mirror, support escalation | Effort counted once within a declared accounting boundary or excluded as ambiguous. |
| W07 | Multiple issues per commit; one issue per many commits | One commit classification or mixed Unknown; issue effort counted once. |
| W08 | `#123` collisions, inaccessible issue, unrelated URL | Namespace validation and explicit unresolved coverage; no guessed link. |
| W09 | Clone/worktree/fork shared objects; cherry-pick | Exact OID deduplication with memberships; different OIDs retained and caveated. |
| W10 | Merge, squash, revert, empty, tests/docs/binary | Frozen eligibility and independent traces; counts reconcile without inferred effort. |
| W11 | UTC quarter edge, backdated ancestor, leap day | Exact half-open window and robust traversal; optional current quarter separately labeled. |
| W12 | No activity versus shallow/capped/unavailable history | Distinct states; unknown totals never displayed as verified zero. |
| W13 | Historical label changes or conflicting evidence | As-of classification or explicit retrospective hypothesis; no silent historical rewrite. |
| W14 | Rule version, manual override, withdrawal | Deterministic replay, immutable lineage and a new generation. |
| W15 | Closed, reopened, cancelled and open issues | Declared completed-at-cutoff cohort; lifecycle actuals separate from calendar spend. |
| W16 | Missing AI trailer, recorded AI, bot account | Separate truthful trace states; no inferred human-only work/AI-line percentage. |
| W17 | Auth denial, rate limit, archived/private item | Bounded partial result and precise gap; no scope escalation or false zero. |
| W18 | Provider/source changes during collection | Frozen cutoff/capture interval with consistency checks and truthful partial state. |
| W19 | Hostile/raw/secret-bearing payloads and exports | No secret/customer text/identity leakage in default artifacts or support bundle. |
| W20 | Product/filter/rounding and empty denominators | Exact count union; all four categories reconcile; overlaps and rounding disclosed. |
| W21 | Offline reclassification and contributor validation | No network/credentials/agent required; old output contracts remain valid. |

## 12. Rollout and completion policy

Recommended sequence: normalized synthetic/offline preview → Jira/Azure Boards/YouTrack history and GitHub linkage → verified quarterly report → GitLab/Linear/Zendesk accepted capabilities → broader contributor packs. All provider logos and UI choices show their actual accepted subset. Do not hold truthful linkage-only support hostage to unavailable actual-hour data, or imply linkage-only support includes it.

All D0–D8 checkboxes remain open. Estimation accuracy and work-purpose distributions are separate deliverables with separate evidence gates. No runtime code, credentials, client collection, deployment or commit/push is part of this planning change.
