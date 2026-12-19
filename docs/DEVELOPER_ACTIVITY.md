# Developer contribution evidence and private decoder

CodeSpyglass can report a generic contributor roster, monthly commits, commits by
repository, the directory areas each contributor changed, and lines added or
removed by language/file format and year. The overall report
uses one alias namespace across selected repositories, including nested Git
repositories below a non-Git collection folder.

```shell
# Local analysis with generic labels; no seed or retained identity map
codespyglass scan PATH --minimal --developer-pseudonyms --report-layout overall --activity-view aggregate --output REPORT_DIR

# Add a separately generated private CSV decoder
codespyglass scan PATH --minimal --developer-decoder PRIVATE_DIR/decoder.csv --report-layout overall --activity-view aggregate --output REPORT_DIR

# Optional GitHub account association lookup for that private decoder
codespyglass scan PATH --minimal --developer-decoder PRIVATE_DIR/decoder.csv --resolve-github-handles --report-layout overall --activity-view aggregate --output REPORT_DIR
```

The decoder output must be outside the scanned root and public report directory.
It is a separate CSV (mode 0600 on POSIX; Windows uses the destination folder’s access controls) containing generic label/ID, GitHub handle, resolution
status/source, recorded Git author name/email and repositories. It is never
embedded in HTML/JSON or linked for download from the report. Treat it as the
private companion to that particular report. The scanner refuses an existing
decoder unless `--force` is supplied and prevents overwriting identity mapping
inputs. `overall` and `both` support one decoder for the overall report; a
subproject-only collection has no single shared decoder namespace.

Standard scans retain the existing seed prompt and encrypted identity map.
`--developer-pseudonyms` or a decoder export selects scan-local labels without
a seed; explicitly add `--encrypt-developer-identities` to retain an encrypted
map with seed-scoped IDs as well. Names/emails and observed aliases remain in
the encrypted or explicitly exported private artifacts. Seeds are not stored.
`--no-developer-tracking` omits detailed activity and conflicts with explicit
pseudonym/export flags. Enabling pseudonyms with `--minimal` creates a custom
local-only profile; advisory/license lookups remain disabled.

Generic numbers such as dev 01 are fixed while filtering one report. They can
change on another scan, or between overall and independent child reports.
Even seeded generic numbers can shift when the observed roster changes. Do not
join separate reports by their generic numbers.

## What the dashboard measures

The dashboard filters by product/repository and one or more generic contributors.
Its aggregate/by-contributor charts show monthly commits and commits per
repository, with consistent contributor colors. Charts group large selections
into explicitly labeled Other segments; monthly range limits preserve older
counts in an Earlier aggregate. Complete records remain in native tables or a
compact text table and in `results.json`, including without JavaScript.

Contributor lists, chart segments and their legend follow observed commit
totals, highest first, for the selected product/repository scope. Ties retain
the original alias order; changing the selection never reassigns aliases or
colors. The complete native roster uses whole-report commit totals. Contributor
groups in the changed-area preview follow the same commit ranking; each group's
areas remain ranked by file touches. These display orders do not change the
underlying evidence or private decoder. The line-change table retains its own
default added-lines-per-year ranking and any column sort selected by the reader.

Commits are attributed to the recorded Git author. Dates use the committer
timestamp converted to UTC, matching repository activity. The default window is
all locally available history for each selected HEAD; `--since` and `--until`
bound it. Rebase/import history can affect those dates. Author aliases merge only
through an explicit exact name/email mapping, never through similar names.

Changed areas use a versioned path rule: up to two directory segments below the
deepest known project, anchored within its Git repository. Root files have their
own group. This is evidence of recorded changes, not verified business functions,
working hours, productivity, expertise or current ownership. Historical changes
can include documentation, lockfiles and generated/binary files unless excluded.
One commit may touch several areas, so area commit counts overlap. File-change
entries count repeated touches; binary changes have unknown line counts rather
than zero added/deleted lines.

Shared history in separate repositories can count more than once. Shallow,
capped, malformed, unavailable and timed-out histories remain explicit; unknown
totals never become measured zero. Collection is read-only and bounded to 100
repositories, 10,000 commits per repository, 60 seconds per history read, 20
seconds per other command and 120 seconds overall, plus developer/record caps.
History is streamed commit by commit, so output size does not limit how much is
read; a read stopped by the deadline or a Git error keeps the whole commits read
and names the commits and dates it covered.
It does not fetch, execute project code, or read source contents for attribution.

## Average and annual line-change views

The line-change table sits below the contributor charts. It starts in
**Average** view with all contributors selected, all languages consolidated and
rows sorted by added text lines per year, highest first. Its initial preview
shows three distinct contributors: starting from the first sorted row, it keeps
every matching row for the first three contributor IDs. AI, language or annual
breakdowns can therefore produce more than three visible rows. Use **Show all**
to expand the remaining contributors and **Show top 3** to return to the preview.
The expand button is hidden when three or fewer contributors match.

Switch to **Annual detail** for individual calendar years. Both views share the
product/contributor selection and have a language multi-select plus a
consolidated/separate language choice. Excluding HTML, CSS or XML selects less
history; it does not establish whether the remaining code was handwritten.
Filters and column sorts apply to the complete matching set before the preview
and pagination. Expanding or collapsing changes the display, not the evidence.
Complete per-repository rows remain in native evidence and `results.json`; the
data files retain exact counts.

Consolidated language cells read **all**. Hover over, focus or tap that text to
see the languages actually included in that row; there is no separate
information icon. The observed-span text works the same way, showing the dates,
rate period and any short-history adjustment when available, without a separate
disclosure row. Enter/Space or a tap pins/toggles the details; Escape, an outside
click or moving focus away dismisses them. Arrow and Page keys scroll long
lists, and the details region can receive keyboard focus.

Average rows show annualized added/removed text lines, the observed period,
years with recorded changes and totals in thousands. Each contributor label is
followed by a dot separator and signed green additions/red removals for the
24-month window, with the monthly line sparkline directly below. Sparklines use
the same 24-month horizontal axis and vertical scale across the full matching
selection, including collapsed contributors. The axis ends at collection month,
or an earlier explicitly requested until month. Edges outside observed
bounds are blank; recent joiners appear on the right and inactive contributors
have a blank right edge. Gaps inside a known observed span show zero recorded
changes. Green additions and red removals use distinct positions around zero
and accessible descriptions. Where paths overlap, green additions are drawn
above red removals. No annual data is invented into monthly bins.

The signed totals beside each contributor name cover only that 24-month window.
Other total/rate columns retain the full selected period. Unknown monthly or
binary data stays unknown; language-row cap omissions suppress incomplete
sparklines/window totals instead of inventing zero months. AI-positive and
unknown labels use a separate line, while the routine no-AI label is omitted. Pagination
hides on a single page; unavailable directions are disabled on multiple pages.

### How partial years are handled

The rate is a **prorated rate of recorded changes**, using the first-to-last
observed contribution span within selected repositories. Inclusive UTC days are
divided by 365.25. For example, 24k added lines over roughly six observed
months is about 48k added lines/year; observed totals remain separate from rates.
Two partial calendar years are not treated as two full years.

Use the same contributor-wide period for every language and AI split, regardless
of the selected languages. Average components then remain additive. Repository/
contributor bounds include observed empty and merge commits. Annual detail
retains each year's actual totals and also calculates a prorated rate from the
intersection of that year with the contributor period; rates from different
years are not additive. Totals are never replaced by extrapolated counts.

Apply a **30-day minimum denominator** to avoid annualizing a one-day spike as a
full-year expectation, and label periods below **90 days** as **Short history**.
The observed-span tooltip shows the actual dates/days and when the floor was
used. These thresholds are reporting choices, not statistically validated
confidence intervals. Older records without usable dates use an explicitly
labelled calendar-year fallback.

Commit dates are an observed activity window, not employment dates. They can
omit onboarding, uncommitted work and activity outside the selected history, and
can include copied/generated code, imports and repeated edits. A large deletion
can be valuable cleanup; more additions are not automatically better work.
Use these rates to identify contribution patterns for discussion, alongside
role, work difficulty, delivery outcomes and review/quality evidence—not as a
standalone productivity or performance rating. Employment dates, if ever added,
would need to be private, explicit inputs rather than inferred from Git.

### Recorded AI co-authorship

Each contributor can have separate rows for **AI co-authored**, **No AI co-author
recorded**, and **Unknown**. Classification uses only final Git
`Co-authored-by` trailers and a versioned exact allowlist of published AI
identities. It does not inspect prose for AI words, infer from coding style,
classify primary authors, or divide a commit's lines between humans and AI.
The complete commit diff is counted once under its recorded author and one
co-authorship class. Summing the classes reproduces the original totals.

No trailer means no AI co-author was recorded, not proof that no AI was used.
Unrecognized or malformed co-author metadata stays unknown. Older reports
without this collection also stay unknown. Collected trailer names/emails and
commit bodies are never placed in the report, public preview or decoder.

### Collection and limits

Additive `language_activity` rows group repository, generic contributor,
language/file format, UTC committer year and co-authorship class. Observed row
bounds and at most twelve `monthly_changes` entries retain exact text counts.
Binary touches remain separate: binary-only rows show **Not measured** for
lines; mixed rows show measured text counts and binary touches.

Classification uses recorded filenames/paths and deterministic inventory
language/format rules, with an explicit unknown category. It reads no historical
blobs and does not require a file to exist today. Renames count once under the
destination filename, including cross-language renames; deletions use the deleted
filename. Merge file diffs are omitted under the existing Git policy.

`language_activity_coverage` describes classification/history status, unknown
formats, the 100,000-row cap and omitted counts. Retained rows plus omitted
counters reconcile with observed totals. Added/removed text includes blank and
comment lines, so thousands of changed text lines differ from current nonblank
KLOC. Detailed contributor rows remain local; see the separate
[public benchmark proposal](PUBLIC_BENCHMARKS_PROPOSAL.md).

## GitHub handles without guessing

Handle lookup is opt-in. It recognizes strict github.com origins and asks the
GitHub commit API for an account association on a matching sample commit SHA.
It sends repository coordinates and sample SHAs, not source or author searches.
An existing `GITHUB_TOKEN` or `GH_TOKEN` can authorize private repositories; no
token is written to a report or decoder. Lookup caps are 100 requests, 60 seconds
overall, eight seconds per request and a 1 MiB response limit. Missing accounts,
conflicting associations, non-GitHub origins and inaccessible metadata remain
unresolved/ambiguous. A GitHub association does not verify who wrote the code or
a commit signature.

Alternatively, `--developer-handle-mapping PRIVATE_MAPPING.json` accepts an
explicit mapping of canonical Git identity to handle:

```json
{
  "format_version": 1,
  "mappings": [
    {"name": "Example Author", "email": "author@example.invalid", "github_handle": "example-handle"}
  ]
}
```

This private input also stays outside the scanned root/report directory. Exact
trimmed, case-insensitive name/email pairs are matched to the current collection.
Unobserved identities are ignored, conflicts are rejected, and generic-ID-only
mapping files are rejected because numbers from a prior scan could identify a
different author. No account is guessed from an email local part or author name.

## Ainstein verification — 2026-12-01

Fresh read-only history collected 10 author accounts across seven completed
repositories: 1,390 repository-commit records, 7,859 file-change entries, 125
monthly records, 29 repository/contributor records and 348 contributor/area
records. Per-area commit totals overlap as documented. The developer collection
is paired with the existing source-analysis snapshot; its own collection time
is shown separately rather than implying the source/advisory scan was rerun.

All seven remotes are Azure DevOps. The private decoder therefore contains the
recorded Git identities with ten unresolved GitHub handles; it does not infer
cross-provider account links. Explicit identity-to-handle mappings can supply
those links in a subsequent export.
