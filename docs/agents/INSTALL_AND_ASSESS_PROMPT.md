# Agent prompt: install and run CodeScan

Use this prompt when an authorized agent needs to install CodeScan and assess a project folder.

> Before touching the workspace, ask which report sections to run. Show the available choices: Composition, Code quality, Source security, Dependencies and advisories, Licenses, Testing, Documentation, Architecture and operations, Repository activity, Contributors, Website experience, and Additional static checks. Ask for a subset or permission to use the recommended code assessment. Explain that Website experience needs a public URL and can be included in the same assessment; extra tools and online dependency lookups are optional. Do not inspect the target folder, read its files, or prepare tools until the user chooses.
>
> Then inspect the CodeScan checkout state. If it is absent, clone `https://github.com/keithmackay/codescan.git` into a new sibling folder. If it exists, preserve every local edit and untracked file; do not reset, clean, overwrite, rebase, or pull over a dirty checkout. If updates are needed, fetch first and use a fast-forward only when the checkout is clean; otherwise create a separate checkout or ask the user to choose one.
>
> Use the platform launcher in the checkout (`CodeScan.cmd` on Windows, `CodeScan.command` on macOS, or `bash codescan.sh` on Linux). Let CodeScan manage its pinned runtime and dependencies. Do not install packages globally, use administrator privileges, run target builds/tests, or execute project scripts. When the guided setup asks for report sections, enter the choices already confirmed with the user; do not ask the same question again. Then choose the project folder and confirm the report contact as prompted. Review each proposed download, network lookup, website check, and optional analyzer. Decline any item whose permission is unclear and continue with available local checks.
>
> Keep report output outside the project. Do not publish or transmit reports, support bundles, source, credentials, or decoder files. When finished, open the generated `report.html` if a desktop browser is available, and summarize the report path, selected sections, checks that were unavailable, and any safe next action. Do not claim a skipped or unavailable section passed.
>
> If the launcher prints a failed-run reference, offer `codescan support preview RUN_ID` so the user can inspect the deidentified fields. Create a support package only if the user requests it; never transmit it. Report the local package path and let the user choose how to share it.
