# Dependency analyzer coverage

Dependency discovery reads local manifests and lockfiles as data. It does not run a package manager, resolve ranges, contact registries, or compare installed versions with the latest release. `results.json` records the ecosystem, package name, version or constraint, whether that value was declared or resolved, a primary manifest path, and all contributing paths in `source_paths`. Identical package coordinates from multiple manifests are merged while retaining their source paths. PyPI names use the PEP 503 normalization rule for identity comparisons; NuGet IDs compare case-insensitively. Other ecosystems retain exact package-name matching. The displayed spelling is selected deterministically from the source records.

Package license declarations are collected separately from dependency coordinates for `package.json`, `composer.json`, `pyproject.toml`, `pom.xml`, and `*.csproj`. The report and `results.json` preserve the declared string, package label/version when supplied, source path, and `declared` confidence. Declarations are not SPDX-validated and referenced license files are not opened. deps.dev results are enabled by default in the standard scan and remain separate registry metadata with their own provenance and confidence label; `--minimal` and `--no-license-scan` omit the online lookup.

## Supported inputs

| Input | Ecosystem | Extracted evidence | Important limits |
|---|---|---|---|
| `requirements.txt` | PyPI | Lines with a package name and a comparison constraint such as `==`, `>=`, or `~=` | Ignores includes, editable installs, direct URLs, and unconstrained names. Values are declarations, not resolved installs. |
| `pyproject.toml` | PyPI | PEP 621 `project.dependencies` and optional dependency groups | Only constraints matched by the supported requirement pattern are emitted. Tool-specific dependency sections are not interpreted. |
| `poetry.lock` | PyPI | Package name and resolved version | Lockfile groups and source metadata are not represented. |
| `package-lock.json` | npm | Resolved versions from modern `packages` maps or legacy nested `dependencies` | Does not parse `npm-shrinkwrap.json`. |
| `yarn.lock` | npm | Classic v1 and Berry (v2+) lockfiles: package name and resolved version | Only npm-registry entries are queried (v1 `resolved` on registry.yarnpkg.com or registry.npmjs.org; Berry `npm:` resolutions). Git, tarball, file/link and custom-registry entries appear as `non_registry` placeholders such as `git:non-registry` and are never looked up. Workspace and Berry `patch:` entries are omitted. Unrecognised headers are a parse error. |
| `Cargo.lock` | crates.io | `[[package]]` name and version for crates.io sources (`registry+` and `sparse+` index forms) | Git and alternate-registry crates appear as `non_registry`. Path/workspace crates (no `source`) are the project's own and are omitted. Deduplicated by coordinate. |
| `uv.lock` | pypi | `[[package]]` name and version whose source is the `https://pypi.org/simple` registry | Git, URL and other-index packages appear as `non_registry`. Editable, virtual, directory and path packages are first-party and omitted. |
| `pnpm-lock.yaml` | npm | Reviewed v5.0–5.4, v6.0 and v9.0 package coordinates, including scoped names, peer/patch/platform variants and optional two-document v9 layouts | Package metadata is counted once; snapshot variants and multiple manifests retain deduplicated provenance. Workspace/local/Git/tarball/custom-registry references stay visible as redacted `non_registry` selectors and are never queried as public registry versions. Future versions and malformed/unsafe inputs are partial. |
| `go.mod` | Go | `require` directives, including block form | Does not resolve replacements or report indirect/transitive closure beyond listed requirements. |
| `composer.lock` | Composer | Names and versions from production and development package lists | Does not parse `composer.json` declarations. |
| `Gemfile.lock` | RubyGems | Name and version entries under the `specs` section | Does not parse `Gemfile` declarations or platform/source metadata. |
| `pom.xml` | Maven | XML `dependency` elements with group, artifact, and version | Properties remain literal (for example `${version}`); profile activation and scopes are not evaluated. |
| `*.csproj` | NuGet | `PackageReference` name and version attributes or child elements | Central package versions and imported MSBuild properties are not resolved. |
| `packages.lock.json` | NuGet | Resolved package versions grouped by target framework | Target framework and dependency type are not included in the normalized record. |

Unsupported formats include Gradle, `build.sbt`, `Pipfile.lock`, npm shrinkwrap, branch-specific pnpm lockfile names and package-manager-specific formats not listed above. This list describes parser coverage, not a statement that other formats are absent from a project. Recognizing a lockfile's purpose in Composition does not itself establish parser coverage.

The pnpm reader constructs inert maps/lists/strings from YAML events; it never
executes package scripts, resolves imports or downloads dependencies. It rejects
explicit tags, anchors/aliases, duplicate/merge/complex keys and invalid schemas.
Limits are 20 MiB, 500,000 YAML nodes, depth 64, two documents, 100,000 package/reference
records and 16,384 characters per coordinate. Parse diagnostics remain sanitized
and other manifests continue. Non-registry selectors omit raw URLs/absolute paths
and retain a typed placeholder such as `link:non-registry`.

Format references: [pnpm lockfile guidance](https://pnpm.io/lockfile),
[current format specification](https://github.com/pnpm/pnpm/blob/main/pnpm/docs/lockfile-format.md)
and [v5 specification](https://github.com/pnpm/spec/blob/master/lockfile/5.md).

Yarn, Cargo and uv lockfiles share the manifest limits above: 20 MiB per file, at most 100,000 package records and 16,384 characters per name or version. Oversize, malformed TOML and unrecognised Yarn files make the inventory `partial` with a sanitized note; other manifests continue.

## Status and interpretation

- `skipped`: no supported manifest was detected.
- `completed`: supported manifests were processed without parser errors. A completed parse can still produce no package records when declarations are unpinned or use unsupported syntax.
- `partial`: one or more supported manifests were too large or could not be parsed. Check the dependency parse finding and analyzer status.
- `failed`: an unexpected analyzer error occurred; other scan analyzers continue.

### OSV-Scanner executable resolution

When `--osv-scanner` is not given, the scan uses `osv-scanner` on `PATH` if present, otherwise the pinned binary installed by `codescan tools prepare osv` if it is ready for this platform. An explicit `--osv-scanner VALUE` is always used as given. Nothing is downloaded during a scan; if neither exists the advisory lookup is `skipped` and the message names `codescan tools prepare osv`. `--extra-tool osv` follows the same resolution. The vulnerability message records the source as `path`, `prepared` or `explicit`, never a local path.

### Listing advisories in `evidence.html`

`evidence.html` opens with **Known dependency advisories by severity**: every advisory match, with no cap, in collapsed Critical, High, Medium, Low and Unclassified sections (zero-count severities are omitted from the sections but shown in the count line). Each row gives the package and version, ecosystem, advisory and CVE links, fixed versions (or "no fixed version recorded"), every lockfile or manifest it was found in, a one-line summary and the advisory's modified date. The sections are native disclosures and work without JavaScript; expand/collapse-all and a filter box are optional. A skipped, failed, partial or not-run lookup is stated explicitly and is never shown as "No advisories matched". The report's "medium or unclassified" figure equals Medium plus Unclassified here; the report counts distinct package-version/advisory pairs, while this listing has one row per match record, so a match found in several lockfiles has a row for each. The listing describes the scan the page was generated from; loading another saved scan changes only the record browser below it. Severity counts in the main report link to these sections.

### Advisory lookup states

- `skipped` with "not installed or not found": no executable; no advisories were checked.
- `skipped` with "no supported lockfiles or manifests": OSV-Scanner exited 128 ("No package sources found") and CodeScan also found no manifests. This is not a clean result.
- Exit 128 although CodeScan found manifests: OSV-Scanner honours `.gitignore`, so a workspace repository that ignores its child projects looks empty to it. CodeScan reruns once with `--no-ignore` and notes that in the message; if it is still empty the status is `partial`. A project that ignores only some lockfiles through `.gitignore` can still be incompletely covered by the first run.
- `partial` with "unusable output (exit N)": any other failure without JSON; stderr text is not copied into the report.
- Exit 0 or 1 with JSON is a completed lookup (1 means advisories were found).
- Scope filtering: OSV-Scanner walks the tree itself, so CodeScan keeps an advisory or license record only when its source lockfile is a file in the scan scope. That applies the same `--exclude` globs, default ignored directories, hidden-folder rule (`--include-hidden`), excluded output paths and generated/build or third-party classification (for example `bin/Release/**/*.deps.json`) as the file inventory. A source path that cannot be resolved under the scan root is dropped. Filtering happens before de-duplication, so a finding also present in an in-scope lockfile is kept with the in-scope path. The analyzer message states how many findings and license records were dropped (counts only, no paths). The dependency inventory itself still follows its own manifest discovery, which includes hidden folders.

The standard local scan queries OSV-Scanner online for known advisories and deps.dev package license metadata. Use `--minimal` to omit both, or `--vulnerability-scan offline --no-license-scan` for local-cache-only advisory checks. Neither feature currently reports whether a package is behind the latest release. See [OSV-Scanner integration](OSV_SCANNER.md) for vulnerability and license data behavior.

## CodeScan parser dependencies

CodeScan itself pins Tree-sitter 0.25.2 and the JavaScript 0.25.0, TypeScript/TSX 0.23.2, Java 0.23.5, C# 0.23.1 and PHP 0.24.1 grammar distributions in `pyproject.toml`. These upstream projects declare MIT licenses; Python uses the standard-library AST under the PSF license. Manifests record grammar provenance/references, and output records the actual grammar distribution or interpreter version. These are analyzer dependencies, not target dependencies; installation happens during CodeScan setup, never during scans. Public-distribution notices and supported-platform build/wheel verification remain release-review tasks. Grammar changes must rerun all conformance and unit tests and receive compatibility review.

The 2026-11-30 expansion additionally pins Go/Ruby/C/C++/Kotlin/Bash/PowerShell/Rust/Scala grammars, HCL/Dockerfile/Bicep grammars, SQLFluff 4.5.0 and PyYAML 6.0.4 in `pyproject.toml`. HCL grammar provenance is Apache-2.0. The portable Dockerfile provider is the locally bundled `tree-sitter-language-pack==0.13.0` distribution (MIT OR Apache-2.0), whose Dockerfile grammar is MIT at upstream revision `971acdd908568b4531b0ba28a445bf0bb720aba5`. An exact-version guard rejects providers that could download parsers on demand. Other newly selected grammar/parser distributions declare MIT. SQLFluff is used through raw Lexer/Parser construction without local configuration discovery or templating; its install-time dependencies are CodeScan tooling, not target code. No SQLGlot dependency was retained because the shipped SQL pack does not use it. Per-pack manifests pin the parser distribution and license; runtime results record actual parser versions. Whole-distribution third-party notices and supported-platform build verification remain release-review tasks.

Managed launchers use pinned uv/Python and `uv.lock` with wheel-only third-party installation. Python 3.11–3.13 parsing uses Tree-sitter’s native timeout instead of the upstream 0.25.2 progress callback, which is unsafe on those interpreter versions; Python 3.14+ retains the callback deadline. Both paths remain bounded.
