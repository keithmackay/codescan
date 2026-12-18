# Attributed agent commentary

Use `codespyglass agent-commentary` to save a human-reviewed assistant response as a separate JSON artifact. The command does not contact an assistant and never modifies `results.json`, `report.md`, `files.csv`, or the input bundle.

```shell
codespyglass agent-commentary review/agent-bundle.json review/commentary.md \
  --output review/commentary.artifact.json \
  --assistant "OpenAI Codex" \
  --model "model-name" \
  --prompt-version 1.0
```

The artifact records its schema version, source scan ID and bundle version, assistant/provider, model (or `unknown`), prompt version, UTC creation time, referenced finding IDs, human-review state, redaction declarations, and the Markdown response. Use `--created-at` to supply an explicit ISO 8601 timestamp. `--review-status reviewed` or `rejected` requires `--reviewed-at`; `--reviewer` is optional. Existing output is protected unless `--force` is supplied, and output cannot overwrite the bundle or response input.

## Finding references and redaction

Responses should cite findings as bracketed stable IDs, for example `[QUALITY-001]`. The command extracts bracketed finding citations, verifies each ID exists in the supplied bundle, and requires at least one citation when the bundle contains findings. Unknown IDs are rejected.

Before writing, CodeSpyglass redacts absolute paths, email addresses, and `DEV-...` pseudonymous IDs from the response. This is a limited privacy filter, not a data-loss-prevention system. It cannot reliably detect every secret, source excerpt, or sensitive business detail. Review the response before sharing it and apply the same provider/data-room controls as for the original bundle. The human reviewer is responsible for the supplied review status and reviewer metadata.

No assistant output is treated as a measured CodeSpyglass finding or merged into deterministic scan results. The artifact is advisory and should be retained separately with the bundle and scan outputs.
