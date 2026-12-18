# Delivery work evidence and quarterly classification specification

Status: proposed future phase, 10 December 2026. This is a specification, not an implemented capability or an authorization to connect customer systems. See the [delivery plan](../plans/DELIVERY_WORK_CLASSIFICATION_PLAN.md). The guided assessment phase remains independently gated.

## 1. Outcome and boundaries

Add two related, independently usable evidence views:

1. Compare historical work-item estimates with recorded actual effort where the provider, permissions, history and units support that comparison.
2. Show the percentage of observed eligible commits associated with Innovation, KTLO, Maintenance / modernization, and Unknown, by quarter over the last three years.

Both views must expose their denominators, coverage, rule versions, provenance and unavailable evidence. A commit percentage is a distribution of recorded activity, not a distribution of engineering hours, spend, business value, capitalization, productivity or realized innovation. No individual productivity grade, target category mix, maturity score or company ranking follows from these measures.

Collection is opt-in, read-only and explicitly scoped to selected repositories, tracker sites, projects/teams and dates. Local repository assessment continues without tracker access. No target scripts, dependencies, tests or builds run. No issue edits, time logging, label changes, webhook installation or other remote mutations are performed. Approved read queries may use POST, including GraphQL and WIQL; HTTP method alone does not determine whether an operation is read-only.

## 2. Existing capability and required additions

| Area | Existing evidence | Required future work |
|---|---|---|
| Tracker adapters | Jira Cloud, Azure Boards and YouTrack collect bounded current issue/work-item ID, state, type where supported, and dates. | Typed field discovery, historical revisions, estimates, work logs, relationships, lifecycle mapping and explicit history completeness. |
| Repository hosts | GitHub/GitLab and other existing repository adapters collect selected PR/review/issue evidence. | Verified commit/PR/issue relationships and provider-specific effort capabilities. GitHub Issues must remain distinct from pull requests and Projects. |
| Local history | Bounded local HEAD history; UTC committer dates; nested repository, pseudonym, path/language and recorded AI-coauthor evidence. | Commit-purpose classification, canonical repository/commit deduplication and exact quarter reconciliation. |
| Presentation | Current repository and hosted output contracts remain separate. | A separately versioned delivery artifact and optional guided-report attachment; no silent reinterpretation of existing counts. |

Source evidence: [integration contracts](../../src/codespyglass/integrations/base.py), [Jira](../../src/codespyglass/integrations/jira.py), [Azure Boards](../../src/codespyglass/integrations/azure_boards.py), [YouTrack](../../src/codespyglass/integrations/youtrack.py), [GitHub](../../src/codespyglass/integrations/github.py), [GitLab](../../src/codespyglass/integrations/gitlab.py), [developer history](../../src/codespyglass/developer_report.py), [history analyzer](../../src/codespyglass/analyzers/git_history.py) and [integration/privacy documentation](../INTEGRATIONS.md).

The current minimal `HostedEvidence.detail` string is not an estimate/history schema. The current created-date filters must not be reused as activity filters: an issue created before the reporting window can receive commits, estimates, work logs or completion during it. Existing developer totals sum repository-commit records and can repeat shared clone/worktree history; the new deduplicated denominator must be separate and reconciled explicitly.

## 3. Provider capability profiles

Each adapter publishes a versioned profile for its exact product/deployment/API version. Report each capability as supported, unsupported, unavailable under current access, partial, or not requested. Distinguish current fields, historical field events, work logs, actual-total fields, commit links and lifecycle events. A provider logo or a successful issue list does not establish historical effort support.

| Provider / initial priority | Planned evidence and unit policy | Important limitations and official evidence |
|---|---|---|
| Jira Cloud / first wave | Discover field IDs/context; read original/remaining estimates and work logs in seconds; page issue changelogs and work logs separately. Story-point custom fields retain their own scale. | Changelog bulk fetch supports selected fields and bounded pagination; permissions include project and issue visibility. Do not assume expanded issue payloads contain complete history/work logs. [Issues/changelogs](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/), [work logs](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-worklogs/). |
| Azure Boards / first wave | Read typed field definitions, full revisions/updates and relations. Original Estimate, Remaining Work and Completed Work retain the declared project/process unit. | Scheduling fields vary by process and can use hours or days; Completed Work is a maintained field, not proof of a timesheet. Revisions are paged; project/type moves can affect reporting-revision scope. [Revision API](https://learn.microsoft.com/en-us/rest/api/azure/devops/wit/revisions?view=azure-devops-rest-7.1), [field/unit guidance](https://learn.microsoft.com/en-us/azure/devops/reference/xml/support-rollup-of-work-and-other-fields?view=azure-devops). |
| YouTrack / first wave | Read custom period fields, issue activities and work items; work-item duration exposes minutes. Preserve configured workday/workweek settings where human-readable periods are used. | Activities provide added/removed values; work dates and record-created/updated times differ. A configured timer/workflow may generate entries; retain that source when known. [Activities](https://www.jetbrains.com/help/youtrack/devportal/resource-api-issues-issueID-activities.html), [work items](https://www.jetbrains.com/help/youtrack/devportal/resource-api-issues-issueID-timeTracking-workItems.html), [time semantics](https://www.jetbrains.com/help/youtrack/devportal/track-spent-time-workflow.html). |
| GitHub Issues / first wave for linkage | Read issues, relevant timeline/label events, PR links and commit associations. A configured Projects number field may be mapped to a declared estimate unit. | Projects number fields are arbitrary numbers; Issues/timelines do not by themselves establish an hours/work-log source or historical Projects values. Unproven capabilities remain unsupported pending fixtures. [Timeline API](https://docs.github.com/en/rest/issues/timeline), [Projects number fields](https://docs.github.com/en/issues/planning-and-tracking-with-projects/understanding-fields/about-text-and-number-fields). |
| GitLab / second wave | Reuse issue/MR transport; time statistics expose estimates and spent totals in seconds. Validate separately the endpoint/version used for per-entry logs and historical estimate changes. | New estimates overwrite current estimates; a current `time_stats` response is not an as-of baseline. Do not parse localized rendered notes as authoritative history without a separately reviewed capability. [Issues time statistics](https://docs.gitlab.com/api/issues/), [time tracking](https://docs.gitlab.com/user/project/time_tracking/). |
| Linear / second wave | GraphQL issue IDs, team-scoped labels, estimates, lifecycle and supported IssueHistory fields; retain configured complexity/point scale. | Prove historical estimate/label field availability and pagination against the pinned schema before claiming reconstruction. Creation-time edits may not appear in activity history. Estimates/started/completed dates are not actual hours; use a separately approved time-source adapter if needed. [GraphQL](https://linear.app/developers/graphql), [issue properties](https://linear.app/docs/issue-property), [creation/history caveat](https://linear.app/docs/creating-issues). |
| Zendesk Support / second wave | Ticket fields/audits, explicit engineering-issue relationships, and configured Time Tracking/custom estimate fields. Confirm field IDs, semantics and seconds before conversion. | Support handling time is distinct from engineering effort and ticket resolution elapsed time. Audit events and cumulative fields can be incomplete across shared accounts; never add cumulative snapshots together. [Ticket audits](https://developer.zendesk.com/api-reference/ticketing/tickets/ticket_audits/), [Time Tracking behavior](https://support.zendesk.com/hc/en-us/articles/4408822487450-Using-the-Time-Tracking-app), [handling versus resolution](https://support.zendesk.com/hc/en-us/articles/7773692416666-Why-is-my-Ticket-handling-time-value-lower-than-the-Full-resolution-time-of-a-ticket). |
| Other products / contributor packs | Common bounded schema and a manifest/import pack can support another explicitly configured tracker or time source. | ServiceNow, Shortcut, Redmine and commercial time add-ons are candidates, not advertised integrations. Jira Data Center, Azure DevOps Server/TFS and Bitbucket deployment/product variants need separate capability and version evidence. |

Research checked against primary documentation on 10 December 2026. Recheck endpoint availability, licensing, scopes and limits at adapter implementation/release; no unlimited quota or three-year retention is assumed. CSV/JSON exports are an alternative input only when their source, export time, unit declarations and available historical interval are recorded. A current-only export cannot recreate missing history.

### Authentication and access

Reuse existing credential isolation; add provider-specific credential handles rather than tokens in CLI arguments, report JSON, rule files or profiles. Request only needed read operations and selected-resource access. A credential can have broader intrinsic privileges than CodeSpyglass uses; disclose unavoidable scope breadth. Never auto-escalate permissions after denial.

- Jira: preserve the existing explicitly configured local API-token option; use a registered OAuth flow for a distributed integration. Required read scopes depend on selected history/work-log endpoints and issue visibility; validate each separately. [Atlassian authentication](https://developer.atlassian.com/cloud/jira/platform/basic-auth-for-rest-apis/).
- Azure DevOps Services: prefer Microsoft Entra authentication for new applications. Existing organization-scoped, short-lived Work Items read PAT support can remain where permitted. Do not build new Azure DevOps OAuth registrations around the deprecated legacy flow. [Entra guidance](https://learn.microsoft.com/en-us/azure/devops/integrate/get-started/authentication/entra?view=azure-devops), [PAT guidance](https://learn.microsoft.com/en-us/azure/devops/organizations/accounts/use-personal-access-tokens-to-authenticate?view=azure-devops).
- YouTrack: a permanent token acts with its user's service permissions; it is not inherently read-only. Validate the least-privilege account/project permissions. [Token permissions](https://www.jetbrains.com/help/youtrack/devportal/Manage-Permanent-Token.html).
- GitHub: use selected-repository App/fine-grained permissions for Issues/PR reads, plus separately authorized Projects access if requested. GitLab: verify the minimum read API scope and role for each endpoint. [GitHub timeline permissions](https://docs.github.com/en/rest/issues/timeline), [GitLab REST authentication](https://docs.gitlab.com/api/rest/authentication/).
- Linear: scoped API key or OAuth read access, team visibility and bounded GraphQL query complexity; no webhook creation/admin scope in this phase. [OAuth](https://linear.app/developers/oauth-2-0-authentication), [rate/complexity limits](https://linear.app/developers/rate-limiting).
- Zendesk: validate actual audit endpoint permissions before promising access. The researched Ticket Audits page's introductory warning requires global OAuth `read`, while generated endpoint sections list narrower scopes; this documentation inconsistency is an implementation gate. Broad read access requires an explicit disclosure and approved account scope, not an automatic retry with broader credentials. [Audit authorization](https://developer.zendesk.com/api-reference/ticketing/tickets/ticket_audits/).

All custom-host requests use the explicitly configured HTTPS origin/deployment path and verified TLS. Authorized intranet trackers need not be public websites. Never send credentials to a different origin through redirects, pagination links or imported URLs. Cap requests, response size, history rows, retries and total time; retain omitted counts and reason categories.

## 4. Provenance and normalized contracts

Define new schemas without changing the current integration result schema silently:

| Record | Minimum fields |
|---|---|
| `DeliveryCollection` | Schema/collector versions, collected interval, reporting cutoff, explicit scope, source snapshot IDs, collection budgets, capability/access states, coverage and omissions. |
| `WorkItemRef` | Provider, tenant/site namespace, immutable item ID, mutable key aliases, project/team, item kind; private source locator. Keys alone are not globally unique. |
| `FieldDefinition` | Provider field ID/context, declared meaning, numeric/period/enum type, unit/scale, effective interval, mapping version and approver where supplied. |
| `WorkItemEvent` | Stable event/revision ID, effective time, recorded/observed time, ordering, field ID, typed before/after values and history completeness bounds. |
| `EffortObservation` | Item, source record ID, estimate/remaining/actual kind, value, original unit, normalized duration if valid, method, work date/start, created/updated times, observed-as-of, corrections/deletions and coverage. |
| `CommitObservation` | Private canonical repository membership/object-format/OID, parents/merge status, UTC committer timestamp, selected-ref snapshot, scoped-change eligibility and orthogonal traces. |
| `WorkLink` | Commit/PR/item endpoints, relationship type, provider/manual/token origin, evidence reference, validation state, observed time, effective time if known and ambiguity. |
| `ClassificationDecision` | Commit, category, rule/mapping versions, temporal basis, matched evidence references, confidence, conflict/Unknown reason, override lineage and decision time. |
| `QuarterSummary` | Half-open UTC period, completeness, count policy, eligible/category counts, percentages, linkage/classification/history coverage and exclusion/duplicate counts. |

Preserve original units and numeric precision. Duration conversion is exact seconds/minutes/hours arithmetic; a workday or workweek requires the applicable documented calendar. Never convert points, T-shirt sizes, arbitrary weight or unspecified numeric effort to hours. Do not pool points across teams/scales or effort sources across accounting boundaries. Explicit zero, missing, removed, inaccessible and unsupported are different states; no provider default may turn unestimated work into one estimated point.

## 5. Historical estimate versus recorded actuals

### Establish the estimate baseline

Default issue comparison baseline: the estimate effective immediately before the first mapped transition into active work. The active-state mapping is explicitly configured per workflow; state names alone do not establish meaning. Retain later reopen cycles separately. If no reliable start transition exists, an explicitly selected fallback may use the earliest verified linked commit's UTC committer timestamp. Label this `first_linked_commit_proxy`, not work start. Missing links/start history leaves the historical baseline unavailable.

Also retain an optional estimate-as-of observation for each linked commit, so reviewers can see what was recorded at that timestamp. These are context rows, not repeated issue estimates to add together. The issue-level comparison uses its one declared baseline. A provider timestamp equal to the cutoff requires reliable provider event ordering; otherwise record temporal ambiguity.

Reconstruct field state from typed, fully paged changes plus a trustworthy initial/snapshot anchor. Events may be replayed forward or reversed from a verified snapshot only across a proven complete interval. Record both effective and collection times. An estimate entered after work started is a late estimate, even if described as “original.” Do not backfill a current or first observed value into earlier dates. Record current/final estimate and estimate drift separately from the historical baseline. A partial, missing, coalesced, deleted or inaccessible changelog cannot produce an unqualified historical value.

Linked issues must be resolved even when created before the requested window. Fetch only the additional pre-window events needed for reconstruction within the approved budget; if exhausted, record that the baseline is unavailable. Later changes to classification, issue type, team, estimate units or field configuration cannot silently rewrite historical facts.

### Establish actual effort

Accept only separately attributed recorded effort: provider work logs, a documented Completed Work/custom actual field, or an approved external timesheet/import source. Label the method as `logged_duration`, `declared_actual_total`, `support_handling_time` or another registered method. A record is evidence of what was recorded, not independently verified labor. Display entry/date coverage and whether the source includes development, QA, support, contractor or other work.

Never infer actual hours from LOC, commit counts, gaps between commits, ticket age, time in status, PR lead time, AI attribution, estimation points or developer activity rates. Elapsed cycle/lead time may appear only as a separately named calendar-time metric. Zendesk support time must not be combined with engineering time unless an explicit accounting-boundary mapping proves that the same effort is not duplicated.

Deduplicate work logs by provider/tenant/stable record ID; apply updates, removals and corrections as of the collection cutoff. A current entry edited after a requested historical cutoff cannot establish its earlier value unless revision evidence exists; a deletion ID alone cannot recover the deleted duration. Mark that historical actual unavailable/partial rather than backdating the current value. A cumulative total is a snapshot, never an additive event. Do not add cumulative totals to their underlying entries. Negative corrections are allowed only under the source contract and must reconcile to a valid total; unexplained negative totals are invalid. Parent rollups and child records, mirrored trackers, linked support/engineering tickets and repeated commit links cannot duplicate an issue estimate or actual. Default to leaf work items with explicit rollup/mirror exclusions; ambiguous shared accounting is shown separately.

### Comparison and cohort

Default comparison cohort: unique leaf issues that remain completed at the fixed reporting cutoff, each assigned to the quarter of its latest qualifying completion transition after its last reopen. An issue appears in at most one completion quarter; retain earlier completion/reopen cycles as separate context. Report cancellation, reopening and missing/partial actuals separately; do not discard them without coverage counts. Use lifecycle actual effort through that cutoff for the completed cohort, including earlier-quarter work, and label it accordingly. A separate calendar-spend view may bucket dated work logs by work date; its denominator must never be confused with completion-cohort totals.

For comparable duration records show baseline estimate `E`, recorded actual `A`, difference `A − E`, and `A / E` only when `E > 0`. Explicit zero estimates remain visible with ratio unavailable. Aggregate only a common declared effort boundary/unit: count, sums of comparable `E`/`A`, ratio of sums, median item ratio, and spread when sample size permits. Report the exact valid-pair count and exclusion reasons; never average unlike ratios or replace missing values with zero. A “within tolerance” rate requires a frozen user-visible tolerance, not a hidden success threshold.

Retain point estimates with recorded duration as separate fields for exploration; no accuracy ratio compares points with hours. Comparison outputs have no red/green individual rating and cannot establish whether estimates, scope, time logging or execution caused a variance.

## 6. Commit-to-work linking and classification

### Link evidence

Prefer verified provider commit/PR/work-item relationships and explicit reviewed mapping files. Explicit issue URLs/keys in bounded commit metadata may become candidates only within configured namespaces and after resolving the target item. An unqualified `#123`, similar title, matching person or nearby date is not a verified link. Parse only allowed metadata, treat it as untrusted text and never execute links/configuration.

A PR can link multiple items and contain multiple commits; a squash can represent multiple original commits. Store the graph and relationship type (`implements`, `fixes`, `related`, `support_escalation`, etc.). Merely related/support links do not automatically inherit work purpose. Key collisions, inaccessible/deleted items, external projects and unresolved candidates remain explicit. Linking an issue to ten commits counts ten eligible commits once each, and the issue effort once in the issue cohort.

### Taxonomy

| Category | Required meaning | Examples requiring contextual evidence |
|---|---|---|
| Innovation | Intentional new or materially expanded product/customer capability. | A mapped new product initiative or feature outcome. A `feat:` prefix alone is a candidate signal. |
| KTLO | Keep the lights on: restore or sustain current service/capability. | Incident response, corrective defects, urgent security fixes, routine operational upkeep. “Bug” alone may be ambiguous without the approved type mapping. |
| Maintenance / modernization | Planned internal improvement to maintainability, architecture or platform longevity. | Refactoring, platform/runtime migration, technical-debt removal and planned dependency modernization. A dependency update can instead be KTLO depending on its purpose. |
| Unknown | Insufficient, inaccessible, conflicting or genuinely mixed-purpose evidence. | Unlinked commits, missing historical labels, conflicting work items or an unreviewed classification rule. |

The user approved this four-category taxonomy and quarterly view for the offline first slice on 14 December 2026. The definitions are defaults, not assertions about every organization's label vocabulary; organization-specific tracker mappings still require review before provider implementation. Tests, documentation, infrastructure and AI use are orthogonal traces, not extra work-purpose categories. Tests supporting an evidenced feature may inherit its purpose; test-only activity without reliable purpose evidence remains Unknown.

### Deterministic decision policy

1. Apply an explicit commit-level manual override, if present, with reviewer, rationale, effective scope/time and immutable prior-decision reference.
2. Resolve the purpose of verified implementing work items using reviewed controlled-field/type/label/initiative mappings. Prefer historical state as of each commit's timestamp. A current-only label may be shown as a retrospective hypothesis, not silently substituted for a historical label.
3. Inherit a parent/initiative purpose only through explicitly allowed relationships and versioned rules. Child-specific conflicting evidence produces Unknown unless a reviewed override resolves it.
4. An independently reviewed deterministic metadata/path rule may classify only the narrow cases its conformance fixtures establish. Generic keywords, filenames, Conventional Commit prefixes and issue titles are weak hints by default; display them as review candidates rather than forcing a category.
5. If verified implementing links yield one consistent purpose, classify the commit once. Conflicting purposes produce Unknown with reason `mixed_purpose`; weak/unverified links cannot override stronger evidence. No hidden tie-break, random/LLM fallback or target category quota is allowed.

Every decision records all matched rules, the winning rule or conflict, mapping and taxonomy versions, evidence IDs, temporal basis and a confidence enum: `reviewed` (explicit human decision), `supported` (validated deterministic evidence), `tentative` (candidate only), or `unknown`. These are evidence-strength labels, not calibrated probabilities. Tentative decisions remain in Unknown in the primary chart until approved. Manual overrides are append-only revisions, can be withdrawn, and regenerate a new report generation without overwriting old evidence. A batch issue mapping cannot invisibly erase stronger commit-level overrides.

**Separate estimate (added 2026-12-18, confirmed by the owner).** The scan report's executive brief includes an *estimated* work mix (Innovation, KTLO, Maintenance, Tests, Docs, Chores & tooling, Unclassified) inferred from commit conventions, subject words, file kinds and line counts. It is labelled Inferred, kept out of this specification's primary chart and decision policy, and never treated as `supported` or `reviewed` evidence or as a review candidate. It reuses this taxonomy's names for the three shared meanings and lets reviewed overlay labels replace its own inference for those commits; nothing flows the other way. See [DELIVERY_WORK_CLASSIFICATION.md](../DELIVERY_WORK_CLASSIFICATION.md#relation-to-the-estimated-work-mix-in-reporthtml).

Classification can run offline over approved normalized inputs. An optional future agent can propose review candidates in a separate artifact; it cannot change primary decisions or send private text externally without a separate explicit authorization. No such agent is required by this phase.

## 7. Quarterly metric and count policy

Default period: the twelve completed calendar quarters immediately before the quarter containing the fixed report `as_of` timestamp, using UTC half-open intervals `[start, end)`. As of 10 December 2026 this means 1 October 2023 through 1 October 2026: 2023 Q4–2026 Q3. Offer the current quarter separately as “Quarter to date,” ending at `as_of`. A trailing 36-month day window is an alternative explicit mode, not the same period; fiscal-quarter mode requires its own recorded calendar and labels.

Pin selected local refs to object IDs at collection start. Default to local HEAD ancestry only, with no fetch/checkout or automatic all-branch enumeration. Additional refs require explicit scope. Use UTC committer time consistently for commit quarter assignment; keep author time separate if collected and disclose clock/rebase/import effects. Traverse without prematurely stopping at a backdated ancestor. Shallow clones, caps, missing objects, excluded repos, invalid dates and inaccessible host history make the observed coverage partial; three years of requested scope is not three years of proven complete history.

Primary eligibility policy, frozen and displayed with each report:

- Count unique non-merge commits with at least one changed path inside the selected scope, including tests, documentation, infrastructure, binary changes and renames. Exclude pure merge commits and empty/no-in-scope-change commits from this denominator; disclose them in separate counters. A merge with conflict-resolution work is still a merge under this default, and its omission is visible. No assertion that these commits represent equal effort follows.
- Deduplicate exact `(Git object format, commit OID)` objects across selected repositories/worktrees/clones and retain all memberships. Different object IDs from cherry-picks/rebases are not collapsed by heuristic patch similarity. Cross-product membership can make product breakouts overlap; enterprise totals use the unique union, and the report warns against summing overlapping breakouts.
- Count a revert as its own observed commit; never subtract the original commit. Retain revert/target links and partial-revert uncertainty separately. Its work purpose needs evidence and is not automatically the reverted feature's purpose.
- Retain bot/automation identity evidence, test-only/doc-only/infra-only touches, recognized AI-coauthor metadata and unknown metadata as separate traces. Default totals include eligible bot and AI-attributed commits; any explicit exclusion recomputes every denominator and remains visible. Do not infer human-only work from missing AI trailers.
- Apply one versioned path/exclusion policy across all quarters. Do not use LOC or number of touched files as weights in the primary commit-share chart. Optional line-change or issue/effort views have separate names and denominators.

For quarter `q`, let `Nq` be the deduplicated observed eligible commit count. Each commit belongs to exactly one primary category, including Unknown. `category_share = 100 × category_count / Nq`; the four integer category counts must sum exactly to `Nq`. Preserve exact counts and adequate numeric precision; any displayed rounding residual is disclosed, not reassigned to a category. When `Nq = 0`, shares are unavailable, not zero. Distinguish verified zero eligible activity from an unavailable/partial collection. No straight-line interpolation fills missing quarters.

Always display linkage coverage (eligible commits with at least one verified implementing link / `Nq`), supported-or-reviewed classification coverage ((Innovation + KTLO + Maintenance) / `Nq`), Unknown reasons and historical-field completeness. A commit can have multiple verified links while counting once in linkage coverage. Do not calculate the primary chart only over classified commits. An explicitly named “among classified” secondary view may exist but must retain the all-observed view and coverage beside it.

AI trace values should reuse current recorded metadata semantics (`ai_coauthored`, `no_ai_coauthor_recorded`, `unknown`) with their classifier version; they are not a model of generated-line share or proof of attribution authenticity. Existing P27 language/year totals and existing repository-commit totals remain unchanged; show reconciliation bridges to the new eligible/deduplicated counts.

## 8. Reports, privacy and reproducibility

Proposed outputs: `delivery.json`, offline `delivery.html`, quarter-count CSV and comparable-issue CSV, plus an optional link from a guided assessment collection. Freeze exact filenames/schema in the implementation contract. The default report leads with period/scope/coverage, the four-category quarterly chart and readable table, then estimate/actual cohorts and gaps. Per-repository/product/provider filters recompute counts from the same normalized records. Keyboard, narrow-screen, no-JavaScript and complete CSV/JSON access are acceptance requirements; colors alone cannot distinguish categories or unknowns.

Offer a drilldown from a quarter to pseudonymous commit/work-item evidence, rule explanations and comparison exclusions. Keep raw names/emails, titles/descriptions/comments, raw commit messages/trailers, work-log text, customer content and raw API payloads out of shareable reports by default. Parse permitted text locally and ephemerally for approved linking/rules, with bounded input and no source snippets retained. External tracker links, real item keys, commit hashes and private project names are optional local evidence details with an explicit disclosure before export. They can identify confidential work even without personal names.

Pseudonyms are namespace-scoped, deterministic only within the selected report/approved seed scope, and explicitly mapped across providers only by the user. Similar names or email guesses do not merge accounts. Aggregate measures do not require authors/assignees; minimize identity collection. Use the existing separate encrypted decoder pattern only when identity detail is requested. Keep credentials and decoder keys separate; pseudonymization is not anonymity.

Save normalized source snapshots, historical coverage bounds, capture intervals, fixed cutoff, rules/overrides, provider profile versions and artifact digests in validated private local state. Preserve observed-as-of and late corrections; later refresh/reclassification creates a new generation. Source or API changes during capture must be detected or described as a non-atomic interval; never claim an atomic historical snapshot without provider evidence. Support bundles use the guided strict allowlist and must not include delivery IDs, titles, target URLs, event payloads, work logs or rule text copied from the target by default. No benchmark publication, upload or remote issue creation is implied.

## 9. Acceptance and unresolved decisions

Required acceptance includes unit-safe historical reconstruction, three-year/quarter boundaries, exact count reconciliation, ambiguous/old/mirrored issues, partial access, pagination/rate limits, source changes, override lineage and privacy fixtures. The [delivery plan](../plans/DELIVERY_WORK_CLASSIFICATION_PLAN.md) defines independently testable gates and contributor validation.

Decisions to freeze before runtime implementation: taxonomy wording and each organization's mapping authority; initial provider/deployment versions; stable schemas and conservative collection budgets; default ref/merge/bot/exclusion policy; field/calendar and support-versus-engineering boundaries; completed-cohort/reopen policy; provider licensing/retention; and permitted private evidence export. Recommended defaults are those specified above. All runtime work remains open.
