# Managed setup verification — 2026-12-02

The delivered flow is: extract CodeSpyglass, open the platform launcher, choose the
code folder, select matching extra checks, and read the automatically opened
report. The [end-user guide](GETTING_STARTED.md) covers installation, updates,
removal, offline reuse and troubleshooting.

## Verification evidence

- Source revision: `fe49fbccc4ce1f28973d41fc48ddcd6e546d123a`.
- Final cross-platform run: [CI 47002930953](https://github.com/keithmackay/codespyglass/actions/runs/47002930953).
  All five jobs passed. Windows/macOS use Python 3.12; Ubuntu also exercises Python 3.11 and latest.
  Managed launchers install Python 3.12.12 independently of the CI interpreter.
- Each common operating system exercises first launch, cached offline relaunch,
  preparation of OSV/Gitleaks/scc/Ruff/Bandit/Hadolint and a five-tool static scan
  from another working directory. Unicode/spaces paths are exercised; separate
  snapshot and real-host checks verify unchanged target files.
- Local checks: 1,526 passing tests, three Windows-only skips, Ruff/format,
  strict native and Windows-targeted mypy, and 23 packs / 134 conformance fixtures.
- A real source ZIP extracted into a Unicode/spaces application path starts from
  another working directory without Git metadata. Its offline synthetic scan
  completes all five static tools and leaves target bytes unchanged.
- Managed online acceptance uses only public `requests==2.31.0`: six direct
  advisory matches and Apache-2.0 registry metadata are returned. The HTTP license
  fallback preserves the original declaration and excludes ranges, wildcards,
  URLs, arbitrary equality and non-registry selectors.

The Ainstein supplemental bundle is saved outside the repository at
`../codespyglass-output/ainstein-2026-12-02-extra-checks/`. Its original source,
priorities, developer history and CSV are preserved. Dated supplemental evidence
contains nine redacted Gitleaks candidates, five scc measurements and a completed
Hadolint check with no findings; unmatched Python tools remain explicitly skipped.
Binary exclusions and resource omissions stay separate. Complete embedded JSON
matches the saved evidence; expanded desktop/mobile views have no axe violations
or horizontal overflow. Extra-tool details follow graded Analysis.

## Remaining limits and updates for discussion

- **Simpler distribution:** signed Windows/macOS installers could remove the ZIP
  and downloaded-script friction while preserving the same wizard and CLI.
- **More optional profiles:** review safe JavaScript/TypeScript, Java, C# and IaC
  tools using the same pins, managed configuration, privacy and adapter gates.
  Build/test/plugin execution needs a separate isolated execution profile.
- **Dependency-resolution coverage:** OSV 2.7.1 can return direct advisory JSON
  while reporting transitive-resolution failure only in stderr. No structured
  completeness field was present in the observed response. The HTTP license
  fallback recovers known coordinates, not missing graphs. Track a supported
  structured diagnostic contract before claiming complete transitive coverage.
- **Release acceptance:** container isolation, broader architectures, public
  contribution licensing/third-party notices, signed artifacts and manual
  screen-reader/privacy review remain open in the implementation plan.

Native snapshots are not an OS sandbox. Upstream measurements and severities
remain attributable evidence and do not silently change CodeSpyglass's metric grades.
