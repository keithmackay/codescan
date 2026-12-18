# Agent interpretation bundle

`codespyglass agent-bundle` creates a separate, selective JSON artifact from a CodeSpyglass `results.json`. It performs no network calls and does not invoke an AI tool.

```shell
codespyglass agent-bundle scan-output/results.json --output review/agent-bundle.json
codespyglass agent-bundle scan-output/results.json --output review/selected.json --section findings --section analyzers --finding-id QUALITY-COMPLEXITY-001
```

By default, the bundle includes findings only. Repeat `--finding-id` to select findings; omit it to include all findings. `--section analyzers` optionally includes analyzer names and completion states. Other scan sections, source inventory, dependency details, and local paths are excluded.

The bundle carries its own version, source scan identifiers and timestamps, included section names, and declared redactions. Absolute `path` fields are omitted; absolute paths in strings and email addresses are replaced. Pseudonymous `DEV-...` identifiers are redacted by default. `--include-developer-ids` explicitly retains those IDs, which are pseudonymous rather than raw names/emails. Finding IDs remain unchanged for traceable discussion.

The operation rejects unknown finding IDs, malformed result JSON, and output/input path collisions. Existing output is protected unless `--force` is supplied. The bundle may still contain project-specific finding descriptions or relative filenames, so review it before sharing with an external model or service. No bundle is uploaded automatically.

Use the separate [vendor-neutral interpretation instructions](AGENT_INSTRUCTIONS.md) with this bundle. CodeSpyglass does not insert instructions into the bundle or contact an AI provider.
