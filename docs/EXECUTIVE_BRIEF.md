# Executive brief, working-practice insights and optional AI review

Status: implemented on the `feature/executive-brief` branch, not merged to main and awaiting
owner acceptance. Recorded as the interstitial Drop-in phase P37 in
[`docs/plans/PHASES_SUMMARY.md`](plans/PHASES_SUMMARY.md) and
[`docs/plans/IMPLEMENTATION_PLAN.md`](plans/IMPLEMENTATION_PLAN.md); requirements are in
[`docs/specs/EXECUTIVE_BRIEF_SPEC.md`](specs/EXECUTIVE_BRIEF_SPEC.md). Thresholds are open for review.

## What a reader sees first

`report.html` now opens with a one-screen brief. Everything the report showed before is still
there, collapsed under **Show the full assessment**.

1. **Overall grade and one-line verdict**, A (healthy) to E (critical).
2. **Scorecard** for eight areas: security, testing, code health, architecture, delivery process,
   team and knowledge, dependencies, documentation. An area with no evidence shows `?` and is left
   out of the overall grade; it is never assumed healthy. Each tile below A opens to show
   **To reach A** (see [Path to A](#path-to-a)).
3. **What is good** and **Biggest risks**.
4. **Fix in this order**: a numbered list ordered by severity, then area. Each item opens to show
   why it matters, how to fix it, where to start and a link to the evidence.
5. **How the team works**: tiles inferred from Git history and, when selected, pull requests and
   issues.
6. **How the modules connect**: a module dependency map.
7. **Where change and risk meet**: complex files that change often, single-author modules, and
   files that change together without an import link.

The report ends, after the full assessment, with **Thresholds used in this report**.

The website report (`codescan-web`) opens the same way: upstream scores as tiles, what is good,
biggest risks, and findings in fix order. It still shows no combined score.

Every statement is labelled by basis. Unlabelled statements are measured counts. **Inferred**
marks a heuristic. **AI-written** marks model output.

## Commands

```shell
# Local only: brief, Git working-practice insights and module map
codescan scan PATH --output OUT

# Add pull-request and issue flow from GitHub (opt-in, network)
codescan scan PATH --output OUT --hosted github

# Add AI interpretation through the signed-in Claude Code CLI (opt-in; sends file paths,
# measured values and commit subjects, but no source text)
codescan scan PATH --output OUT --llm claude-cli [--llm-model sonnet]

# Also let the model see bounded, credential-masked source excerpts (separate opt-in,
# requires --llm; enables security triage and code-aware summaries)
codescan scan PATH --output OUT --llm claude-cli --llm-excerpts

# Leave out the Git working-practice insights
codescan scan PATH --output OUT --no-insights

# Change the thresholds behind grades and signals
codescan scan PATH --output OUT --thresholds my-thresholds.json
```

`--minimal` also omits the Git working-practice insights. The brief and module map are still
produced because they read only files already in scope.

## What is collected and what leaves the machine

| Feature | Default | Reads | Sent off the machine | Stored in results |
|---|---|---|---|---|
| Brief and grades | on | existing scan results | nothing | grades, ordered actions |
| Git working-practice insights | on (off with `--minimal` or `--no-insights`) | local `git log`, refs and tags | nothing | counts, shares and durations only |
| Module map | on | import statements in source files | nothing | module names, relative paths, counts |
| Pull requests and issues | off (`--hosted github`) | GitHub GraphQL API | owner/repository name and a read token (`GITHUB_TOKEN`, `GH_TOKEN` or the `gh` login) to `api.github.com` | counts and durations only |
| AI review | off (`--llm claude-cli`) | file names, measured values and commit subjects; no source text | relative file paths, module names, sizes, dependency edges, measured values and up to 200 recent commit subjects, to the model provider | model text, labelled AI-written; `files_excerpted` is 0 |
| AI review with excerpts | off (`--llm claude-cli --llm-excerpts`) | the above plus bounded source excerpts | the above plus excerpts from a few dozen files, with likely credentials masked | model text, labelled AI-written |

Author e-mail addresses are used in memory to count accounts and concentration. No name, e-mail,
login, branch name, tag name, commit subject, pull-request title or issue title is written to any
report artifact. Only GitHub is collected for pull requests and issues; repositories on other
hosts are reported as unavailable with the reason.

Without `--llm-excerpts` no source text is sent. Commit subjects are not source code but are still
sent, and can contain names or ticket text. The stored `llm` block records `excerpts_sent`, a
`data_transfer` sentence for the mode used and a `task_status` per task (`completed`, `partial`,
`failed`, `no_input` for "nothing to analyse", `skipped_needs_excerpts`), so a skipped step is
never mistaken for "no issues found".

Before an excerpt is sent to a model, values that look like credentials and long opaque literals
are masked. This is pattern-based and cannot guarantee that nothing sensitive is included, so
do not use `--llm-excerpts` on code you may not share with the provider. The `claude` CLI runs with tools
disabled, without user or project settings, from an empty directory. Model replies are parsed as
JSON, reduced to expected fields, length-limited and HTML-escaped. Replies are cached under
`~/.cache/codescan/llm` (or `XDG_CACHE_HOME`) by prompt hash, so an unchanged scan makes no new
request. In a nested scan the model runs once, on the overall report.

## Working-practice signals from Git

| Signal | How it is measured | What it suggests |
|---|---|---|
| How changes land | share of mainline commits that are merges or reference a pull request | branch-and-merge, squash, or direct-to-main workflow |
| Feature branch lifetime | first branch commit to mainline merge, per merge commit | short: continuous integration in small steps; long tail: big-batch integration |
| Unmerged and stale branches | refs not merged into `HEAD`, by age | abandoned work, weak branch hygiene |
| Working rhythm | active weeks, longest gap, weekend and after-hours share (author-local time) | sustained team, side project, or crunch |
| Commit size | median and 90th-percentile changed lines | reviewability of changes |
| Fixes versus new work | commit-subject convention, then keywords | rework load; revert rate points to failures found after merge |
| Tests change with code | share of source commits that also touch a test file | whether testing is part of normal work |
| AI-assisted commits | allowlisted AI `Co-authored-by` trailers | how much review discipline matters |
| Who does the work | accounts needed for half of commits, recent activity, share of lines from inactive accounts | single-person dependency, inherited code |
| Release cadence | spacing of tags | whether releases are marked and regular |
| Change hotspots | commits in the last year times the worst function decision score in the file | where the next defect is most likely |
| Single-author modules | one account made 80% or more of a module's line changes | knowledge concentration by area |
| Hidden coupling | files in different modules that change together with no import link | duplicated logic or an implicit contract |

With `--hosted github`: pull-request cycle time, time to first review, share with an independent
review, share self-merged without review, size, linked issues, open age; issue resolution time,
backlog age, stale share, and bug/feature mix from labels.

Squash-merged and rebased branches leave no lifetime in Git, so hosted pull-request data is the
only source for that signal in those workflows.

## Module map

Source files are grouped into directory modules. The largest module is split into its child
folders repeatedly until about 40 modules exist, so detail goes where the code is. Modules are
connected when a file in one imports a file in another. Imports are resolved for Rust (`use`,
`crate::`, `super::`, workspace crates), Python, JavaScript/TypeScript (relative, `@/`, workspace
packages), C#, Java/Kotlin/Scala, PHP and Go. Resolved call sites from the existing code map are
added where available.

The map is layered: modules nothing depends on are at the top and shared foundations at the
bottom. Modules in a dependency cycle have a red outline. Red arrows are the lightest set of
dependencies that run against the main direction; removing them would break the cycles. This is a
greedy suggestion, not a proven minimum. Select a module to see what it uses and what uses it.

Dynamic imports, dependency injection, reflection and network calls are not visible, so a missing
edge does not prove independence.

## Where an LLM adds to the deterministic result

The model always supplements deterministic output; it never replaces a measured value.

| Step | Deterministic today | Added with `--llm` | Without `--llm-excerpts` | Status |
|---|---|---|---|---|
| Module map | directory name, size, imports | one-sentence purpose, architectural role and main concern per module | runs from module id, file names, sizes and dependency edges; purposes are inferred from names and marked lower confidence | implemented |
| Complex functions | decision score, length, nesting | what the function does, why it is risky, a first refactoring step and effort | runs from path, line, score, length and nesting only; advice is generic to the measurements and does not say what the function does | implemented |
| Security candidates | pattern match and line | triage: likely real, likely benign, needs review, with a reason | skipped and recorded as `skipped_needs_excerpts`; the report says how to enable it | implemented |
| Commit history | subject keywords | work-type classification and themes of recent work | runs as normal (commit subjects are sent) | implemented |
| Executive brief | templated verdict | headline, summary, questions to ask, 30/90-day plan | runs as normal, from measured facts only | implemented |
| Module boundaries | directories | propose boundaries by responsibility, and name the service or domain | needs excerpts | idea |
| Hidden coupling | co-change counts | explain what the two files share (duplicated logic, schema, flag) | needs excerpts | idea |
| Dependency cycles | cut-candidate edges | propose which type or function to move, and where | needs excerpts | idea |
| Tests | test-path clues | judge whether tests assert behaviour or only execute code | needs excerpts | idea |
| Documentation | entry-point presence | check that setup and architecture documents match the code | needs excerpts | idea |
| Issues and pull requests | counts and durations | cluster issue themes, summarize review quality (needs titles and bodies sent) | needs excerpts | idea |
| Data layer | field-name clues | identify personal or regulated data and where it flows | needs excerpts | idea |

## Path to A

Every area graded below A, and the overall grade when it is below A, says what would have to
change to reach A. Open an area tile in the scorecard to see each signal below best practice, its
current state and the A-level target.

- Signals from rated metrics use the metric's level-5 criterion as the target, the same text
  shown in the metric's criteria in the full assessment.
- Signals inferred from Git history, pull requests or the module map use a target written from
  the configured thresholds, for example "At least 90% of merged pull requests have a review from
  someone other than the author".
- An area with no evidence says what must be measured before it can be graded.
- The overall target restates the roll-up rule and lists the areas to raise, marking those that
  hold the overall grade down on their own.

The same data is in `results.json` under `insights.brief.areas[].to_reach_a` (`status`,
`measure`, and `steps` with `title`, `current`, `grade`, `basis` and `target`) and
`insights.brief.overall.to_reach_a`. It is `null` for an area already at A.

## Thresholds

Every number that turns a measurement into a grade, signal or tile colour is listed in
`src/codescan/data/insight-thresholds-v1.json`, with an id, default, unit, plain-language
description and the grade, signal or tile it drives. The grade roll-up parameters are included.
Collection limits (commit caps, time-outs, response sizes) are not thresholds and are not
configurable here.

[GRADING_CRITERIA.md](GRADING_CRITERIA.md) states what an A to E grade means for every metric and
language and for each derived signal. It is generated from the code and thresholds catalog.

To see the values used for a report, open **Thresholds used in this report** at the end of
`report.html`, or read `insights.thresholds` in `results.json`. Each entry has `id`, `value`,
`default`, `modified`, `unit`, `description` and `drives`; `overrides_applied` says whether any
value was changed.

To change values, write a JSON object of ids and values and pass it with `--thresholds`:

```json
{
  "review.independent_share_best": 0.8,
  "branches.long_tail_p90_days": 14,
  "history.recent_days": 180
}
```

Shares are fractions (0.8 means 80%). Unknown ids, wrong types, whole-number thresholds given a
fraction, non-finite numbers, out-of-range values and out-of-order tiers (for example a "low"
review share above the "best" one) are rejected before the scan starts, and nothing is written.
Error messages name the threshold but never repeat the file's contents. Changed values are
flagged in the report with their defaults. Text that quotes a threshold, such as "no commit for
more than 90 days", uses the configured value. A few `results.json` field names still carry the
default number (`over_1000_lines_share`, `unmerged_over_90_days`, `over_500_lines_share`,
`active_last_90_days`) for compatibility; their values follow the configured threshold.

## Limits

- Grades are a heuristic roll-up for orientation. Each area takes its worst graded signal; the
  overall grade is the average of graded areas, held to within two steps of the weakest (by
  default; see [Thresholds](#thresholds)).
- Thresholds (for example, 20% independent review, 21-day branch tail) are review prompts chosen
  for readability, not industry benchmarks. Change them with `--thresholds`.
- Git signals describe history reachable from `HEAD` in this clone. Deleted branches, force-pushed
  history and work that never reached the clone are invisible. Author aliases are not merged.
- Work-type, weekend and after-hours shares come from subjects and timestamps. They do not measure
  effort, hours or quality, and they are not a view of any individual.
- Model output can be wrong and sees only short excerpts. Treat it as a prompt for review.
