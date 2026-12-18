# ADR 0001 — Guided distribution defaults and release trust

Accepted for implementation on 10 December 2026 under the authorized recommended defaults. This records engineering defaults, not release acceptance or permission to publish artifacts. P34 G1/G2/G9 remain independently gated.

## Scope and support

The initial guided profiles are static repository assessment and public unauthenticated website checks. Existing built-in parser dependencies remain in the core package initially; selecting optional tools or browsers is lazy and does not depend on splitting those dependencies. Target builds/tests, dependency installation, authenticated journeys, containers and automatic diagnostic sending are outside this delivery.

Candidate full-workflow platforms are Windows x64, macOS Apple Silicon/Intel and glibc Linux x64. Every component/platform/profile is `candidate`, `verified` or `unsupported` in a release manifest. Candidates are not advertised as supported. Promotion requires actual clean-machine release evidence; the existing P24 uv/Python/native checks do not establish standalone-browser support. ARM Windows, ARM Linux and musl remain separate unaccepted combinations. Exact OS releases and browser library requirements are G9 evidence, not guessed from architecture.

History uses an explicitly verified installed Git where available. Managed Git is advertised only after its supply, license, platform and integrity review. Missing Git produces a history gap and cannot block static source inventory. No arbitrary Git executable is fetched to hide that gap.

## Distribution and trust

Release plumbing targets `keithmackay/codespyglass` GitHub Releases. This decision does not create a release, upload an artifact or establish publisher ownership. Windows production downloads require publisher signing and timestamping; the signing identity/credentials are an external production-release prerequisite. No development certificate or private production release key is created by this work.

Initial launchers are version-specific and pin the exact SHA-256 of their manifest bytes. They obtain artifacts only from the reviewed origins and verify expected size/digest before extraction or execution. The first script's trust comes from the documented initial HTTPS/publisher/IT distribution boundary, not a checksum downloaded beside an untrusted script. A native Windows bootstrap is the recommended self-extracting technology; the G0 spike and actual signed downloaded-file acceptance remain open. Existing source-tree wrappers remain compatible.

After initial installation, updates require a signed envelope verified using an already trusted Ed25519 public release key. The signed message is the bytes `codescan-release-manifest-v1` (kept from the product's former name, CodeScan, so existing signatures stay valid) followed by NUL and the canonical manifest: ASCII JSON, sorted keys, compact separators, no nonfinite values or duplicate keys. Metadata cannot install its own trusted key. Key rotation/revocation requires an authenticated trust-root transition and production operational policy; the primitives do not claim that lifecycle is already implemented.

New network metadata must be unexpired, not implausibly future-dated, and at or above the trusted monotonic sequence. A development manifest is rejected by production defaults. Previously verified local installations may keep operating offline after metadata expiry. An explicitly approved compatible, non-revoked local rollback is distinct from accepting replayed network metadata; only trusted local receipts can authorize the cached/rollback verification purpose. Callers must not select that purpose for fresh network input.

## Contracts and implementation boundary

`schemas/component-spec-v1.schema.json`, `release-manifest-v1.schema.json` and `signed-release-manifest-v1.schema.json` define the public 1.0 records. `codespyglass.release` provides strict typed parsing, canonical serialization, initial digest verification and signed-update verification. Schema validity is not proof of source authenticity, platform acceptance or license approval.

Stable component IDs are `core`, `uv`, `python`, `node`, `website-tools`, `chromium`, `git`, `osv`, `gitleaks`, `scc`, `ruff`, `bandit`, and `hadolint`. A spec contains a platform-specific immutable HTTPS artifact, expected SHA-256 and size, safe relative entrypoint, license, dependency IDs, network mode and a known readiness-probe ID. Manifests never supply arbitrary shell commands. The actual runner dispatches reviewed probe IDs. The core/runtime pins start from uv 0.13.10 and Python 3.12.12.

The development example is deliberately non-runnable: placeholder public source identifiers/artifact digests are synthetic, platform support is candidate, and no signatures are included. Production loading rejects it even if its local bytes are pinned correctly. Its URL is an intended repository release shape, not a claim that an asset exists.

## Storage and user defaults

Install and activate application releases per user, separate from component caches, project profiles, contact settings, unfinished sessions and completed reports. Use release identity rather than launcher/source-directory location for environment identity. Preserve the existing P33 contact store and its confirmation/replacement semantics. Future managed Node/npm must use absolute CodeSpyglass-owned paths, including across the POSIX launcher's sanitized PATH.

Use seven days as the offered inactive checkpoint/draft retention default, exclude active locked sessions, and retain completed reports/contact settings until the user deletes them. Partial published assessments normally exit zero; failed required/strict-completeness work exits one, invalid input two, cancellation 130. The collection completion manifest remains authoritative about gaps. Recovery only touches verified CodeSpyglass-owned state; it never repairs source projects, disables TLS/browser/OS security or changes cloud accounts/billing.

## Open production acceptance

Signed Windows self-extraction and macOS/Linux bootstrap verifier spikes, signing ownership/key lifecycle, exact OS/browser support, managed Node/Git supply, complete artifact inventories, transactional activation/rollback, measured core/runtime footprint and clean-machine G9 QA remain acceptance work. A locally built development payload and passing contract tests cannot close these gates.
