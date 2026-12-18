# Guided development payloads and bootstrap prototypes

This is the local P35/G0–G2 implementation path. It does not create a signed Windows executable, publish a release or establish whole-platform acceptance. Existing `CodeSpyglass.cmd`, `CodeSpyglass.command` and `codespyglass.sh` source launchers remain unchanged.

## Build locally

From an installed trusted development checkout:

```shell
python install/release_build.py --source /path/to/codespyglass --output /outside/source/development-build --release-id 0.1.0-dev.20261210 --source-revision FULL_REVIEWED_GIT_REVISION
```

The destination must not exist and must be outside the source. The source revision records provenance; the actual captured source has its own digest because development worktrees can contain changes. The builder reads allowlisted CodeSpyglass runtime/source directories and root packaging files, including `AGENT_GUIDE.md`, `AGENTS.md`, `CLAUDE.md` and the specific documents the guide links to (`RELEASE_GUIDE_FILES` in `src/codespyglass/release_artifacts.py`, so an agent working from an unzipped release has no dead links; other `docs/` content is not shipped), excludes hidden files, bytecode, downloaded Node packages, browser captures and private report/reference directories, and rejects links. It does not execute a project build, install dependencies, sign, upload, publish or create a release key.

Outputs are a deterministic source payload ZIP, canonical `release-manifest.json`, `build-inventory.json`, a small `.sh` launcher and a PowerShell `.ps1` launcher. Repeated builds from matching bytes and creation time produce the same payload/manifest bytes. File/archive byte sizes are measured; complete locked dependency download/cache sizes remain explicitly `not_measured` until G1's platform measurement gate is run. Do not describe the payload ZIP alone as the full installed footprint.

The scripts contain immutable release/asset pins and their stdlib-only loader, not a copy of the repository. They first obtain/reuse the pinned uv runtime and Python 3.12.12, then verify and activate the application payload independently of the working directory. The runtime pin source is `install/uv-pins.tsv`. Production channels reject development metadata; this local builder can create only explicitly labelled development scripts. Their intended GitHub URLs are not an assertion that any asset has been published.

## Verification and cache behavior

`codespyglass.release` validates strict release/component records, the initial pinned digest and Ed25519 update signatures from already trusted keys. The [ADR](decisions/ADR-0001-GUIDED-RELEASES.md) defines initial trust, candidate platforms, component IDs and freshness/rollback boundaries. JSON Schema files are in `schemas/`; structural validity is not signature authentication or platform acceptance.

The embedded `release_loader.py` needs only isolated Python's standard library. It uses a real `fcntl`/`msvcrt` installation lock, verifies pinned manifest/ZIP bytes, rejects archive escapes/collisions/symlinks/platform-reserved paths and enforces file/byte limits. It writes a private receipt and atomically renames a newly staged application directory. The receipt means **payload_verified**, not that every dependency or assessment check has completed. Existing source bootstrap prepares the managed Python dependency environment next.

Application versions are under `<launcher-cache>/applications/<release-id>`, or an explicit absolute `CODESPYGLASS_APPLICATION_DIR`. Runtime and package caches remain separate. Moving the tiny launcher does not change application identity. Verified cached payload files can be reused offline; changed owned payloads are quarantined and repaired from the same verified release. Unknown directories are preserved. A lock file left after process exit is harmless: actual OS-lock ownership, rather than its age, controls concurrency.

The generated POSIX cached path is integration-tested after relocating the launcher and deleting the source/release-download folder, from a different Unicode/spaces working directory. Fixtures use an authored trusted-runtime cache and inert payload; this proves coordination and scope, not an official cold network download or production support. The stdlib helper also runs under `python -I` without importing CodeSpyglass/site packages. Windows lock/type paths are checked, but signed downloaded-file and clean-machine Windows acceptance remain separate.

## Remaining acceptance gates

- Native Windows self-extracting technology/spike, real publisher signing/timestamping and execution-policy/MOTW acceptance. The prototype PowerShell script never requests `ExecutionPolicy Bypass`, disables a security control or elevates.
- Approved production signing identity/key lifecycle, authenticated rotation/revocation, signed-channel publication, update UI and compatible user-approved rollback. The existing verification primitives do not claim that lifecycle is complete.
- Readiness/health checks and transactional activation of the complete application/dependency combination, rather than payload verification alone; durable early-failure diagnostics beyond the fixed copyable support-code/next-step summary now emitted by the prototype launchers.
- Exact clean-machine OS/browser/runtime and enterprise-proxy/CA acceptance; managed Node/Git profiles and Linux browser library policy. No compatible component is guessed or installed from an arbitrary latest URL.
- A production wheel/runtime bundle, complete licenses/notices, cross-platform total download/cache footprint and reproducible signed-release evidence. The present source payload is a development building block.

G0's Windows/publisher feasibility decision and full G1/G2/G9 acceptance stay visibly open until those artifacts and tests exist. No production release was published by this work.
