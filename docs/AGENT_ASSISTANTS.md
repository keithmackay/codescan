# Optional coding-assistant examples

> **Scope of this page:** it covers asking an assistant to *interpret* a finished, redacted results bundle. To have an assistant *run* an assessment for a user (questions, credentials, command, summary), follow [AGENT_GUIDE.md](../AGENT_GUIDE.md). Instructions in this page's "example use" column about providing files as context apply only to bundle review.

CodeSpyglass does not require an AI product. Create a redacted bundle with `codespyglass agent-bundle`, then provide `examples/agent-review-prompt.md`, `docs/AGENT_INSTRUCTIONS.md`, and the bundle to an assistant. Save its response as a separate attributed commentary artifact; never let it overwrite deterministic scan files.

These examples use only documented prompt/context entry points and are optional. Product interfaces and command syntax can change; consult the linked official documentation before use.

| Assistant | Example use |
|---|---|
| Claude Code | In a local project session, provide `docs/AGENT_INSTRUCTIONS.md`, `examples/agent-review-prompt.md`, and the bundle as context and ask for a separate Markdown review. Claude Code also supports project memory/instructions through `CLAUDE.md`; do not add client project data or identities to that persistent file. [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code/cli-usage), [memory and `CLAUDE.md`](https://docs.anthropic.com/en/docs/claude-code/memory). |
| OpenAI Codex | In a local Codex task, attach/open the instruction file, prompt, and bundle; request an analysis-only response saved separately. A repo `AGENTS.md` or installed skill can provide persistent workflow guidance, but do not make scan-specific data persistent. [Codex skills](https://developers.openai.com/plugins/concepts/skills), [Codex prompting guide](https://developers.openai.com/cookbook/examples/gpt-5/codex_prompting_guide). |
| Gemini CLI | Run from the CodeSpyglass project and provide the prompt/instruction/bundle paths in the prompt, or place stable workflow guidance in `GEMINI.md`. Keep customer-specific bundle content out of shared persistent context. `gemini -p` supports headless prompting. [GEMINI.md](https://geminicli.com/docs/cli/gemini-md/), [headless mode](https://geminicli.com/docs/cli/headless/). |
| Factory Droid | Use a local task and provide the files directly. Factory documents `AGENTS.md`, skill files, and `droid exec` prompt-file input; keep the task read-only and direct the response to a separate artifact. [Skills](https://docs.factory.com/harness/skills), [AGENTS.md](https://docs.factory.com/harness/agents-md), [Droid CLI](https://docs.factory.com/droid-cli/cli-reference). |
| Devin CLI | In a local Devin CLI session, provide the prompt, instruction contract, and bundle as explicit task inputs; request a separate response and no source edits. Keep the bundle out of persistent rules/config. Verify current CLI options in the [Devin CLI documentation](https://docs.devin.ai/llms.txt) before scripting invocation. |
| Cursor | In Agent chat, reference the prompt, instruction contract, and bundle as context; request an analysis-only response saved separately. A `.cursor/commands` Markdown command can hold stable reusable wording, while project rules should not contain customer scan data. [Cursor rules](https://docs.cursor.com/context/rules-for-ai), [commands](https://docs.cursor.com/en/agent/chat/commands), [CLI](https://docs.cursor.com/en/cli/using). |

## Review and data handling

Provider handling depends on the user's product settings and selected mode. Before sending a bundle to a hosted assistant, confirm the organization's model/data policy and inspect the bundle. `--include-developer-ids` is an explicit exception to default identity redaction; raw names/emails and decrypted identity maps should not be supplied unless an authorized reviewer decides they are needed. Do not include source code or credentials in the request.

Store the assistant's response as a separate file, then use `codespyglass agent-commentary` to validate finding references and create a JSON artifact. For example:

```shell
codespyglass agent-commentary review/agent-bundle.json review/commentary.md \
  --output review/commentary.artifact.json \
  --assistant "OpenAI Codex" --model "model-name" --prompt-version 1.0
```

The command stores, at minimum:

- CodeSpyglass scan ID and agent-bundle version;
- assistant/provider and model identifier, or `unknown`;
- prompt/instruction version;
- creation timestamp in UTC;
- response text and finding IDs referenced;
- human review status (`not_reviewed`, `reviewed`, or `rejected`) and reviewer/date when supplied.

Bracketed finding IDs such as `[QUALITY-001]` are validated against the supplied bundle. Absolute paths, email addresses, and `DEV-...` IDs in the response are redacted before storage. The response may still contain confidential details, source excerpts, or secrets; inspect it and follow the model provider's data controls before sharing the bundle or artifact.

The response is advisory analysis, not a change to scanner measurements. No assistant integration is invoked automatically by the CLI.
