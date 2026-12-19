# Language and infrastructure pack contract

**Current contract:** `2.0` · **Legacy contract:** `1.0` remains accepted.

The [capability-profile specification](CAPABILITY_PROFILES.md) defines current declaration, output, aggregation and validation behavior. [Enterprise pack coverage](ENTERPRISE_PACK_ROADMAP.md) lists the 16 language families, seven infrastructure packs and explicit gaps. A pack does not imply that every CodeSpyglass analyzer supports its language or framework.

## Layout

```text
src/codespyglass/languages/<id>/
    __init__.py
    bundle.json       # detection, parser pin/license, profile, capabilities, limits
    complexity.py    # imperative callable measurement only
    parser.py        # SQL/infrastructure parsing
    metrics.py       # SQL/infrastructure measurement
    security.py      # RULES and find_signals(root, source)
    README.md        # exact scope, definitions, primary references and limits
tests/fixtures/languages/<id>/
    conformance.json
    ...              # synthetic inputs, never executed
tests/unit/test_*.py
```

Use only modules appropriate to the profile. The explicit registry in `languages/registry.py` lists reviewed packs; discovery never imports target-provided plugins. Shared types live in `base.py`, capability/aggregation rules in `profiles.py`, Tree-sitter mechanics in `treesitter.py`, and bounded source execution/orchestration in `runner.py`. Infrastructure packs share inert parsing helpers under `languages/infrastructure/`; SQL dialects share one pack with separate dialect capabilities and fixtures.

## Manifest and metrics

Current metadata follows [language-bundle-v2.schema.json](../schemas/language-bundle-v2.schema.json). The [v1 schema](../schemas/language-bundle-v1.schema.json) remains for existing manifests. Required fields cover ID/name, extensions or conditional detection, ambiguity, syntax scope, parser distribution/version/license, metric profile, capability declarations, explicit additional unsupported metrics, resource/privacy policy, fixtures, references and provenance. Existing manifests are complete examples.

V2 profiles are `syntax-decisions-v1`, `sql-static-v1`, `infrastructure-static-v1`. Declare every profile metric exactly once as supported, unsupported or not applicable. Supported declarations name the reviewed implementation; unavailable declarations require reasons and omit implementations. SQL/infrastructure callable metrics are not applicable. Legacy v1 still requires all five imperative baseline metrics supported. Never silently change existing metric IDs or fabricate zero for unavailable evidence.

Parser pins/licenses and new dependencies need maintainer review. A successful syntax parse is not a compiler/database/deployment validity guarantee. Unsupported grammar constructs, dynamic/generated input, configuration conditions and ambiguous dialects must retain explicit limitations or partial states.

## Detection and source boundaries

Extension rules apply to reviewed imperative grammars; C and C++ are separate, `.C` follows the C++ convention, and `.h` requires explicit `--c-header-language c|cpp` to enter a pack. SQL requires `--sql-dialect` or per-path `--sql-dialect-for GLOB=DIALECT`; unknown and known-unsupported dialects are distinct. Infrastructure declares conditional filenames/path patterns or recognized schema context; generic YAML/JSON is not automatically claimed by a provider. Hidden inputs follow the scan's `--include-hidden` scope, except conventional CI configuration paths, which discovery always admits (see [CLI](CLI.md)).

Sources are UTF-8 with optional BOM, capped at 2 MiB. Tree-sitter parsing has a cooperative deadline of 2 s plus 1 s per whole 256 KiB, capped at 30 s (10 s at the 2 MiB limit); a deadline is a guard against pathological input, never a performance target. A bundle's `resource_limits.parser_timeout_seconds` declares the base deadline. Python AST, SQLFluff raw parsing and YAML/JSON composition have no hard worker-enforced deadline. YAML/JSON parsing rejects unsafe construction, duplicate keys, aliases/cycles and bounded-depth violations; supported CloudFormation intrinsic tags stay inert. Whole-scan worker isolation/resource budgets remain open.

### Parse status and recovered files

Each per-file record carries `parse_status`, `unparsed_regions` and `first_unparsed_line`:

| `parse_status` | Meaning | File `status` |
|---|---|---|
| `clean` | The grammar parsed the whole file. | `completed` (or `partial` for an unavailable metric) |
| `recovered` | The grammar produced an error-recovered tree whose gaps are small and few. The file is measured and counted as parsed; every callable that contains an unparsed region is excluded, and the reason names the first unparsed line. | `completed` |
| `not_measured` | Valid source the pack deliberately does not measure, such as a Helm template with unrendered `{{ }}` markers. It is not reported as malformed. | `partial` |
| `deadline` | The parser deadline expired. The reason says so; the file was not judged malformed. | `partial` |
| `unparsed` | Malformed, binary, invalid UTF-8, or more errors than the tolerance allows. When a tree existed, the reason names the first unparsed line. | `partial` |
| `null` | Parsing was not attempted (oversized or unreadable source, unselected SQL dialect). | `partial` |

An error-recovered tree is accepted when it has at most `TOLERATED_UNPARSED_REGIONS` (5) regions and their weighted size is below `TOLERATED_UNPARSED_FRACTION` (2%) of the file's bytes. A region is one outermost `ERROR` or `MISSING` node and weighs its byte length, but at least `TOLERATED_REGION_MIN_BYTES` (16), so zero-width `MISSING` nodes count and a short file with any gap is rejected. The constants live in `codespyglass/languages/treesitter.py`. Trees that are mostly errors stay unavailable. A grammar gap whose error recovery swallows most of the file (one unsupported construct can produce one `ERROR` node for the whole file) is localised before it is rejected. The source is split into top-level chunks at conservative boundaries (a line at column 0 after a blank line, outside heredocs, here-strings, continued lines and open brackets; `codespyglass/languages/chunking.py`) and each chunk is parsed alone. Failing chunks that are not comment-only are blanked (every byte but newlines becomes a space, so offsets and lines are kept) and the file is re-parsed. A chunk that only fails on its own, such as a PowerShell `param` block or a column-0 `else`, is then restored when the file still parses without it; this happens before any count limit applies. Each remaining chunk is narrowed, largest first, to the smallest run of lines whose blanking leaves a re-parse no worse than the whole chunk's: first at statement lines outside open brackets, then at any statement line (not blank, not heredoc body, not continued, not a closing bracket), by binary search on the start and then the end. The result is `recovered` when the re-parse is within the tolerance above and the blanked spans number at most `LOCALISED_MAX_CHUNKS` (5) and weigh at most `LOCALISED_MAX_FRACTION` (10%) of the bytes, a span weighing its bytes without surrounding whitespace. Each blanked span is reported as a region with its first and last lines, and callables overlapping it are not measured. Otherwise the original rejection and reason stand. All localisation parses (chunks, re-parses, narrowing) share a budget of `LOCALISE_MAX_PARSES` (400), of which chunks take at most `LOCALISE_MAX_CHUNK_PARSES` (200; more chunks are merged into coarser ones), and the file's parse deadline; when either runs out while restoring or narrowing, the last validated state is judged. A leading UTF-8 BOM is replaced by spaces of the same length before any grammar parses the source. The `LANG-*-INCOMPLETE-001` finding lists real failures as `unparsed_source_file` evidence, recovered files as separate informational `recovered_source_file` evidence with the first unparsed line, and unmeasured templates as `not_measured_source_file`. The language status line reads "Parsed X/Y file(s); Z recovered".

Never execute project imports/builds, SQL, package managers, shells, Terraform/Helm, dbt/Jinja templates or YAML constructors. Output contains relative locations, numeric measurements, stable rule IDs and canned metadata/reasons; omit source excerpts, identifiers, arguments and credential values. Relative paths themselves can contain sensitive names. Ordinary symlink escapes are rejected; hostile concurrent filesystem replacement is not an isolated security boundary. See the [review backlog](PROJECT_REVIEW_2026-11-29.md).

## Contributor gate

```shell
python -m codespyglass packs list
python -m codespyglass packs validate
python -m codespyglass packs validate sql --format json
```

`languages` remains a compatible alias. Exit codes are 0 pass, 1 conformance failure, 2 invalid CLI arguments. Fixtures stay in a trusted source checkout, not runtime wheels; installed validation can use `--fixtures-root /path/to/codespyglass/tests/fixtures/languages`.

Five fixture kinds are required: positive, negative, malformed, ambiguity and portable. Every rule needs positive coverage and meaningful negative tests. Every supported SQL dialect needs a case. Imperative portable cases independently assert complexity 5/nesting 3; SQL/infrastructure assert exact normalized profile metrics, including unknown/unsupported/N/A states. Partial cases may retain measured subsets with reasons. Unit tests must go beyond self-consistent golden output to cover independent formulas, nested scopes, malformed/unsupported forms, routing/privacy and no-execution boundaries.

The validator checks metadata/schema semantics, parser pins, profile applicability, conditional detection conflicts, fixture paths/locations, determinism and exact declared outputs. It imports contributor Python code like pytest and is **not a sandbox** or proof of correctness, authorship, secret absence or licensing. Run unfamiliar contributions in isolated PR CI and independently review primary references, expected values and licenses. [CONTRIBUTING.md](../CONTRIBUTING.md) provides the PR checklist and compatibility policy.
