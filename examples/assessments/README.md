# Guided assessment contract examples

These synthetic private run examples cover success, an optional website failure,
cancellation, changed repository input and an early bootstrap failure. Paths and
contacts are fictitious. They describe the current typed contract, not release
or whole-workflow acceptance.

The canonical wheel-packaged schema is
[`assessment-contracts-v1.schema.json`](../../src/codespyglass/data/assessment-contracts-v1.schema.json).
Individual contracts are under `$defs/Profile`, `$defs/Plan`,
`$defs/WebsiteTarget`, `$defs/StageResult` and `$defs/SupportBundle`; complete
example files use `$defs/AssessmentExample`. The typed models additionally
validate URL policy, path relationships, ordering/chronology and contact syntax.
No JSON Schema dependency is needed to run CodeSpyglass.

Run the deterministic model/schema-parity and support-export checks locally:

```sh
python -m pytest -q tests/unit/test_assessment_contracts.py tests/unit/test_support_bundle.py
```

Every scenario is round-tripped through the strict models and exported to a
local JSON/HTML/fixed-file ZIP in an isolated temporary directory. These tests
make no provider calls. Private plans are never support exports: the builder
selects public component IDs, generic stage kinds, states, bounded durations and
allowlisted error categories, then adds a new random package ID.
