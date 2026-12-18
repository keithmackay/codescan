# Contributing to CodeSpyglass

CodeSpyglass has a documented engineering path for language-pack contributions. Public-release licensing and inbound contribution policy still need maintainer decisions: `pyproject.toml` currently declares `Proprietary`. This guide does not change that declaration or grant a license.

Read [AGENTS.md](AGENTS.md), the [phase ledger](docs/plans/PHASES_SUMMARY.md), [metric standards](docs/METRIC_STANDARDS.md), [language contract](docs/LANGUAGE_BUNDLE_SPEC.md), and an existing pack README. Assisted contributions can use the [agent template](contrib/templates/language-bundle-agent.md); hosted adapters have a separate [contract](docs/ADAPTER_CONTRIBUTION.md).

## Setup and pre-submission checks

Use Python 3.11+ in a virtual environment:

```shell
python -m pip install -e ".[dev]"
python -m codespyglass packs validate
python -m pytest
ruff check .
ruff format --check .
mypy src
```

The validator and ordinary tests run offline after dependency installation. Linux/Windows CI runs the same checks; local results do not establish platform acceptance. Golden fixture files are excluded from Ruff because syntax errors and evidence positions are intentional. Do not autoformat them without reviewing their independent expectations.

## Additional language pack task list

- [ ] Propose ID, language/syntax versions, extensions/ambiguity, parser pin/license, official references, unsupported constructs, resource bounds and privacy impact. Obtain maintainer review for new dependencies or changed metric/core contracts.
- [ ] Add `bundle.json`, `complexity.py`, `security.py`, `__init__.py` and `README.md` under `src/codespyglass/languages/<id>/`. Use shared types and the chosen capability profile; keep language/provider-specific logic in its pack. SQL/infrastructure use parser.py and metrics.py rather than inventing callable metrics.
- [ ] Register the ID in `languages/registry.py`, add a grammar factory in `treesitter.py` if needed, and pin the reviewed dependency. Never enable project-provided plugins or scan-time installations.
- [ ] Measure executable callable bodies with isolated nested scopes. Give every security rule a stable ID, official reference, severity/confidence, exact syntax scope and limitations. Do not infer taint, vulnerability or a quality grade from keyword/API presence.
- [ ] Author synthetic positive, negative, malformed, ambiguity and portable fixtures with exact `conformance.json` expectations, including metric states and SQL dialect where applicable. Imperative portable fixtures assert5/3; SQL/infrastructure use independent profile-specific expectations. Every rule needs a positive match and meaningful negative tests; include comments/strings, modern syntax, nested callables, encoding and line boundaries.
- [ ] Add independent unit tests beyond golden outputs. Never execute fixture/project code. Run selected-pack and all-pack validation, then all checks above.
- [ ] Update metric/analyzer documentation and phase ledger for completed plan work. Keep partially met tasks open.
- [ ] Submit a PR describing behavior, metric/rule IDs, grammar licenses/provenance and update policy, checks actually run, expected output, unsupported cases and any changed core contracts. State fixture authorship/license provenance.

## Review and compatibility

Reviewers independently compare implementations/expected values with the shared formulas. Self-consistent golden output alone is insufficient. Review includes detection conflicts, unknown versus zero, denominators, privacy, determinism, nested scopes, dependencies, error isolation and supported platforms. Validation executes contributor Python code and belongs in appropriately isolated CI; it is not a secret scanner or proof of correctness.

Current contract `2.0` uses [capability profiles](docs/CAPABILITY_PROFILES.md): declare every profile metric supported, unsupported or not applicable with reasons. V1 packs remain accepted. The syntax profile preserves the five baseline definitions; SQL/infrastructure have independent metrics and applicability. Change a metric/profile ID when semantics change; never silently reuse it. Grammar upgrades require updated pins/provenance, conformance runs, fixture review and compatibility notes. Advanced unsupported capabilities stay unsupported. Core orchestration, schemas, cryptography, filesystem/privacy controls, network defaults and dependency approval remain maintainer-owned.
