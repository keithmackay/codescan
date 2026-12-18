"""Synthetic, local SQLite sizing for the proposed benchmark service.

No target files, credentials, network, cloud accounts or production databases are
read. Sizes include SQLite table/index pages, not Cloudflare replication/backups.
Run with Python 3.11+; output is a repeatable estimate, never a D1 measurement.
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import tempfile
from pathlib import Path

SCHEMA = """
PRAGMA page_size=4096;
CREATE TABLE snapshots (
 id INTEGER PRIMARY KEY, submission_token TEXT NOT NULL UNIQUE,
 period TEXT NOT NULL, summary_json TEXT NOT NULL
);
CREATE INDEX snapshot_period ON snapshots(period);
CREATE TABLE package_versions (
 id INTEGER PRIMARY KEY, ecosystem TEXT NOT NULL, name TEXT NOT NULL,
 observed_version TEXT NOT NULL,
 UNIQUE(ecosystem,name,observed_version)
);
CREATE TABLE package_baselines (
 id INTEGER PRIMARY KEY, ecosystem TEXT NOT NULL, name TEXT NOT NULL,
 period TEXT NOT NULL, latest_stable TEXT, source TEXT NOT NULL, status TEXT NOT NULL,
 UNIQUE(ecosystem,name,period)
);
CREATE TABLE dependencies (
 snapshot_id INTEGER NOT NULL, version_id INTEGER NOT NULL, baseline_id INTEGER NOT NULL,
 relationship TEXT NOT NULL, scope TEXT NOT NULL, observation_state TEXT NOT NULL,
 PRIMARY KEY(snapshot_id,version_id)
) WITHOUT ROWID;
CREATE INDEX dependency_version ON dependencies(version_id,snapshot_id);
CREATE TABLE advisories (
 id INTEGER PRIMARY KEY, cve TEXT NOT NULL UNIQUE, severity TEXT NOT NULL,
 source TEXT NOT NULL, modified_period TEXT NOT NULL
);
CREATE TABLE version_advisories (
 version_id INTEGER NOT NULL, advisory_id INTEGER NOT NULL,
 match_state TEXT NOT NULL, checked_period TEXT NOT NULL,
 PRIMARY KEY(version_id,advisory_id)
) WITHOUT ROWID;
CREATE INDEX advisory_version ON version_advisories(advisory_id,version_id);
"""


def synthetic_summary(project: int, year: int) -> str:
    """Representative coarse metrics; all values and project IDs are invented."""
    return json.dumps(
        {
            "schema": "proposal-v1",
            "profile": "static-plus-advisories",
            "codespyglass_version": "0.1.0",
            "size_band_kloc": "100-250",
            "developer_count_band": "10-19",
            "languages": [
                {"language": language, "share_percent": share, "parser_coverage": "90-100%"}
                for language, share in [("TypeScript", 60), ("C#", 30), ("Other", 10)]
            ],
            "quality": [
                {
                    "metric_id": f"metric-{i:02d}",
                    "definition": "1.0",
                    "rating": (project + i + year) % 5 + 1,
                    "state": "measured",
                    "coverage_band": "90-100%",
                }
                for i in range(20)
            ],
            "history": {"years_band": "3-5", "partial": False},
            "runtime": {"local_seconds_band": "30-60", "hardware": "unknown"},
            "coverage": {"state": "unknown", "artifact_selected": False},
        },
        separators=(",", ":"),
        sort_keys=True,
    )


def measure(
    packages: int, sample_projects: int, years: int, reuse: float, directory: Path
) -> dict[str, int | float]:
    database = directory / f"sample-{packages}-{years}-{reuse}.sqlite"
    db = sqlite3.connect(database)
    db.executescript(SCHEMA)
    shared = int(packages * reuse)
    version_ids: dict[tuple[str, str], int] = {}
    baseline_ids: dict[tuple[str, int], int] = {}
    for project in range(sample_projects):
        for year_index in range(years):
            year = 2026 + year_index
            snapshot = db.execute(
                "INSERT INTO snapshots(submission_token,period,summary_json) VALUES(?,?,?)",
                (f"{project:016x}{year_index:016x}", str(year), synthetic_summary(project, year)),
            ).lastrowid
            dependencies = []
            for slot in range(packages):
                # 75%-shared default; remaining public coordinates are project-specific.
                name = (
                    f"@synthetic-community/package-{slot:05d}"
                    if slot < shared
                    else f"synthetic-public-library-{project:06d}-{slot:05d}"
                )
                # One quarter of versions change per annual observation.
                major = 1 + (year_index if slot % 4 == 0 else 0)
                version = f"{major}.12.34"
                key = (name, version)
                if key not in version_ids:
                    version_id = db.execute(
                        "INSERT INTO package_versions(ecosystem,name,observed_version) VALUES(?,?,?)",
                        ("npm", name, version),
                    ).lastrowid
                    assert version_id is not None
                    version_ids[key] = version_id
                    if slot % 20 == 0:
                        db.execute(
                            "INSERT OR IGNORE INTO advisories(id,cve,severity,source,modified_period) VALUES(?,?,?,?,?)",
                            (slot + 1, f"CVE-2026-{10000 + slot}", "HIGH", "OSV", str(year)),
                        )
                        db.execute(
                            "INSERT INTO version_advisories VALUES(?,?,?,?)",
                            (version_id, slot + 1, "version_match", str(year)),
                        )
                baseline_key = (name, year)
                if baseline_key not in baseline_ids:
                    baseline_id = db.execute(
                        "INSERT INTO package_baselines(ecosystem,name,period,latest_stable,source,status) VALUES(?,?,?,?,?,?)",
                        ("npm", name, str(year), "5.12.34", "public_registry", "known"),
                    ).lastrowid
                    assert baseline_id is not None
                    baseline_ids[baseline_key] = baseline_id
                dependencies.append(
                    (
                        snapshot,
                        version_ids[key],
                        baseline_ids[baseline_key],
                        "transitive",
                        "unknown",
                        "exact_version",
                    )
                )
            db.executemany("INSERT INTO dependencies VALUES(?,?,?,?,?,?)", dependencies)
    db.commit()
    db.execute("VACUUM")
    pages = db.execute("PRAGMA page_count").fetchone()[0]
    page_size = db.execute("PRAGMA page_size").fetchone()[0]
    counts = {
        table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for table in (
            "snapshots",
            "package_versions",
            "package_baselines",
            "dependencies",
            "advisories",
            "version_advisories",
        )
    }
    db.close()
    measured = pages * page_size
    retained_bytes_per_project = measured / sample_projects
    # Reserve 30% for schema/catalog growth, moderation, releases and nonuniform pages.
    one_db_budget = 500_000_000 * 0.7
    account_budget = 5_000_000_000 * 0.7
    # One table + one reverse-index write for each dependency. New catalog entries
    # add a table + unique-index write, as does a new package baseline.
    # Matching new versions add two writes (5%).
    warm_writes = 3 + 2 * packages
    cold_writes = warm_writes + 4 * packages + 2 * math.ceil(packages * 0.05)
    return {
        "packages_per_snapshot": packages,
        "retained_annual_snapshots": years,
        "sample_projects": sample_projects,
        "shared_coordinate_fraction": reuse,
        "measured_sqlite_bytes": measured,
        "retained_bytes_per_project": round(retained_bytes_per_project, 1),
        "snapshots_rows": counts["snapshots"],
        "catalog_version_rows": counts["package_versions"],
        "baseline_rows": counts["package_baselines"],
        "dependency_rows": counts["dependencies"],
        "advisory_rows": counts["advisories"],
        "version_match_rows": counts["version_advisories"],
        "projects_one_free_database_at_70_percent": int(
            one_db_budget // retained_bytes_per_project
        ),
        "projects_ten_free_databases_at_70_percent": int(
            account_budget // retained_bytes_per_project
        ),
        "modeled_warm_writes_per_snapshot": warm_writes,
        "modeled_cold_writes_per_snapshot": cold_writes,
        "warm_snapshots_per_day_at_80_percent_write_quota": 80_000 // warm_writes,
        "cold_snapshots_per_day_at_80_percent_write_quota": 80_000 // cold_writes,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample-projects", type=int, default=100)
    parser.add_argument("--packages", nargs="+", type=int, default=[100, 500, 1500, 2000])
    parser.add_argument("--retained-years", nargs="+", type=int, default=[1, 3])
    parser.add_argument("--reuse", nargs="+", type=float, default=[0.75])
    args = parser.parse_args()
    if not 1 <= args.sample_projects <= 1000:
        parser.error("sample-projects must be 1..1000")
    if any(value < 0 or value > 10_000 for value in args.packages):
        parser.error("packages must be 0..10000")
    if any(value < 1 or value > 10 for value in args.retained_years):
        parser.error("retained-years must be 1..10")
    if any(not math.isfinite(value) or value < 0 or value > 1 for value in args.reuse):
        parser.error("reuse must be 0..1")
    with tempfile.TemporaryDirectory(prefix="codespyglass-synthetic-capacity-") as folder:
        measurements = [
            measure(packages, args.sample_projects, years, reuse, Path(folder))
            for reuse in args.reuse
            for years in args.retained_years
            for packages in args.packages
        ]
    print(
        json.dumps(
            {
                "method": "local synthetic SQLite; no Cloudflare account or project data",
                "sqlite_version": sqlite3.sqlite_version,
                "storage_headroom_percent": 30,
                "daily_write_headroom_percent": 20,
                "measurements": measurements,
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
