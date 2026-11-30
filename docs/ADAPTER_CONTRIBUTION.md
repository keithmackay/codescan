# Hosted adapter contribution contract

**Contract version:** `1.0`

This contract applies to source-control/repository hosts, pull-request/review systems, issue and backlog trackers, CI services, and other hosted evidence sources. An adapter contributes scoped evidence; it does not decide whether a team is mature or a process is effective.

## Required proposal

Start with a capability proposal before coding. Identify the exact product/edition/API versions and explicit target; the evidence sought and shared metric IDs it can support; authoritative API documentation; endpoint and authentication requirements; minimum permissions; fields requested and deliberately omitted; pagination/rate limits; timeout and response-size limits; missing/deleted/permission-denied behavior; user identity/PII handling; data transfer; and recorded synthetic fixture plan. Note product/edition overlaps (for example, source control and work-item services can be separate APIs and permissions).

## Collection contract

- Opt-in only. Never make a hosted request during the default local scan.
- Require an explicit repository/project/board/site target. Never enumerate an account, organization, or tenant to discover projects implicitly.
- Read-only endpoints only, except query operations that are documented not to mutate data (explain these clearly). Never create comments, labels, issues, approvals, or webhooks.
- Credentials come from environment variables or an approved credential store, never CLI arguments. Request the narrowest practical target and least privilege. Do not log headers/tokens or retain response bodies.
- Bound network time, page count, per-page records, total records, and response size. Validate pagination links to prevent cross-origin credential forwarding.
- Emit only fields required for documented metrics. Avoid issue titles, descriptions, comments, source code, and user identities unless a specific accepted metric requires them. If identity is required, document pseudonymization behavior and keep identity maps separate/encrypted.
- Return a normalized provider/target/status/capability/evidence structure. `completed`, `partial`, `skipped`, and `failed` must be distinguishable. Partial access, rate limits, truncation, unavailable dates, and permission gaps must not become empty success results.
- Sanitize errors. Never serialize tokens, response bodies, private URLs with credentials, request headers, or exception traces.
- Keep hosted artifacts separate from local deterministic scan artifacts. Never upload local scan outputs.

## Evidence mapping

For each normalized field, explain its provider source, transformation, scope/window, and corresponding shared metric (if any). Record whether evidence is direct (API returned the event), inferred (a documented transformation), or unavailable. Missing API data or permission does not prove that a practice is absent. Counts of PRs, reviews, issues, deployments, or work items are activity evidence, not quality or effectiveness scores.

## Tests and fixtures

Use synthetic or sanitized recorded responses only. Cover pagination and hard limits, empty success, malformed/partial pages, rate limit, unauthorized/forbidden, deleted/inaccessible target, unsafe pagination URL, timeout/oversized response, and token/error redaction. Ordinary tests must not use live credentials or network. Assert that only documented fields are serialized.

## Other extension types

- **Dependency ecosystem bundles:** declare manifest/lock formats, ecosystem/package-coordinate mapping, resolved-vs-declared semantics, parser/version, malformed/duplicate handling, license/provenance, and synthetic fixtures. Never invoke package managers or install dependencies from a scanned repository.
- **Analyzer rule bundles:** include stable metric/rule IDs, evidence and status contract, false-positive/unknown cases, language/framework/version coverage, and bounded local execution. Rules must not broaden data collection silently.
- **Renderer bundles:** render only normalized models; do not rescan source or recalculate metrics. Preserve evidence references and limitations, escape project-controlled text, and prove no finding is dropped.
- **Maintainer-only core surfaces:** orchestration, normalized schema migrations, filesystem boundaries, credential management, cryptographic identity handling, and security/privacy defaults require separate maintainer-led review.

## Pull request checklist

- [ ] Capability proposal cites official API/product documentation.
- [ ] Explicit target, least privilege, opt-in and read-only behavior are demonstrated.
- [ ] Endpoint fields map to documented metrics and omit unnecessary data.
- [ ] Limits, pagination validation, errors, partial states, and identity/privacy behavior are documented and tested.
- [ ] Fixtures are synthetic/sanitized; no real tokens, private records, or customer URLs remain.
- [ ] Hosted output remains separate and no response body/token is logged or serialized.
- [ ] Integration docs include setup, permissions, limitations, and evidence provenance.
