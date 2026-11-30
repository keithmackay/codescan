# Project review and discussion backlog — 2026-11-29

The project has working local reports, hosted read-only adapters, pseudonymous developer activity, optional dependency/license lookups and attributed agent commentary. Feature breadth is ahead of release/platform validation; open phase gates remain open. This review preserves the pre-existing working tree and prioritizes the authorized six-language expansion and contributor standards.

## Delivered

- Six language packs separated by language/metric family, packaged manifests, parser provenance, shared callable definitions, explicit unsupported capabilities and exact cross-language fixtures.
- Per-file/function JSON values, HTML/Markdown coverage summaries, and unknown measurements for invalid/binary/oversized source. New-language findings remain separate from historical Python-only assessments.
- Offline contributor validation, JSON Schema, negative validator tests, contribution task list and CI gate. Fixture/project source is never executed; contributor implementation modules run like pytest.
- CLI checks for empty encryption seeds and invalid profiles before scan work; corrected license-transfer notice; stale tests aligned with explicit scan profiles while retaining full defaults.
- Hidden-source scope aligned for legacy Python source analyzers; ordinary symlink/escape/special-file rejection and bounded reads for new packs; sanitized parser/implementation failures.
- Ecosystem-aware database mappings, including EF Core providers, npm/Maven/Composer identities and corrected Python imports. Generic ORM evidence stays engine-unknown; no configuration values are read.
- deps.dev fallback now keeps blank license identifiers partial and verifies returned package/version identity before attribution. Existing strict typing/test/lint drift repaired with regression checks.

## Updates for discussion

| Priority | Proposal | Evidence / reason | Suggested acceptance |
|---|---|---|---|
| High | Decide public/inbound contribution licensing | Package still declares `Proprietary`; external contributor workflow does not settle repository or inbound rights. No license was changed. | Maintainer-selected LICENSE/NOTICE and contribution policy; grammar/dependency distribution review. |
| High | Complete supported-platform/release gates | Phases 1/2/8 remain open. Local checks cannot establish Linux/Windows installs or grammar-wheel support on rolling Python versions. | Green CI matrix, wheel/sdist clean installs and documented release/platform policy. |
| High | Enforce aggregate resource limits and parser workers | Per-file parser cap/deadline does not bound total scan memory/time. Python parsing has no hard deadline; inventory reads/splits whole files even above the parser cap. | Worker-enforced limits, cancellation, streaming inventory with exact line semantics, adversarial scale fixtures. |
| High | Finish current-report accessibility/privacy review | Phase 11 retains regenerated-report axe/manual screen-reader work. Pattern scans cannot prove absence of sensitive names/secrets. | Current artifact browser/axe checks, manual assistive-tech review and broader artifact privacy fixtures. |
| Medium | Reuse one discovery/read/parse snapshot | New packs reuse inventory scope and parse once per file; older analyzers rediscover/re-read, and Python is separately parsed for legacy complexity/security and packs. Files can change between reads. | Benchmark read counts/time; immutable scoped snapshot/fingerprints; preserve historical definitions or explicitly version migrations. |
| Medium | Define hidden-artifact scope for every analyzer | Legacy repository/tests/docs/observability/data analyzers still discover hidden inputs independently; `.github` intentionally matters, but some evidence can be outside inventory. | Document intentional artifact scope, unify discovery options and test all denominators; keep config evidence distinct from source coverage. |
| Medium | Add metric-family failure isolation | A pack failure conservatively makes both complexity/security unavailable, even if one family could survive. | Independent family status/coverage and injected-failure regressions under a versioned output contract. |
| Medium | Strengthen semantic reference corpus | Mandatory fixture kinds are a baseline. Syntax profile excludes guards/comprehensions/pattern alternatives; callable spans/declarations differ by grammar and are not CFG metrics. | Independent cases for precedence, grouped cases, async/generators, declarations and licensed real-world samples; matching-profile external comparisons. |
| Medium | Publish grammar refresh/provenance policy | Exact pins preserve measurements but need deliberate security/license/platform maintenance. | Periodic reviewed upgrades, fixture diffs, provenance/notices and compatibility notes; no scan-time downloads. |
| Medium | Extend observability/data/framework packs | Six-language complexity/security does not make Python/SQL-focused data or Python call-site observability language-complete. | Separate metric proposals with positive/negative/unknown fixtures, coverage and no operational/architecture claims from dependency presence. |
| Medium | Decide hostile-filesystem threat model | Ordinary stale symlinks/escapes are checked; concurrent parent replacement can race portable path checks. Scanner is not an OS sandbox. | Stable-checkout requirement or descriptor-relative/snapshot isolation with POSIX/Windows tests. |
| Medium | Publish report bundles coherently | `_atomic_write_artifacts` replaces individual files atomically; a later replace failure can leave mixed scan generations. | Generation directory plus atomically published manifest/pointer, with interruption/failure fixtures. |
| Lower | Bound report size and add comparable snapshots | Existing large-target Markdown exceeded 2 MiB; per-callable JSON adds detail/size. | Measured output budgets, explicit detail profiles/truncation and comparisons only across matching metric/parser/scope versions. |

These are discussion items, not completed plan tasks. Wider language/framework, platform, accessibility, advisory-cache/latest-release and optional-tool work remains open. A validation pass is an engineering contract check, not security, quality or licensing certification.

## Verification evidence

On 2026-11-29, the local macOS/Python 3.15 checks passed: **366 pytest tests**, Ruff lint, Ruff format (157 files), strict mypy (71 source files), and all six packs / **30 conformance fixtures**. The wheel builds with all six manifests. A clean virtual environment installed the wheel and ran the installed CLI, explicit-checkout conformance gate and an offline six-language scan from outside the repository. `git diff --check` passed. Linux/Windows CI and release/accessibility acceptance remain open. Codex account usage remained above the requested pause threshold throughout (last check: 97% remaining).

## Roadmap follow-through — 2026-11-30

The capability-profile/failure-state proposal is now partly delivered through contract 2.0: declarations distinguish supported/unsupported/N/A and runtime metrics distinguish unavailable/partial/completed values. SQL/infrastructure metrics have separate profiles and denominator/aggregation rules. All ten recommended language families and seven static infrastructure packs are registered; thirteen SQL dialects are tested. Full metric-family crash isolation, worker resource limits and broader semantic analysis remain open. HANA/Sybase and full SQL procedural-body analysis are explicit gaps. See [current coverage](ENTERPRISE_PACK_ROADMAP.md) and the phase ledger for verification evidence and remaining work.
