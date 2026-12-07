# Cloudflare benchmark hosting and capacity

Checked against Cloudflare's official documentation on **2026-12-04**. This is a
hosting proposal and local capacity estimate; no account resources were created
and no assessed project data was uploaded.

A free pilot looks feasible. Store restricted contribution summaries and public
library observations in **D1**, accept bounded opt-in submissions through a
**Worker**, and publish approved aggregate releases as static files on **Pages**
or Workers Static Assets. Do not expose the intake database or project-linked
package/version lists to public readers. The public site can be popular without
repeating database queries for every chart interaction.

## Current free allowances

| Service | Relevant allowance | Consequence for this design |
|---|---|---|
| D1 | 10 databases/account; 500 MB/database; 5 GB/account | Start with one database; the full account allowance requires partitioning across databases. Other D1 applications share the account allowance. |
| D1 queries | 5 million rows read/day; 100,000 rows written/day | Indexed queries and batch ingestion help; a query returning one number may still scan many rows. |
| Worker API | 100,000 dynamic requests/day; 10 ms CPU/invocation | Keep validation and ingestion small; process large snapshots in bounded chunks. |
| Pages | 500 builds/month; 20,000 files/site; 25 MiB/file on Free | Publish compact periodic cohort files, not a separate site/build per contributed project. |
| Static delivery | Static asset requests that do not invoke a Function are free and unlimited | Keep public chart filtering in the browser over approved release files. |
| R2 Standard, optional | 10 GB-month storage; 1 million Class A and 10 million Class B operations/month | Could hold compressed approved releases/archive objects later; unnecessary for the first D1/Pages pilot. |

[D1 limits](https://developers.cloudflare.com/d1/platform/limits/),
[D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/),
[Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/),
[Pages limits](https://developers.cloudflare.com/pages/platform/limits/),
[Pages static/function pricing](https://developers.cloudflare.com/pages/functions/pricing/),
[R2 pricing](https://developers.cloudflare.com/r2/pricing/).

D1 counts table and index storage. Inserts, updates and deletes consume written
rows; maintaining an index adds writes. Its Free query limits reset at midnight
UTC and exceeding them returns errors rather than unlimited free capacity.
Storage exhaustion blocks growth until cleanup or upgrade. Read the
[D1 usage definitions](https://developers.cloudflare.com/d1/platform/pricing/)
before equating requests with row operations.

R2's allowance is different: it requires an R2 subscription and usage can become
billable beyond the included allowance. It is not a hard zero-spend guarantee.
[R2 setup](https://developers.cloudflare.com/r2/get-started/). Worker CPU time
excludes time waiting on database/network calls; exceeding resource limits can
terminate a request. Large annual analysis jobs should run locally/offline and
upload only approved aggregate releases, rather than assuming the 10 ms free
Worker allowance will handle them. [Worker limits](https://developers.cloudflare.com/workers/platform/limits/).

## How many reviewed projects?

The answer depends more on **retained dependency observations and snapshots**
than on current code size. One thousand projects scanned once and the same
projects scanned monthly for five years are different storage commitments.

The checked-in [synthetic estimator](../tools/estimate_benchmark_capacity.py)
creates temporary local SQLite databases with real B-tree indexes, then measures
page count × page size after compaction. The recorded run used SQLite
3.54.1 with 4,096-byte pages; SQLite versions and schema choices can
change packing. It uses no real project data or network:

```shell
python tools/estimate_benchmark_capacity.py --reuse 0.75 0
```

The synthetic model includes a coarse project/quality summary, one observation
per distinct public package/version, deduplicated package-version and dated
current-version catalogs, and CVE/version-match catalog rows. It models 100
invented projects, 20 quality metrics, 5% of package slots with an advisory,
25% annual version turnover, and either 75% shared package coordinates or no
sharing. It does not store full reports, source, identities, commit rows or
credential results. All summary/catalog string lengths are assumptions.

Thirty percent of each storage quota is left unused for growth, moderation,
cohort releases, larger metadata and imperfect packing. The table below gives
rounded-down planning ranges from the two reuse scenarios. These are **local
SQLite projections, not measured Cloudflare capacity**. The exact deployed
schema must be remeasured; longer names, more baselines, fragmentation and more
indexes reduce capacity.

| Public package/version observations per project | Retained annual snapshots | Projects in one 500 MB database | Projects across ten databases |
|---:|---:|---:|---:|
| 100 | 1 | 9,710–21,150 | 97,100–211,500 |
| 500 | 1 | 2,150–5,390 | 21,590–53,970 |
| 1,500 | 1 | 720–1,870 | 7,290–18,790 |
| 2,000 | 1 | 540–1,410 | 5,470–14,150 |
| 100 | 3 | 3,890–7,860 | 38,920–78,610 |
| 500 | 3 | 870–2,020 | 8,720–20,210 |
| 1,500 | 3 | 290–700 | 2,960–7,030 |
| 2,000 | 3 | 220–530 | 2,220–5,300 |

Account figures assume ten balanced partitions and no other D1 usage. The two
ends are sensitivity cases, not confidence intervals. A practical initial target
is **1,000 projects with 500 public dependency versions and up to three retained
annual observations each**, subject to the actual ingestion and disclosure
review. Depending on catalog reuse, that example may need one or two free database
partitions. That leaves room for a measured pilot before relying on five-gigabyte
projections. Much larger projects or monthly retention need a lower project cap.

For annual state-of-play reports, keep an immutable contribution snapshot per
project/year or explicit observation period; do not overwrite the historical
version with today's version. Keep current-version and advisory reference data
separately, with their own observation dates. More frequent reference baselines
add catalog rows even if a project's dependencies do not change. Repeated scans
must replace the same private project/period observation or be explicitly
identified as a time series, so popular contributors do not dominate counts.

## Ingestion is likely the first practical limit

For a warm shared catalog, a snapshot writes roughly two dependency rows per
package: the observation and its reverse index. A cold catalog also creates
package-version and dated-baseline table/index entries and some advisory links.
The estimator reserves 20% of the daily 100,000-row budget for moderation,
updates, deletion/withdrawal, catalogs and aggregate maintenance:

| Package/version observations in one upload | Approx. warm-catalog uploads/day | Approx. cold-catalog uploads/day |
|---:|---:|---:|
| 100 | 394 | 130 |
| 500 | 79 | 26 |
| 1,500 | 26 | 8 |
| 2,000 | 19 | 6 |

These modeled counts are planning budgets, not D1 billing measurements. Foreign
keys, extra indexes, actual upserts, triggers and catalog-refresh frequency can
change them. A partial-new catalog falls between warm and cold. Chunks must be
idempotent: a failed upload cannot create a half-counted public contribution.
Do not promise all capacity can be loaded in one day. A thousand 500-package
snapshots can take weeks to ingest within these conservative free budgets.

A naive annual query scanning 1,000 × 500 observations reads about 500,000 rows
before joins. Repeating it ten times would consume the nominal five-million-row
daily allowance, while a small indexed query against approved precomputed
cohorts reads much less. Build fixed releases once, then serve static CSV/JSON
and charts. Monitor D1's actual `rows_read`, `rows_written` and storage metrics;
set application upload quotas below the service ceilings and stop accepting new
snapshots gracefully before exhaustion.

## Operational choices still needed

Choose the account owner, data location/requirements, retention, consent policy,
moderator access and deletion process before a real pilot. A Worker binding is
not a database row-security policy: separate public static assets from private
intake endpoints, authorize administrative paths, and keep secrets out of the
browser. Validate every submitted field server-side even after local preview.

Do not replicate the whole global advisory database into the pilot. Retain only
public package/version references needed for contributed observations plus the
relevant advisory references, and version the reference datasets. Registry/CVE
lookups and annual analysis should be cached/deduplicated, bounded, attributed
and kept outside the public request path. Unsupported version comparisons stay
unknown rather than implying a project is current or safe.

Free hosting is useful for an explicitly bounded pilot. It is not a guarantee
of unlimited production availability or a substitute for measured capacity,
authorization tests, moderation, backups and disclosure review. No paid upgrade,
R2 subscription or deployment has been performed.
