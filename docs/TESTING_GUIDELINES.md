# Testing guidance

This file replaces unrelated HabitPeeps/Flutter template guidance. CodeSpyglass setup and commands are maintained in [DEVELOPMENT.md](DEVELOPMENT.md).

For implementation work, follow the project plan's focused test practices:

- Cover public CLI behavior, metric boundaries, malformed inputs, privacy properties, and analyzer partial/failure states.
- Keep ordinary tests offline and use small synthetic fixtures.
- Run `python -m codespyglass packs validate` before submitting a language pack. It checks metadata, exact outputs, rule coverage, deterministic behavior, privacy-shaped output, malformed/unknown cases and one shared branching example. See [CONTRIBUTING.md](../CONTRIBUTING.md). It imports contributor implementation code and is not a sandbox.
- Preserve golden fixture line numbers and intentional syntax failures; language fixture directories are excluded from Ruff. Add independent unit tests beyond generated/golden expectations.
- Run a focused test during development and the full suite plus Ruff and mypy before committing a plan phase.
- Do not use test coverage percentage as a substitute for reviewing whether the stated behaviors and failure cases are covered.

Capability-profile cases must distinguish unsupported, not applicable, unknown, partial subsets and completed zero. Every supported SQL dialect needs a case; declarative portable examples use exact query/resource metrics, while imperative examples retain complexity 5/nesting 3. Include malformed templates/configuration, no-execution privacy tests, conditional routing and whole-scan report reconciliation. See [CAPABILITY_PROFILES.md](CAPABILITY_PROFILES.md).
