# Review exactly what benchmark sharing would include

CodeSpyglass can generate a **local preview** of proposed benchmark data. It does not
upload anything, create a Cloudflare database or record consent to publication.
Future sharing will require a separate explicit action. Normal advisory/license
network choices are unchanged.

```shell
codespyglass benchmarks preview REPORT_DIR/results.json --output PRIVATE_DIR/benchmark-preview.json
```

Open the sibling `benchmark-preview.html`. It lists every outgoing field, its
meaning and actual value, including unknowns. Its download is only the proposed
payload. The saved preview JSON is an envelope:

- `publication_enabled` is always `false`.
- `outgoing_payload` is the exact candidate data for a future submission.
- `field_manifest` describes every outgoing leaf field, including all array rows.
- `local_only` contains preview notices and excluded-library counts. These are
  outside the candidate payload.

Existing preview files are protected unless `--force` is supplied. Scan and
catalog inputs cannot be overwritten even with that flag. Outputs are created
with owner-only permissions where supported; previewing does not make a dataset
anonymous or establish permission to share it.

## Core fields

The candidate payload has `version`, a fresh random `submission_id`, and
`selection.core_statistics` / `selection.public_library_inventory` flags.
Selection means inclusion in this local preview, not agreement to publish it.

| Object | Exact included fields |
|---|---|
| `core.definitions` | `codespyglass_version`, `priority_contract_version`, `language_contract_version`, `pack_versions` (`id`, `version`), `line_unit`, `language_share_rounding_percent` |
| `core.project` | `observation_year`, `profile`, `size_kloc_band`, `file_count_band`, `contributor_count_band`, `history_additions_band`, `history_deletions_band`, `history_status`, `inventory_status` |
| `core.languages[]` | `language`, `share_percent` (rounded to five percentage points; shares may not total exactly 100) |
| `core.quality[]` | Known `metric_id`, `level` or null, `confidence`; no finding text or file locations |
| `core.analysis_status` | Counts of `completed`, `partial`, `failed`, `skipped`, `unknown` checks |
| `core.test_coverage` | `artifact_present`, `percentage` (currently null; supplied artifacts are not combined or treated as a project-wide measured percentage) |
| `core.timing` | Banded `collection_seconds_band`, `local_analysis_seconds_band`, `advisory_license_seconds_band`, `optional_static_tools_seconds_band`, `os`, `architecture`, `logical_cpu_count_band`, `hardware_comparability` |

Only recognized languages, metric IDs, profile/status values and validated
definition versions are retained. Unknown formats are combined into Other.
Unknown measurements stay null. Source project names, paths, commit IDs, exact
project timestamps, developer records, AI coauthor identities, source snippets,
private decoders and raw findings are excluded. New fields in a scan are not
automatically copied into a preview.

## Separately select public libraries

```shell
codespyglass benchmarks preview REPORT_DIR/results.json --output PRIVATE_DIR/benchmark-preview.json --include-libraries --library-catalog REVIEWED_PUBLIC_CATALOG.json
```

Both options are required to include libraries. The catalog is an explicit
operator assertion that each listed package and observed exact version is public.
The preview does not query a registry or independently verify that assertion.
Future ingestion must validate it independently. Private/internal, workspace,
file, git, URL, non-exact and uncatalogued coordinates stay excluded.
The current registry allowlist covers Cargo, Go, Maven, npm, NuGet, PyPI and
RubyGems. Other ecosystems remain excluded until their registry rules are
reviewed; local exclusion counts disclose the gap without naming private packages.

Catalog format:

```json
{
  "version": "1.0",
  "packages": [
    {
      "ecosystem": "pypi",
      "name": "requests",
      "observed_versions": ["2.31.0"],
      "reference_version": null,
      "reference_kind": "registry_default",
      "checked_at": "2026-12-04T00:00:00Z",
      "source_url": "https://pypi.org/pypi/requests/json"
    }
  ]
}
```

This illustrates the shape; it does not claim a current-version lookup was
performed. Replace its assertion/date with reviewed evidence. `reference_kind`
can be `registry_default` or `latest_stable`; those concepts are not interchangeable
across registries. Source URLs must use supported official registry/deps.dev
HTTPS origins; URLs themselves are not forwarded in the outgoing data.

Each included `libraries[]` row contains:

- `ecosystem`, `name`, `observed_version`, `version_kind`;
- `directness`, `usage_scope` (currently unknown because the normalized
  dependency inventory does not prove these relationships);
- `reference_version`, `reference_kind`, `reference_as_of`, `reference_provider`;
- `comparison_state`: `same_as_reference`, `different_from_reference` or `unknown`;
- `advisory_matches[]`: supplied `cve_id` and `severity` for exact package/version
  matches with critical/high labels.
- `advisory_lookup_status`: the recorded scan-level advisory check status;
  unknown, skipped, failed and partial checks remain distinguishable. It does
  not prove that every transitive dependency was resolved or queried.
- `critical_high_matches_without_cve`: matching supplied critical/high records
  without a valid CVE, so a known GHSA-only match does not disappear. This is a
  raw-record count; repeated records can count again and it is not a count of
  distinct vulnerabilities. Records with a valid CVE do not also enter it.

Different does not mean older, vulnerable, incompatible or in need of an
automatic major-version upgrade. Missing references remain unknown. No new
metadata lookup occurs while previewing. An empty advisory list does not mean a
clean scan; only existing selected-severity CVE matches are included. The
registry reference date is not an advisory lookup date. A future annual service
needs independent dated advisory catalogs/status to distinguish current
knowledge from what was known in the historical observation year. Zero/default
history counters from unavailable Git checks remain unknown, and incomplete
test discovery does not establish that no coverage artifact exists.

The library list is deduplicated across manifests and contains no project paths.
Combinations of public libraries can still identify a project, so review the
entire list. The proposed public service releases reviewed cohort aggregates,
not these individual project-linked rows. See the
[publication policy and future service](PUBLIC_BENCHMARKS_PROPOSAL.md) and
[Cloudflare capacity estimate](CLOUDFLARE_BENCHMARK_CAPACITY.md).
