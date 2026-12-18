# CodeSpyglass bundle review prompt

Provide this file and a generated `agent-bundle.json` to the selected assistant. Follow [the evidence-grounded instruction contract](../docs/AGENT_INSTRUCTIONS.md). The instruction file and bundle are inputs for review only; do not let an assistant write to `results.json`, `report.md`, or `files.csv`.

```text
Read docs/AGENT_INSTRUCTIONS.md and the supplied CodeSpyglass agent bundle. Analyze only evidence in that bundle and follow its output structure. Cite stable finding IDs for each assessment in bracket form, such as [QUALITY-001]; separate evidence from interpretation; identify unknowns and follow-up questions; label recommendations as requiring human review. Do not request source code, credentials, or decrypted developer identities.

Write your response to a separate Markdown file named commentary.md. Do not modify the bundle or deterministic CodeSpyglass scan outputs. Include your assistant/model identifier and prompt version in the response metadata if known; if unknown, write "unknown" rather than guessing. The human reviewer can then create a separate attributed artifact using `codespyglass agent-commentary`.
```
