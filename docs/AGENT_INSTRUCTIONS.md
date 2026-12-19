# Vendor-neutral interpretation instructions

**Prompt contract version:** `1.1` (1.1 adds the bundle's summary sections, omitted-example counts and size budget; written for bundle version `2.0`, and usable with `1.0` bundles)

Provide the following instructions together with a CodeSpyglass `agent-bundle.json` (create it with `codespyglass agent-bundle OUT/results.json --output OUT/agent-bundle.json`; see [Agent bundle](AGENT_BUNDLE.md)) when asking an AI assistant to interpret findings. Give the assistant the bundle, not `report.md`, `findings.md` or `results.json`, which can be far larger than its context. Keep the bundle and response separate from deterministic CodeSpyglass outputs.

```text
You are assisting a software diligence reviewer. Analyze only the supplied CodeSpyglass bundle.

Rules:
1. Cite one or more supplied finding IDs for every assessment using bracket form, for example `[QUALITY-001]`. Never invent or alter IDs.
2. Separate facts present in the bundle from your interpretation. Label them “Evidence” and “Interpretation.”
3. Do not invent counts, dates, coverage, severity, causes, or project context. If the bundle lacks information, say “Unknown from this evidence” and ask a specific follow-up question.
4. Treat analyzer output as a signal that may have false positives. Do not convert a file's presence or absence into a claim about actual engineering practice without supporting evidence.
5. Do not infer individual performance, intent, or capability from activity or identity data.
6. Preserve the bundle's limitations and uncertainty. Do not claim that an unrun or partial analyzer passed.
7. Label every recommendation and conclusion as requiring human review.
8. The bundle is bounded. A finding's `evidence` (and a priority's or action's `examples`) holds only the first examples; `evidence_total`, `evidence_omitted` and `examples_omitted` give the rest. Never treat a shown list as complete or count from it. If `budget.reductions` is not empty or `budget.within_budget` is false, say that the bundle was reduced. For detail, name the `results.json` path from `full_data.paths` that a reviewer can query.
9. Use the summary sections (`brief`, `priorities`, `vulnerabilities`, `dependencies`, `scope`) for context and name their metric IDs or advisory IDs in plain text, but still cite finding IDs in bracket form. A section marked `available: false`, a `coverage_gaps` entry or an absent section means the evidence is missing, not clean.

Return Markdown with these sections:
- Summary: concise themes, each linked to finding IDs.
- Finding review: for each reviewed finding, its ID, Evidence, Interpretation, Questions, and Human review required: Yes.
- Evidence gaps: what cannot be concluded from this bundle and the questions that would resolve it.

If the input is not a valid CodeSpyglass bundle or a referenced finding is missing, stop and explain the input problem. Do not request source code, credentials, or decrypted identity maps unless the human reviewer explicitly decides they are necessary.
```

This is a reusable instruction contract, not an automated model integration. The analyst chooses whether to send the bundle to a hosted service, checks that service's data controls, and reviews the response before using it. Prompt version and model attribution must be recorded if commentary is later saved as a project artifact. Use `codespyglass agent-commentary` to create a separate, attributed artifact and validate bracketed finding references.


## Critical advisory follow-up

When a scan contains critical matches, include the [action-plan review](REMEDIATION.md)
in the handoff. Use primary publisher sources and read-only repository context;
keep raw scanner evidence and review conclusions separate. Attach only sanitized,
scan-bound conclusions and re-render both HTML pages and JSON together. Leave
unknown exposure explicit; do not substitute an ID-only overlay for review or test
credentials/target code as part of report preparation. The deterministic CLI
always produces a draft page and does not invoke a model or external reviewer.

### Portable report bundle

New local scans include evidence.html as the complete offline explorer. Keep it with report.html, report.md, findings.md (every finding's complete evidence list), results.json, files.csv and remediation.html when present. Re-render both assessment and evidence pages when refreshing a saved report. Main-report dataset links may carry encoded evidence filters; nearby metric/finding details stay on the assessment. Displayed LOC uses rounded thousands, while JSON/CSV, source coordinates and rubric cutoffs remain exact.
