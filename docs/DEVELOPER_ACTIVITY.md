# Developer contribution evidence and private decoder

CodeScan can report a generic contributor roster, monthly commits, commits by
repository and the directory areas each contributor changed. The overall report
uses one alias namespace across selected repositories, including nested Git
repositories below a non-Git collection folder.

```shell
# Local analysis with generic labels; no seed or retained identity map
codescan scan PATH --minimal --developer-pseudonyms --report-layout overall --activity-view aggregate --output REPORT_DIR

# Add a separately generated private CSV decoder
codescan scan PATH --minimal --developer-decoder PRIVATE_DIR/decoder.csv --report-layout overall --activity-view aggregate --output REPORT_DIR

# Optional GitHub account association lookup for that private decoder
codescan scan PATH --minimal --developer-decoder PRIVATE_DIR/decoder.csv --resolve-github-handles --report-layout overall --activity-view aggregate --output REPORT_DIR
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
repositories, 10,000 commits per repository, 16 MiB Git output per repository,
20 seconds per command and 120 seconds overall, plus developer/record caps.
It does not fetch, execute project code, or read source contents for attribution.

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
