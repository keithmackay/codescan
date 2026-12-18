# Quarterly delivery-work mix

CodeSpyglass can create a local, read-only quarterly mix of commits classified as
**Innovation**, **KTLO**, **Maintenance**, or **Unknown**. A commit is Unknown
until a reviewer assigns a category in the private classification overlay.
This reviewed mix never infers purpose from `feat:`/`fix:` prefixes, file
paths, commit titles, line counts, or author activity.

Separately, every `codespyglass scan` report with Git history now includes an
**estimated** work mix in the executive brief (tagged **Inferred**), which does
use those signals; see [Relation to the estimated work mix](#relation-to-the-estimated-work-mix-in-reporthtml).
The two do not feed each other's numbers except as described there.

## Run a report

List eligible commits and their current labels:

```text
codespyglass delivery commits /absolute/path/to/repository
```

Append a reviewed decision:

```text
codespyglass delivery classify /absolute/path/to/repository \
  --commit FULL_COMMIT_OBJECT_ID \
  --category Innovation \
  --reviewer reviewer-01 \
  --rationale "Approved product capability work."
```

Run the report for one or more explicitly selected local repositories:

```text
codespyglass delivery report /absolute/path/to/repository \
  --repository /absolute/path/to/another-repository \
  --output /absolute/path/to/delivery-report
```

The output contains `delivery.html` and `delivery.json`. It shows twelve
completed UTC calendar quarters and the current quarter separately. Unknown
stays in each denominator; empty, fully observed quarters show zero activity,
while capped, shallow, or unavailable history is labeled partial/unavailable.
The stacked chart and exact-count table do not estimate hours, effort, value,
productivity, capitalization, or innovation quality.

## Validate a tracker evidence contribution

Contributor packs use the versioned, normalized format in
`schemas/delivery-tracker-evidence-v1.schema.json`. Validate a pack before
submitting it:

```text
codespyglass delivery validate /absolute/path/to/tracker-evidence.json
```

This command reads one local regular file and makes no network requests or
credential lookups. It checks record shapes, units, timestamps, references,
duplicate IDs, bounded input size, and whether the pack labels snapshot versus
historical coverage honestly. The pack must contain normalized identifiers and
values only; do not include titles, comments, work-log prose, credentials, or
raw provider responses. This validates the evidence contract, not a live
provider adapter or the correctness of a provider's completeness claim.

## How commit labels are stored

The first classification creates a versioned JSON overlay under
`<CodeSpyglass user config>/delivery-work/<repository-id>.json`; an explicit
`--overlay` path can select a different private overlay. On POSIX, the overlay
and its newly created directories are owner-only. On Windows, it inherits the
user configuration folder's account ACL. Each event records the repository
identity digest, Git object format/OID, category, reviewer, rationale, UTC
decision time, taxonomy version, confidence, and the preceding event ID. Later
decisions append to that history; choosing Unknown withdraws an earlier label.

CodeSpyglass never creates Git tags or notes, checks out refs, fetches, or writes to
the assessed repository. The aggregate HTML/JSON omits repository IDs, commit
OIDs, author identities, subjects, paths, reviewer names, and rationales. Keep
the overlay private: it contains commit identifiers and reviewer-entered text.
Moving or recloning a repository can create a new repository identity, so
review the overlay path before treating it as a persistent cross-checkout map.

The default census follows the selected local HEAD, counts non-merge commits
with at least one changed path, and deduplicates exact Git object-format/OID
pairs across selected repositories. It excludes merges and empty/out-of-scope
commits from the denominator and records those exclusions. Shared objects with
conflicting repository-level reviews count once as Unknown in the aggregate.
Shallow history, collection caps, malformed data, and interrupted collection
remain visible as partial coverage. The local commit census is evidence of
recorded activity, not a complete account of work.

## Relation to the estimated work mix in report.html

The scan report's **Work mix** section
([EXECUTIVE_BRIEF.md](EXECUTIVE_BRIEF.md#work-mix-estimated-from-git-history))
is a rule-based estimate, not reviewed evidence:

- It shares this taxonomy's names where they mean the same thing: **Innovation**
  (new product capability), **KTLO** (fixes and reverts that keep current
  behaviour working) and **Maintenance** (refactoring, replacement or removal of
  existing code). It adds **Tests**, **Docs** and **Chores & tooling**
  (dependencies, CI/build configuration, vendored or generated files), which this
  reviewed mix treats as orthogonal traces rather than purposes, and
  **Unclassified**, the estimate's counterpart of Unknown. What is often called
  "maintenance" is KTLO plus Maintenance.
- It infers from commit-message conventions, subject words, the kinds of files
  changed, created files and the balance of added and deleted lines, and it is
  measured mainly in changed lines. None of that counts as evidence here: it
  never changes this command's Unknown policy, its quarterly chart or the
  overlay.
- When the default private overlay holds a reviewed label (Innovation, KTLO or
  Maintenance) for a commit, the estimate uses that label for the commit and its
  product files and says how many commits used one. It reads only the category
  per commit id; reviewer names and rationales are never read into the report,
  and an overlay given with `--overlay` elsewhere is not looked up.

## Scope still open

This first offline slice does not collect issue tracker data, infer verified
commit-to-ticket links, reconstruct historical estimates or work logs, compare
estimates with actuals, or provide application-level tracker breakdowns. The
offline evidence-pack contract and validator do not perform those integrations;
they remain separate D0–D8 gates in the [implementation plan](plans/DELIVERY_WORK_CLASSIFICATION_PLAN.md).
Current-only issue labels and unreviewed suggestions are not evidence for the
primary chart. See the [specification](specs/DELIVERY_WORK_CLASSIFICATION_SPEC.md)
for provider capabilities, provenance, limitations, and future acceptance
criteria.
