# Start using CodeScan

## 1. Download and open

Download this repository with **Code → Download ZIP**, then extract it into a
folder you will keep. Git is not required. CodeScan’s folder is the application;
the folder you analyze can be somewhere else.

| Your computer | Open this file |
|---|---|
| Windows, 64-bit | Double-click **CodeScan.cmd** |
| macOS, Apple Silicon or Intel | Double-click **CodeScan.command** |
| Linux, 64-bit | Run **bash codescan.sh** from the extracted folder |

The first launch downloads and verifies CodeScan’s pinned runtime, managed Python
and locked dependencies. Later launches reuse them. You do not need to install
Python, activate a virtual environment, change your system Python, install Docker
or obtain administrator access. Keep the extracted CodeScan folder; its launcher
always starts that copy of the application, regardless of the folder you analyze.

Allow a few minutes for first-time downloads. If your organization blocks
downloaded scripts or software downloads, use its approved installation process;
CodeScan does not change global operating-system security settings.

## 2. Choose the working folder

At **Project folder**, paste or drag in the folder containing your code. Enter
**b** for a native Browse dialog when available. If Browse is unavailable, paste
the path instead. Paths with spaces and non-English characters are supported.

You can choose a single repository or a parent folder containing several
applications. CodeScan previews the languages/file types it found. For nested
applications, **overall** gives one report with per-application breakdowns;
**separate** and **both** are also available. Aggregate repository activity is
the usual default, with repository details retained.

You can also drop a folder onto a launcher, or use `codescan start PATH` after a
manual installation. The wizard remembers your last folder and choices on this
computer, outside the scanned checkout.

## 3. Choose extra checks, then read the report

Built-in CodeScan analysis always runs. The wizard offers only matching reviewed
extra tools. Press Enter for its displayed selection, enter tool IDs to choose a
subset, or enter **skip**. Selected tools download once into CodeScan’s cache;
CodeScan never installs the target project’s packages or runs its tests/builds.

| Extra check | Offered for | Adds |
|---|---|---|
| Gitleaks | General code folders | Potential credential locations, with matched values removed |
| scc | General code folders | Independent source/comment/blank-line counts |
| Ruff | Python | Selected Python correctness/lint findings |
| Bandit | Python | Static Python security review candidates |
| Hadolint | Dockerfiles | Dockerfile and supported shell-rule findings |
| OSV-Scanner | Dependency manifests | Known advisory matches and package-license metadata through existing CodeScan adapters |

CodeScan’s built-in language packs still handle JavaScript, TypeScript, Java,
C#, PHP and the other supported languages. Not every language has a dedicated
third-party add-on yet; general inventory/credential checks can still apply.

The wizard separately asks whether to include vulnerability and license checks.
Those online checks send package names, versions and ecosystems to OSV.dev and
deps.dev, not source files. Choose **No** for a local-only scan. Static extra
checks run from CodeScan-owned file copies using managed settings; native tools
are not an operating-system sandbox. Downloads need internet access, but cached
static tools can be reused offline.

If SQL is present, select its dialect when known or skip dialect-specific checks.
CodeScan does not guess a dialect from a `.sql` extension.

The report opens automatically when the scan finishes. Its path is also printed
so you can reopen it if a browser cannot be started. Each run gets a new folder;
earlier reports are kept. If an extra tool cannot be installed or run, the built-in
scan continues and the report shows the missing/incomplete check.

## Where files are saved

The wizard keeps settings, tools and reports outside your code folder.

| System | Default reports folder |
|---|---|
| Windows | `%APPDATA%\CodeScan\reports` |
| macOS | `~/Library/Application Support/CodeScan/reports` |
| Linux | `~/.config/codescan/reports` (or your XDG configuration location) |

Each report contains **report.html**, **evidence.html**, **report.md**, **files.csv** and
**results.json**. Keep these files together when sharing the report. Critical advisory matches also create **remediation.html**, linked
as **Action plan**. It groups the review and fixes by app/project, with clear
review status and checks for each proposed fix. The HTML is the easiest starting point. Extra-tool evidence
names its tool/version, original rule/severity and coverage; it does not silently
change CodeScan’s metric ratings. A partial or skipped check is not a clean result.

Click a metric or finding link to expand its details beside the link.
**Close panel** or Escape returns focus to where you were. The top navigation
still moves between report sections. Complete evidence opens a separate searchable
page; dataset links carry matching filters there. Action-plan finding links work the same
way, and links retain their normal destinations with JavaScript disabled.

Generic contributor names work without an encryption seed in the wizard. A
private identity decoder is a separate explicit advanced export; it is never
embedded in the shared HTML. See [developer reporting](DEVELOPER_ACTIVITY.md).
Displayed line counts use thousands (k). Section buttons show the most urgent
existing rating; grey means not graded.

Contributor charts come first, followed by the line-change table. All
contributors are selected, but the table initially previews three contributors
in the current sort order, keeping all their matching AI/language rows. Use
**Show all** to see the remaining contributors or **Show top 3** to return to the
preview. Filters and sorting apply to the full matching set.

The table starts with **Average** annualized additions/removals. Switch to
**Annual detail**, filter contributors and multiple languages, or show languages
separately. Hover over, focus or tap **all** to see a row's included languages;
do the same on the observed span for dates and rate details.

Signed green/red totals sit beside each contributor name, with a small line
chart below. These totals cover the displayed 24 months; other totals/rates keep
their labelled full period. Green additions stay above red removals where the
paths overlap. Partial years use the observed contribution period, with visible
short-history labels; exact data remains available. Click a column heading to
sort and again to reverse it. These are recorded changes, including repeated
edits, rather than a standalone productivity measure. Recognized AI co-author
trailers produce separate rows.
Review reports before sharing; filenames, structure and findings can be sensitive.

## Who to contact about a run

Before analysis, guided setup and interactive scan ask for the contact name,
email and optional phone. These details appear in the shared header on both
Assessment and Complete evidence, with a clickable email address. The header
links use `report.html` and `evidence.html`, so keep both pages in the same folder.
The date remains the source scan date when saved results are re-rendered.

Contacts are supplied anew for each human run, rather than silently copied from
preferences. For unattended use, provide the details explicitly:

```shell
codescan scan PATH --output REPORT_DIR --contact-name "Example Owner" --contact-email owner@example.invalid --contact-phone "+1 (555) 123-4567"
```

Phone is optional. Unattended scans without any contact flags and older saved
results remain supported without a contact; partial or invalid supplied contact
is rejected. The contact is stored in local JSON/Markdown and HTML, separately
from generic developer identities. It is excluded from benchmark-sharing
previews, and CodeScan does not send email.

## Later runs, updates and removal

Open the same launcher again. It offers the previous folder and rechecks which
extra tools apply. For a fully cached offline launch, set `CODESCAN_OFFLINE=1`
before starting, skip any unprepared extras and choose No for online metadata.
Offline mode cannot perform a first-time runtime or tool download.

To update CodeScan, extract a fresh trusted ZIP and use its launcher. That copy
uses its own locked application environment; existing settings and reports stay
available. Tool versions change through reviewed CodeScan updates rather than
automatically pulling an upstream `latest` release.

To remove CodeScan, delete its extracted application folder. Optional runtime/tool
caches are under `~/Library/Caches/CodeScan` on macOS, `%LOCALAPPDATA%\CodeScan` on
Windows and `~/.cache/codescan` on Linux (a custom XDG/runtime location may differ).
Keep reports and private decoder exports you still need. Removing the settings
folder also removes the remembered working folder and, by default, saved reports.

## Troubleshooting and unattended use

- **Browse does not open:** paste the folder path; no GUI package is required.
- **No browser opens:** open the printed `report.html` path yourself.
- **A download is blocked:** check your proxy/certificate or approved software
  process, then reopen the launcher. Checksums and TLS verification stay enabled.
  Built-in analysis can continue when an optional tool is unavailable.
- **Unsupported tool/platform:** the report says so; no other architecture or
  unreviewed tool version is substituted. Common x64 Windows, macOS Intel/ARM and
  Linux x64/ARM release assets are pinned, but package/platform acceptance is only
  claimed where the installation tests have passed. Windows ARM and Alpine/musl
  are not blanket-supported configurations.
- **Need scripts or CI:** the advanced CLI remains available. A no-argument call
  without an interactive terminal prints help instead of waiting for input.

```shell
# Manual Python installation remains an advanced fallback (Python 3.11+)
python -m pip install .
codescan start

# An unattended local scan with already prepared optional checks
codescan tools prepare gitleaks scc
codescan scan PATH --minimal --developer-pseudonyms --extra-tool gitleaks --extra-tool scc --report-layout overall --activity-view aggregate --output REPORT_DIR
```

See [CLI reference](CLI.md) and [reviewed native tool profiles](NATIVE_TOOLS.md)
for installation paths, profile limits and contributor maintenance. Managed
runtime behavior follows uv’s [locked project workflow](https://docs.astral.sh/uv/concepts/projects/sync/)
and [managed Python installation](https://docs.astral.sh/uv/guides/install-python/).

## Preview possible benchmark sharing

`codescan benchmarks preview REPORT_DIR/results.json --output PRIVATE_DIR/benchmark-preview.json`
creates a local HTML/JSON field-by-field preview. It uploads nothing. Library/version/advisory data requires a separate explicit selection and reviewed public catalog. See [exact fields and exclusions](BENCHMARK_PREVIEW.md) and [Cloudflare capacity](CLOUDFLARE_BENCHMARK_CAPACITY.md).

## Optional public website checks

Use the same launcher with `web` to assess a public website independently of the code scan. Install Node.js 22.19 or newer, run `bash codescan.sh web tools prepare` once, then `bash codescan.sh web --interactive --open`. Windows uses `CodeScan.cmd web` with the same arguments. The guided website run asks for the report contact and URL, offers hosted PageSpeed separately, and writes its own HTML/JSON. [Website assessment instructions](WEBSITE_ASSESSMENT.md) cover selected checks, data handling, browser setup and licenses.
