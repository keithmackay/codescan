# Language pack contract

**Contract:** `1.0` · **Metric profile:** `syntax-decisions-v1`

Python, JavaScript, Java, C#, TypeScript and PHP now have reviewed offline packs. C/C++, Go, Ruby and SQL remain inventory-only for these metrics. Other analyzers have their own coverage: six-language complexity/security does not imply six-language observability, data modelling or framework analysis.

## Layout and registration

```text
src/codescan/languages/<id>/
    __init__.py
    bundle.json       # detection, parser pin/license, metrics, limits, privacy
    complexity.py    # measure_functions(root, source) -> list[FunctionMetric]
    security.py      # RULES and find_signals(root, source) -> list[SecuritySignal]
    README.md        # exact scope, rules, gaps, references
tests/fixtures/languages/<id>/
    conformance.json
    ...              # synthetic source inputs, never executed
tests/unit/test_language_<id>.py
```

The registry in `languages/registry.py` explicitly lists reviewed IDs. Discovery uses their manifests for extensions. Shared dataclasses live in `base.py`, Tree-sitter traversal in `treesitter.py`, and execution/coverage in `runner.py`. JavaScript and TypeScript reuse executable-syntax rules but have separate grammars, manifests, fixtures and rule IDs. No plugin is discovered/imported from a scanned project.

`bundle.json` follows [language-bundle-v1.schema.json](../schemas/language-bundle-v1.schema.json); existing manifests are complete examples. The schema checks structure; the offline validator additionally checks registry/detection conflicts, implementations, installed grammar pins, rule coverage and fixture behavior. v1 requires all five baseline metrics supported; advanced unsupported capabilities remain explicitly listed. New dependencies/core-boundary changes need maintainer review.

## Measurements and limits

The baseline IDs are `complexity.functions.count`, `complexity.cyclomatic.syntax`, `complexity.function.physical_lines`, `complexity.nesting.syntax` and `security.code.candidates`. Definitions/output mapping are in [METRIC_STANDARDS.md](METRIC_STANDARDS.md#language-pack-syntax-profile-v1). No numeric quality/security score is inferred.

Every eligible file has a `results.json` → `language_analysis.files` record containing language, relative path, status, parser/version, numeric callable metrics and rule-ID/line security candidates. Invalid/binary/oversized/unsupported source is `partial` with **null** measurements; implementation/dependency failures are `failed`. A valid file with no callables/candidates is completed with empty arrays. Parsed/total coverage counts in-scope source files, not runtime coverage. Absent packs are skipped with unavailable totals. Inventory-only languages are outside the pack denominator.

The output block has independent contract version `1.0`; it is additive to the existing result schema. HTML/Markdown show the same coverage summary and link to raw JSON. Historical Python findings/assessment IDs remain separate because their profile differs; other-language findings cannot affect the Python-only assessment.

Source is UTF-8 with optional BOM, capped at 2 MiB/file. Installed Tree-sitter grammar versions are pinned; native parses have a cooperative two-second deadline. Python uses the running interpreter's AST grammar with handled syntax/recursion errors and the file cap, but **no hard deadline**. A syntax parse does not certify compiler/runtime compatibility. Whole-scan resource budgets/worker isolation remain future work.

No project imports, builds, package managers or fixture code are executed. New-pack output omits source excerpts, identifiers, arguments and credential values. Paths can contain sensitive names; review before sharing. Ordinary stale symlinks/escapes are rejected; hostile concurrent filesystem mutation is not fully isolated. See the [review backlog](PROJECT_REVIEW_2026-11-29.md).

## Offline contributor gate

From a trusted development checkout after installing dependencies:

```shell
python -m codescan languages list
python -m codescan languages validate
python -m codescan languages validate typescript --format json
```

Exit codes: `0` pass, `1` conformance failure, `2` invalid CLI arguments. Fixtures are source-checkout assets, not installed runtime data. A wheel installation can use `--fixtures-root /path/to/codescan/tests/fixtures/languages`.

`conformance.json` contains `cases` with name, kind, relative path, expected status, exact functions and exact security signals. Optional `suffix` selects a declared extension for inert `.txt` inputs. Required kinds: positive, negative, malformed, ambiguity, portable. Every declared rule needs positive coverage. The portable example has one callable containing `if (a AND b) → loop → if`, giving cyclomatic **5**, nesting **3** in all packs. Repeated outputs must match. Malformed measurements must be null. Unit tests extend golden cases with false positives, nested scopes and syntax/resource boundaries.

The validator imports **contributor Python implementation code**, like pytest. It is **not a sandbox**: use normal isolated PR CI and review unfamiliar code first. Passing fixtures does not prove semantic completeness, synthetic authorship, absence of secrets or security correctness. Review official references, licenses and independent expectations. [CONTRIBUTING.md](../CONTRIBUTING.md) provides the contribution task list and acceptance criteria.
