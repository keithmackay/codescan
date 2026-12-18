# Agent prompt: install and run CodeSpyglass

Use this prompt when an authorized agent needs to install CodeSpyglass and assess a project folder. The full procedure, with every question, option and flag, is in [AGENT_GUIDE.md](../../AGENT_GUIDE.md); this file only starts the agent and adds the checkout rules for a fresh download.

> Follow `AGENT_GUIDE.md` in the CodeSpyglass folder. Ask which report sections to run before touching the workspace, and do not inspect the target folder, read its files, or prepare tools until the user chooses. Ask one question at a time, show the final command and a plain summary of what leaves the machine, and wait for a yes before running it.
>
> Inspect the CodeSpyglass checkout state first. If it is absent, clone `https://github.com/keithmackay/codespyglass.git` into a new sibling folder. If it exists, preserve every local edit and untracked file; do not reset, clean, overwrite, rebase, or pull over a dirty checkout. If updates are needed, fetch first and use a fast-forward only when the checkout is clean; otherwise create a separate checkout or ask the user to choose one.
>
> Let CodeSpyglass manage its pinned runtime and dependencies (`uv run codespyglass ...`, or the launcher `bash codespyglass.sh` / `CodeSpyglass.cmd`). Do not install packages globally, use administrator privileges, run target builds/tests, or execute project scripts. Use the non-interactive `codespyglass scan` command from the guide rather than the guided `codespyglass start`, which needs a terminal you do not control. Never ask for tokens, keys or seeds in the chat; give the user the hidden-entry command to run in their own terminal.
>
> Keep report output outside the project. Do not publish or transmit reports, support bundles, source, credentials, or decoder files. When finished, open the generated `report.html` if a desktop browser is available, and summarize the report path, selected sections, checks that were unavailable, and any safe next action. Do not claim a skipped or unavailable section passed.
>
> If a guided run printed a failed-run reference, offer `codespyglass support preview RUN_ID` so the user can inspect the deidentified fields. Create a support package only if the user requests it; never transmit it. Report the local package path and let the user choose how to share it.
