# Containerized analyzer bundles

## Direction

CodeSpyglass may orchestrate separately maintained open-source analyzers in pinned OCI containers. A user can ask a coding agent to check for Docker or Podman, prepare the selected tool bundle, run the scan, and consolidate the outputs into CodeSpyglass's report. The agent is an operator for setup and execution; the analyzer results remain attributable to their upstream tools and are not treated as CodeSpyglass-validated facts automatically.

Containers should expand analysis where they add distinct evidence. They should not become a requirement for the existing local scan, silently download `latest`, or make the default scan's data-transfer and execution behavior unclear. The design preserves today's local analyzers, online OSV/deps.dev lookups, and developer tracking defaults.

## Proposed user experience

Keep a native-only baseline that works without a container runtime. Add explicit tool-bundle commands and profiles:

```text
codespyglass tools preflight --format json  # available now; read-only runtime check
codespyglass tools list --format text       # available now; lists metadata only
codespyglass tools recommend PATH --format json  # available now; local-only, non-runnable plan
codespyglass tools prepare --bundle diligence  # planned
codespyglass scan PATH --bundle diligence --output DIR  # planned
```

`codespyglass tools preflight` checks local Docker/Podman versions and local engine availability. It does not install a runtime, pull an image, or scan a project. `prepare` would fetch only the images declared in a versioned CodeSpyglass lock file, verify their digest and platform, and show the bundle's license, network, data, disk, and resource requirements. A scan would fail clearly if its selected images are missing. Pulling images during a scan would require an explicit `--pull-missing` option. Docker Engine and rootless Podman should be evaluated as runtimes; CodeSpyglass should not install either runtime itself.

`codespyglass tools recommend` emits heuristic recommendations based on the local file inventory. It does not make recommendations executable, check whether tools are installed, or imply that a suggested tool is approved. Its JSON format is defined separately from the OCI bundle contract in [`analyzer-recommendation-plan-v1`](../schemas/analyzer-recommendation-plan-v1.schema.json).

The first draft of the machine-readable contract is [`schemas/container-tool-bundle-v1.schema.json`](../schemas/container-tool-bundle-v1.schema.json). [`examples/container-tools/diligence-proposal.json`](../examples/container-tools/diligence-proposal.json) records candidate tools and review requirements, but is deliberately marked `proposal`: it has no image digests, is not executable, and must not be used by a runner. A bundle can become `ready` only after each tool is approved, digest-pinned, provenance-recorded, license-reviewed, and constrained to the schema's network policy. The schema and proposal are a draft that still needs adapter-specific review before the format is treated as stable.

The first bundle should be small and selective. Use path and language discovery to explain why each analyzer applies. Heavy services such as SonarQube should be separate opt-in bundles that can start and stop their own dependencies and persist only the data needed for the report.

```mermaid
flowchart LR
    A[Agent checks runtime and scan scope] --> B[CodeSpyglass selects declared bundle]
    B --> C[Prepare digest-pinned images and approved rule/data sets]
    C --> D[Run bounded analyzers on read-only source]
    D --> E[Normalize and redact tool output]
    E --> F[results.json and files.csv]
    E --> G[HTML and Markdown reports]
    H[Analyzer status, version, digest, coverage] --> E
```

## Candidate projects

These are candidates for validation, not a promise that they are already integrated. Review checked on 2026-11-23; recheck current releases, image provenance, supported languages, rule/data terms, and platform behavior before pinning. Additional candidates that may run as native executables or isolated project tools are cataloged in [`ANALYZER_TOOL_CATALOG.md`](ANALYZER_TOOL_CATALOG.md); the container-bundle schema below remains OCI-specific.

| Candidate | Useful evidence | Recommendation and cautions |
|---|---|---|
| [SonarQube Community Build](https://docs.sonarsource.com/sonarqube-community-build/) | Cross-language maintainability, reliability, security-rule findings, duplication, complexity, measures, and imported coverage. It has a documented Docker deployment and a browser-based review experience. | **Evaluate as an optional deep-analysis bundle, not the default lightweight scanner.** It is a server plus database and scanner workflow, so it has materially more setup and resource cost than a one-shot CLI. Licensing needs special attention: SonarSource says the server/core remains LGPLv3, while bundled analyzers are under its Sonar Source-Available License v1.0 from 2024-11-29. Do not describe the analyzers as unqualified FOSS or redistribute them in CodeSpyglass until license review. Coverage must be generated elsewhere and imported; do not run target tests by default. ([Docker install](https://docs.sonarsource.com/sonarqube-community-build/server-installation/from-docker-image/installation-overview), [license details](https://www.sonarsource.com/license/), [coverage import](https://docs.sonarsource.com/sonarqube-community-build/analyzing-source-code/test-coverage/test-coverage-parameters)) |
| [Semgrep Community Edition](https://semgrep.dev/products/community-edition/) | Fast syntax-aware source security checks across many languages, with JSON/SARIF-style output and custom rules. | **Evaluate as an opt-in SAST engine.** The engine is LGPL-2.1, but Semgrep-maintained Community Edition rules are under the Semgrep Rules License, which limits use to internal, non-competing, non-SaaS contexts. Do not bundle or redistribute those rules as CodeSpyglass's default rules. A separately reviewed CodeSpyglass-authored rule pack may avoid that dependency; coverage and false-positive behavior still need fixtures. ([container use](https://semgrep.dev/products/community-edition/), [engine/rule license change](https://semgrep.dev/blog/2024/important-updates-to-semgrep-oss/), [rules license](https://semgrep.dev/legal/rules-license/)) |
| [Trivy](https://github.com/aquasecurity/trivy) | Filesystem, repository, IaC, and container-image vulnerability, secret, license, and misconfiguration evidence. Apache-2.0 project license; official container images are documented. | **Strong optional security bundle, especially for IaC and built container images.** It overlaps CodeSpyglass's default OSV and deps.dev checks, so label it as corroboration or a different target type, never silently add its counts to OSV totals. Database updates and registry access are network behaviors that need explicit policy and recorded freshness. Avoid mounting the host container-engine socket for source-tree scans. ([installation/images](https://trivy.dev/docs/latest/getting-started/installation/), [license scanning](https://github.com/aquasecurity/trivy/blob/main/docs/guide/scanner/license.md), [license](https://github.com/aquasecurity/trivy/blob/main/LICENSE)) |
| [Checkov](https://github.com/bridgecrewio/checkov) | Infrastructure-as-code security and configuration checks for Terraform/OpenTofu, Kubernetes/Helm, CloudFormation, Bicep/ARM, Dockerfiles, and related formats. Apache-2.0; offers machine-readable outputs including SARIF and JSON. | **Add when the repository contains supported deployment/configuration assets.** Report the detected asset denominator and unsupported formats; never infer deployment safety from no findings in an unrecognized format. Check network behavior and policy-pack provenance for the pinned invocation. ([project/output formats](https://github.com/bridgecrewio/checkov), [license](https://github.com/bridgecrewio/checkov/blob/main/LICENSE)) |
| [ScanCode Toolkit](https://github.com/aboutcode-org/scancode-toolkit) | File-level license, copyright, package, and origin clues, with JSON, SPDX, CSV, and HTML output. Its Docker workflow is documented. | **High-value candidate for the codebase license phase.** It can find vendored or copied code and license notices that dependency manifests and deps.dev will not cover. The software is Apache-2.0, while its reference data is CC-BY-4.0 and its distribution includes third-party components with additional licenses; preserve attribution and review the full NOTICE/dependency inventory. License detections are candidates for counsel, not legal conclusions. ([Docker instructions](https://scancode-toolkit.readthedocs.io/en/latest/getting-started/installation/install-scancode-using-docker.html), [detection behavior/output](https://scancode-toolkit.readthedocs.io/en/latest/explanation/scancode-license-detection.html), [project licensing](https://github.com/aboutcode-org/scancode-toolkit)) |
| [Syft](https://github.com/anchore/syft) + [Grype](https://github.com/anchore/grype) | Syft produces SBOMs from directories, archives, images, and packages; Grype scans SBOMs and images for known vulnerabilities. Both projects use Apache-2.0. | **Optional cross-check and container-image phase.** CodeSpyglass already runs OSV-Scanner by default, so a second source scanner should be used for coverage comparison or images not represented by lockfiles—not double-counted as independent unique vulnerabilities. Record advisory database source and freshness; retain package URLs and provenance. ([Syft](https://github.com/anchore/syft), [Grype](https://github.com/anchore/grype)) |
| [Gitleaks](https://github.com/gitleaks/gitleaks) | Regex/entropy-oriented secret candidates in current files and Git history. Docker images are available. | **Useful but do not make it a dependency until maintenance is rechecked.** The project README currently says it is feature-complete and expects security patches only, and points to Betterleaks for ongoing feature work. Secret matches can expose credentials in tool output; suppress values before serialization and provide a secure local-only review path. ([project status and Docker use](https://github.com/gitleaks/gitleaks)) |
| [gosec](https://github.com/securego/gosec) | Go-specific source security checks. Apache-2.0. | **Language-triggered optional analyzer** if Go-specific rules outperform the multi-language baseline. Its Go-only scope means it should not be a universal image. Review rule coverage and false positives with fixtures. ([project](https://github.com/securego/gosec)) |

### Initial priority

1. Prototype SonarQube Community Build as an optional report source, with an explicit analyzer-license gate and a resource estimate.
2. Prototype ScanCode for source/vendored-code license evidence, because this fills a gap distinct from package registry metadata.
3. Add Checkov only when infrastructure-as-code is detected.
4. Evaluate Trivy for container and IaC contexts; use it for source-tree evidence only where it adds coverage beyond default OSV/deps.dev.
5. Evaluate Semgrep only with a rule-license-approved configuration, and keep external rule packs separate from the CodeSpyglass executable.
6. Consider Syft/Grype and Gitleaks as optional bundles after data duplication and maintenance reviews.

Do not run every candidate by default. Selection should depend on repository evidence, analyzer bundle, user policy, expected runtime, and target scope. A scan plan should list applicable tools and estimated resource needs before execution, so the agent can make the installation/run sequence understandable and reviewable.

## Container execution and trust boundaries

Containerization reduces host dependency conflicts but does not make an analyzer safe by itself. The runtime wrapper should:

- pin images by immutable digest and record the human-readable version, image digest, platform, source, license inventory, and rule/data version;
- mount the target read-only and only mount a dedicated output/temp directory writable; never mount the Docker socket for ordinary source scans;
- disable network access during analysis by default, after images and any required databases/rules have been prepared; make network-enabled analyzer modes separately declared and consented to;
- run as an unprivileged UID, drop capabilities, disallow privilege escalation, use the runtime's default seccomp policy, avoid host PID/network namespaces, and set CPU, memory, PID, timeout, output-size, and temporary-storage limits;
- pass no host environment wholesale, credentials, SSH agents, package-manager tokens, or cloud credentials; use no shell interpolation for paths/arguments;
- prevent symlinks from exposing files outside the scan root; ensure report/output files are not recursively scanned;
- write only normalized, redacted findings to the shareable bundle. Keep raw logs temporary and private by default, since tools may emit snippets or secret values;
- state that parsers still process untrusted repository content and container escape/runtime vulnerabilities remain possible. Do not build the project, execute tests, install target dependencies, or run repository-provided scripts as a side effect of static analysis.

Downloading an image is itself a software supply-chain decision. `prepare` should show image digests and declared licenses, allow a local mirror, retain cache metadata, and explain which remote registries are contacted. Pin refreshes should be reviewed like dependency upgrades rather than silently following `latest`.

## Result and report integration

Add a versioned external `tool_runs` record to the normalized result model with tool name, version, image digest, platform, bundle, declared license, start/end/duration, input scope, network/data mode, coverage, status, sanitized failure reason, and output format. Normalize SARIF 2.1.0 where available and use a separately versioned adapter for non-SARIF JSON/SPDX/CycloneDX formats. SARIF is an OASIS standard, but each tool adapter still needs fixtures and a capability contract.

Keep upstream rule IDs, titles, severities, help URLs, and rule-pack provenance. Do not rewrite vendor severity into a CodeSpyglass score. Cross-tool duplicate findings may be linked by exact normalized location/rule identity, but preserve each tool's original record and disclose deduplication. The report should show tool execution and coverage alongside findings, explicitly distinguish tool-detected evidence from CodeSpyglass-native measurements, and link each detail to normalized JSON evidence. Missing tools or unsupported languages remain `not assessed`, never “clean.”

No aggregate score should be inferred just because several scanners ran. Metric scores remain gated by the existing metric assessment contract and validated denominators.

## Decisions still required during implementation

- Which container runtime versions and Windows/macOS/Linux configurations to support.
- Whether CodeSpyglass will publish and maintain its own minimal wrapper images or only run upstream images by digest.
- Which analyzer bundle is the free default beyond existing native checks, if any; large services may remain opt-in.
- The exact image/update cadence, signature/attestation checks, vulnerability response policy, and offline cache behavior.
- License review for all binaries, analyzer plugins, rules, and bundled datasets—not just the top-level project license.
- SARIF retention/redaction policy and storage limits for any raw result artifacts.
- Whether one interactive service like SonarQube adds enough diligence value to justify its database, startup complexity, data persistence, and report-export adapter.
- Whether native analyzer executables should use a separate host-tool bundle contract or be wrapped in CodeSpyglass-maintained digest-pinned OCI images. The initial manifest schema covers container images only.
