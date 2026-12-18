"""Build a local, allowlisted benchmark-sharing preview without network or I/O.

Only ``outgoing_payload`` is a candidate future submission. Selection in a local
preview is not consent to publish. Catalog entries are operator assertions, not
independent proof that a package/version exists in a public registry.
"""

from __future__ import annotations

import json
import math
import re
import uuid
from collections import Counter
from datetime import UTC, datetime
from functools import cache
from html import escape
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from codespyglass.discovery import LANGUAGE_EXTENSIONS
from codespyglass.languages.registry import PACK_IDS
from codespyglass.legacy_names import results_version
from codespyglass.priorities import build_priority_assessments

MAX_SOURCE_BYTES = 100 * 1024 * 1024
MAX_CATALOG_BYTES = 5 * 1024 * 1024
MAX_DEPENDENCIES = 20_000
MAX_CATALOG_PACKAGES = 10_000
MAX_FILES = 100_000
_ECOSYSTEMS = {"cargo", "go", "maven", "npm", "nuget", "pypi", "rubygems"}
_VERSION = re.compile(r"v?[0-9]+(?:\.[0-9A-Za-z-]+)*(?:[-+][0-9A-Za-z.-]+)?\Z", re.ASCII)
_NUMERIC_VERSION = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}\Z", re.ASCII)
_CVE = re.compile(r"CVE-[0-9]{4}-[0-9]{4,12}\Z", re.ASCII)
_STATUS = {"completed", "partial", "failed", "skipped"}
_REGISTRIES = {
    "cargo": {"crates.io", "index.crates.io"},
    "go": {"proxy.golang.org"},
    "maven": {"repo.maven.apache.org", "repo1.maven.org"},
    "npm": {"registry.npmjs.org"},
    "nuget": {"api.nuget.org"},
    "pypi": {"pypi.org"},
    "rubygems": {"rubygems.org"},
}
_LANGUAGES = set(LANGUAGE_EXTENSIONS.values()) | {
    "C",
    "C++",
    "HTML",
    "XML",
    "CSS",
    "SCSS",
    "Sass",
    "Less",
    "JSON",
    "YAML",
    "TOML",
    "Markdown",
    "Text",
    "CSV",
    "SVG",
    "Razor",
    "Vue",
    "Svelte",
    "Dockerfile",
    "Terraform / HCL",
    "HCL",
    "SQL",
    "GraphQL",
    "Protocol Buffers",
    "Other",
}


class BenchmarkPreviewError(ValueError):
    """The input cannot safely produce an unambiguous local sharing preview."""


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise BenchmarkPreviewError("Duplicate JSON fields are not accepted.")
        result[key] = value
    return result


def _nonfinite(value: str) -> None:
    raise BenchmarkPreviewError("Non-finite JSON numbers are not accepted.")


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise BenchmarkPreviewError("Non-finite JSON numbers are not accepted.")
    return number


def _load(source: str, maximum: int, kind: str) -> dict[str, Any]:
    if not isinstance(source, str) or len(source.encode("utf-8", errors="replace")) > maximum:
        raise BenchmarkPreviewError(f"The {kind} exceeds its input size limit.")
    try:
        value = json.loads(
            source,
            object_pairs_hook=_pairs,
            parse_constant=_nonfinite,
            parse_float=_finite_float,
        )
        pending = [(value, 0)]
        visited = 0
        while pending:
            node, depth = pending.pop()
            visited += 1
            if depth > 64 or visited > 3_000_000:
                raise BenchmarkPreviewError("JSON structural limit exceeded.")
            if isinstance(node, dict):
                pending.extend((child, depth + 1) for child in node.values())
            elif isinstance(node, list):
                pending.extend((child, depth + 1) for child in node)
    except (ValueError, RecursionError, UnicodeError) as exc:
        raise BenchmarkPreviewError(f"The {kind} must contain valid, unambiguous JSON.") from exc
    if not isinstance(value, dict):
        raise BenchmarkPreviewError(f"The {kind} must be a JSON object.")
    return value


def _records(value: Any, limit: int, field: str) -> list[dict[str, Any]]:
    if (
        not isinstance(value, list)
        or len(value) > limit
        or any(not isinstance(r, dict) for r in value)
    ):
        raise BenchmarkPreviewError(f"Invalid or oversized {field} records.")
    return value


def _integer(value: Any, field: str) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not 0 <= value <= 10**12:
        raise BenchmarkPreviewError(f"Invalid numeric {field} measurement.")
    return value


def _band(value: float | None, boundaries: list[int], suffix: str = "") -> str | None:
    if value is None:
        return None
    previous = 0
    for boundary in boundaries:
        if value < boundary:
            return f"{previous}-{boundary}{suffix}"
        previous = boundary
    return f"{previous}+{suffix}"


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _check_status(analyzers: list[dict[str, Any]], name: str) -> str:
    statuses = [row.get("status") for row in analyzers if row.get("name") == name]
    if not statuses or any(
        not isinstance(value, str) or value not in _STATUS for value in statuses
    ):
        return "unknown"
    first = statuses[0]
    return (
        first if isinstance(first, str) and all(value == first for value in statuses) else "unknown"
    )


def _utc(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.utcoffset() is None or not 1970 <= parsed.year <= 2100:
            return None
        return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")
    except (ValueError, OverflowError):
        return None


@cache
def _known_metrics() -> frozenset[str]:
    return frozenset(row.metric_id for row in build_priority_assessments())


def _numeric_version(value: Any) -> str | None:
    return value if isinstance(value, str) and _NUMERIC_VERSION.fullmatch(value) else None


def _core(source: dict[str, Any]) -> dict[str, Any]:
    inventory_available = "files" in source
    files = _records(source.get("files", []), MAX_FILES, "file inventory")
    language_totals: Counter[str] = Counter()
    loc_total = 0
    for record in files:
        loc = _integer(record.get("loc"), "nonblank lines")
        if loc is None:
            raise BenchmarkPreviewError("File inventory has an unknown line count.")
        loc_total += loc
        raw_language = record.get("file_format", record.get("language"))
        language = (
            raw_language
            if isinstance(raw_language, str) and raw_language in _LANGUAGES
            else "Other"
        )
        language_totals[language] += loc
    # Five-point largest-remainder allocation keeps rounded shares at 100%.
    shares = (
        {name: math.floor(count * 20 / loc_total) for name, count in language_totals.items()}
        if loc_total
        else {}
    )
    if loc_total:
        remaining = 20 - sum(shares.values())
        order = sorted(
            shares,
            key=lambda name: (-(language_totals[name] * 20 / loc_total - shares[name]), name),
        )
        for name in order[:remaining]:
            shares[name] += 1
    languages = [
        {"language": name, "share_percent": count * 5}
        for name, count in sorted(shares.items())
        if count
    ]
    scope = _mapping(source.get("scope"))
    profile = scope.get("analysis_profile")
    developer = _mapping(source.get("developer_activity"))
    totals = _mapping(developer.get("totals"))
    contributors = _integer(totals.get("developers"), "contributor count")
    commits = _integer(totals.get("commits"), "observed commits")
    history_measured = (
        isinstance(developer.get("status"), str)
        and developer.get("status") in {"completed", "partial"}
        and commits is not None
    )
    assessments = _records(source.get("priority_assessments", []), 10_000, "priority")
    metrics: dict[str, dict[str, Any]] = {}
    for row in assessments:
        metric_id = row.get("metric_id")
        if not isinstance(metric_id, str) or metric_id not in _known_metrics():
            continue
        level = row.get("level")
        if level is not None and (type(level) is not int or level not in {1, 2, 3, 4, 5}):
            raise BenchmarkPreviewError("Invalid metric rating.")
        confidence = row.get("confidence")
        metric = {
            "metric_id": metric_id,
            "level": level,
            "confidence": confidence
            if isinstance(confidence, str) and confidence in {"high", "medium", "low", "unknown"}
            else "unknown",
        }
        if metric_id in metrics and metric != metrics[metric_id]:
            raise BenchmarkPreviewError("Conflicting metric ratings.")
        metrics[metric_id] = metric
    analyzers = _records(source.get("analyzers", []), 10_000, "analyzer")
    inventory_status = _check_status(analyzers, "inventory")
    inventory_measured = inventory_available and (bool(files) or inventory_status == "completed")
    analyzer_counts = dict.fromkeys(["completed", "partial", "failed", "skipped", "unknown"], 0)
    for row in analyzers:
        state = row.get("status")
        analyzer_counts[state if isinstance(state, str) and state in _STATUS else "unknown"] += 1
    findings = _records(source.get("findings", []), 100_000, "finding")
    test_check = _check_status(analyzers, "tests_docs_discovery") == "completed"
    artifact_present = any(row.get("id") == "COVERAGE-ARTIFACT-001" for row in findings)
    timing_source = _mapping(source.get("scan_timing"))
    durations = {}
    for field in [
        "collection_seconds",
        "local_analysis_seconds",
        "advisory_license_seconds",
        "optional_static_tools_seconds",
    ]:
        value = timing_source.get(field) if timing_source.get("version") == "1.0" else None
        if value is not None and (
            type(value) not in {int, float} or not math.isfinite(value) or not 0 <= value <= 10**9
        ):
            raise BenchmarkPreviewError("Invalid scan timing measurement.")
        durations[field + "_band"] = _band(value, [1, 10, 30, 60, 300, 1800], "s")
    environment = _mapping(timing_source.get("environment"))
    system, architecture = environment.get("os"), environment.get("architecture")
    cpu_count = _integer(environment.get("logical_cpu_count"), "CPU count")
    packs = []
    for row in _records(
        _mapping(source.get("language_analysis")).get("packs", []), 1000, "language pack"
    ):
        identifier = row.get("id")
        if isinstance(identifier, str) and identifier in PACK_IDS:
            packs.append({"id": identifier, "version": _numeric_version(row.get("version"))})
    stamp = _utc(source.get("finished_at"))
    return {
        "definitions": {
            "codespyglass_version": _numeric_version(results_version(source)),
            "priority_contract_version": _numeric_version(
                source.get("priority_assessment_contract_version")
            ),
            "language_contract_version": _numeric_version(
                _mapping(source.get("language_analysis")).get("contract_version")
            ),
            "pack_versions": sorted(packs, key=lambda row: row["id"]),
            "line_unit": "1000_nonblank_lines",
            "language_share_rounding_percent": 5,
        },
        "project": {
            "observation_year": int(stamp[:4]) if stamp else None,
            "profile": profile
            if isinstance(profile, str) and profile in {"full", "custom", "minimal"}
            else "unknown",
            "size_kloc_band": _band(
                loc_total / 1000 if inventory_measured else None, [1, 10, 50, 100, 250, 500, 1000]
            ),
            "file_count_band": _band(
                len(files) if inventory_measured else None, [10, 100, 1000, 10000, 100000]
            ),
            "inventory_status": inventory_status,
            "contributor_count_band": _band(
                contributors if history_measured else None, [1, 5, 10, 20, 50, 100]
            ),
            "history_additions_band": _band(
                _integer(totals.get("additions"), "added lines") if history_measured else None,
                [1000, 10000, 100000, 1000000],
            ),
            "history_deletions_band": _band(
                _integer(totals.get("deletions"), "removed lines") if history_measured else None,
                [1000, 10000, 100000, 1000000],
            ),
            "history_status": developer.get("status")
            if isinstance(developer.get("status"), str) and developer.get("status") in _STATUS
            else "unknown",
        },
        "languages": languages,
        "quality": [metrics[key] for key in sorted(metrics)],
        "analysis_status": analyzer_counts,
        "test_coverage": {
            "artifact_present": True if artifact_present else False if test_check else None,
            "percentage": None,
        },
        "timing": {
            **durations,
            "os": system
            if isinstance(system, str) and system in {"Darwin", "Linux", "Windows"}
            else "unknown",
            "architecture": "arm64"
            if isinstance(architecture, str) and architecture in {"arm64", "aarch64"}
            else "x86_64"
            if isinstance(architecture, str) and architecture in {"x86_64", "AMD64"}
            else "unknown",
            "logical_cpu_count_band": _band(cpu_count, [3, 9, 33]),
            "hardware_comparability": "uncontrolled",
        },
    }


def _ecosystem(value: Any) -> str | None:
    lowered = value.casefold() if isinstance(value, str) else ""
    lowered = "cargo" if lowered == "crates.io" else lowered
    return lowered if lowered in _ECOSYSTEMS else None


def _package_name(ecosystem: str, value: Any) -> str | None:
    if not isinstance(value, str) or not 1 <= len(value) <= 214:
        return None
    if ecosystem == "npm":
        valid = re.fullmatch(r"(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*", value, re.ASCII)
    elif ecosystem == "maven":
        valid = re.fullmatch(r"[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+", value, re.ASCII)
    elif ecosystem == "go":
        valid = re.fullmatch(r"[a-z0-9][a-z0-9.-]+/[A-Za-z0-9_~./-]+", value, re.ASCII)
        if any(part in {"", ".", ".."} for part in value.split("/")):
            return None
    else:
        valid = re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value, re.ASCII)
    if not valid or ".." in value:
        return None
    return (
        re.sub(r"[-_.]+", "-", value).lower()
        if ecosystem == "pypi"
        else value.lower()
        if ecosystem == "nuget"
        else value
    )


def _version(value: Any) -> str | None:
    return (
        value
        if isinstance(value, str) and 1 <= len(value) <= 128 and _VERSION.fullmatch(value)
        else None
    )


def _provider(ecosystem: str, value: Any) -> str | None:
    if (
        not isinstance(value, str)
        or len(value) > 2048
        or any(ord(c) < 33 or ord(c) > 126 for c in value)
    ):
        return None
    try:
        parsed = urlsplit(value)
        decoded = unquote(parsed.path)
        if (
            parsed.scheme != "https"
            or parsed.username
            or parsed.password
            or parsed.port not in {None, 443}
            or parsed.query
            or parsed.fragment
            or "\\" in decoded
            or any(ord(c) < 32 for c in decoded)
            or any(part in {".", ".."} for part in decoded.split("/"))
        ):
            return None
        if parsed.hostname in {"deps.dev", "api.deps.dev"}:
            return "deps.dev"
        if parsed.hostname in _REGISTRIES[ecosystem]:
            return ecosystem + "_registry"
    except ValueError:
        return None
    return None


def _catalog(source: str | None) -> dict[tuple[str, str, str], dict[str, Any]]:
    if source is None:
        raise BenchmarkPreviewError("Library sharing requires an explicit public-package catalog.")
    data = _load(source, MAX_CATALOG_BYTES, "public-library catalog")
    if data.get("version") != "1.0" or set(data) != {"version", "packages"}:
        raise BenchmarkPreviewError("Unsupported or malformed public-library catalog.")
    rows = _records(data.get("packages"), MAX_CATALOG_PACKAGES, "public-library catalog")
    result: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        if set(row) != {
            "ecosystem",
            "name",
            "observed_versions",
            "reference_version",
            "reference_kind",
            "checked_at",
            "source_url",
        }:
            raise BenchmarkPreviewError("Invalid public-library catalog fields.")
        ecosystem = _ecosystem(row.get("ecosystem"))
        name = _package_name(ecosystem, row.get("name")) if ecosystem else None
        versions = row.get("observed_versions")
        reference = row.get("reference_version")
        reference_kind = row.get("reference_kind")
        stamp = _utc(row.get("checked_at"))
        provider = _provider(ecosystem, row.get("source_url")) if ecosystem else None
        if (
            not ecosystem
            or not name
            or not isinstance(versions, list)
            or not 1 <= len(versions) <= MAX_DEPENDENCIES
            or any(_version(v) is None for v in versions)
            or (reference is not None and _version(reference) is None)
            or not isinstance(reference_kind, str)
            or reference_kind not in {"registry_default", "latest_stable"}
            or not stamp
            or not provider
        ):
            raise BenchmarkPreviewError("Invalid public-library catalog assertion.")
        for version in versions:
            value = {
                "reference_version": reference,
                "reference_kind": reference_kind,
                "reference_as_of": stamp,
                "reference_provider": provider,
            }
            key = (ecosystem, name, version)
            if key in result and result[key] != value:
                raise BenchmarkPreviewError("Conflicting public-library catalog assertions.")
            result[key] = value
            if len(result) > MAX_DEPENDENCIES:
                raise BenchmarkPreviewError(
                    "Public-library catalog has too many version assertions."
                )
    return result


def _libraries(
    source: dict[str, Any], catalog: dict[tuple[str, str, str], dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    dependencies = _records(source.get("dependencies", []), MAX_DEPENDENCIES, "dependency")
    vulnerabilities = _records(source.get("vulnerabilities", []), 100_000, "advisory")
    advisory_status = _check_status(
        _records(source.get("analyzers", []), 10_000, "analyzer"), "vulnerability_lookup"
    )
    matches: dict[tuple[str, str, str], dict[str, str]] = {}
    matches_without_cve: Counter[tuple[str, str, str]] = Counter()
    for row in vulnerabilities:
        ecosystem = _ecosystem(row.get("ecosystem"))
        name = _package_name(ecosystem, row.get("package")) if ecosystem else None
        version = _version(row.get("version"))
        severity = row.get("severity")
        severity = severity.casefold() if isinstance(severity, str) else ""
        if not ecosystem or not name or not version or severity not in {"critical", "high"}:
            continue
        ids = [row.get("advisory_id")]
        for field in ["cve_ids", "aliases"]:
            if isinstance(row.get(field), list):
                ids.extend(row[field][:1000])
        cves = {
            identifier.upper()
            for identifier in ids
            if isinstance(identifier, str) and _CVE.fullmatch(identifier.upper())
        }
        if not cves:
            matches_without_cve[(ecosystem, name, version)] += 1
        for cve in cves:
            values = matches.setdefault((ecosystem, name, version), {})
            if values.get(cve) != "critical":
                values[cve] = severity
    exported: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    counters = {
        "dependency_records_considered": len(dependencies),
        "excluded_nonexact_or_unsupported": 0,
        "excluded_without_catalog_assertion": 0,
        "duplicate_records_combined": 0,
        "included_library_records": 0,
    }
    for row in dependencies:
        ecosystem = _ecosystem(row.get("ecosystem"))
        name = _package_name(ecosystem, row.get("name")) if ecosystem else None
        raw_version = row.get("version")
        kind = row.get("version_kind")
        if (
            ecosystem == "pypi"
            and kind == "declared"
            and isinstance(raw_version, str)
            and raw_version.startswith("==")
            and not raw_version.startswith("===")
        ):
            raw_version = raw_version[2:]
        version = _version(raw_version)
        if (
            not ecosystem
            or not name
            or not version
            or not isinstance(kind, str)
            or kind not in {"resolved", "declared"}
        ):
            counters["excluded_nonexact_or_unsupported"] += 1
            continue
        reference = catalog.get((ecosystem, name, version))
        if reference is None:
            counters["excluded_without_catalog_assertion"] += 1
            continue
        key = (ecosystem, name, version, kind)
        if key in exported:
            counters["duplicate_records_combined"] += 1
            continue
        reference_version = reference["reference_version"]
        exported[key] = {
            "ecosystem": ecosystem,
            "name": name,
            "observed_version": version,
            "version_kind": "resolved" if kind == "resolved" else "declared_exact",
            "directness": "unknown",
            "usage_scope": "unknown",
            "advisory_lookup_status": advisory_status,
            "critical_high_matches_without_cve": matches_without_cve[(ecosystem, name, version)],
            **reference,
            "comparison_state": "unknown"
            if reference_version is None
            else "same_as_reference"
            if version == reference_version
            else "different_from_reference",
            "advisory_matches": [
                {"cve_id": cve, "severity": severity}
                for cve, severity in sorted(matches.get((ecosystem, name, version), {}).items())
            ],
        }
    counters["included_library_records"] = len(exported)
    return [exported[key] for key in sorted(exported)], counters


def _manifest(payload: dict[str, Any]) -> list[dict[str, str]]:
    result = []
    meanings = {
        "submission_id": "A fresh random reference; it is not the scan or project identity.",
        "observation_year": "Calendar year only; exact project scan dates are excluded.",
        "size_kloc_band": "Observed size band; one KLOC means 1,000 nonblank lines. An incomplete inventory is not a full project size measurement.",
        "file_count_band": "Observed file count band; empty unavailable inventories stay unknown.",
        "inventory_status": "Status of the supplied file inventory check; partial or unavailable checks do not establish a complete project inventory.",
        "contributor_count_band": "Band of recorded Git author accounts, only when commit history was measured; it is not headcount.",
        "history_additions_band": "Observed added-line band; unavailable history remains unknown rather than zero.",
        "history_deletions_band": "Observed removed-line band; unavailable history remains unknown rather than zero.",
        "artifact_present": "True when a coverage artifact was found; false only after completed discovery, otherwise unknown.",
        "advisory_lookup_status": "Status of the supplied dependency-advisory lookup; empty matches do not establish safety when the lookup is incomplete or unavailable.",
        "reference_as_of": "Date of the operator-supplied public registry reference, not the project scan.",
        "advisory_matches": "Conditional version matches, not proof of exploitation or deployment.",
        "critical_high_matches_without_cve": "Number of matching supplied critical/high advisory records without a valid CVE ID. Records may repeat an advisory across sources; this is not a distinct vulnerability count.",
        "comparison_state": "String comparison with the dated reference; different does not mean outdated.",
    }

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict) and value:
            for key, child in value.items():
                walk(child, path + "." + key if path else key)
        elif isinstance(value, list) and value:
            for index, child in enumerate(value):
                walk(child, path + f"[{index}]")
        else:
            key = path.rsplit(".", 1)[-1]
            result.append(
                {
                    "field": path,
                    "meaning": meanings.get(
                        key, "Selected benchmark statistic: " + key.replace("_", " ") + "."
                    ),
                }
            )

    walk(payload, "")
    return result


def create_benchmark_preview(
    source: str, *, include_libraries: bool = False, library_catalog: str | None = None
) -> dict[str, Any]:
    """Return a local preview envelope; never publish, fetch, or write anything."""
    if type(include_libraries) is not bool:
        raise BenchmarkPreviewError("Library selection must be a boolean.")
    data = _load(source, MAX_SOURCE_BYTES, "scan result")
    if data.get("schema_version") != "1.0":
        raise BenchmarkPreviewError("Unsupported scan result schema.")
    if not include_libraries and library_catalog is not None:
        raise BenchmarkPreviewError("A library catalog requires explicit library selection.")
    payload: dict[str, Any] = {
        "version": "1.0",
        "submission_id": str(uuid.uuid4()),
        "selection": {"core_statistics": True, "public_library_inventory": include_libraries},
        "core": _core(data),
    }
    excluded: dict[str, int] | None = None
    if include_libraries:
        payload["libraries"], excluded = _libraries(data, _catalog(library_catalog))
    return {
        "version": "1.0",
        "publication_enabled": False,
        "outgoing_payload": payload,
        "field_manifest": _manifest(payload),
        "local_only": {
            "library_selection_counts": excluded,
            "catalog_assurance": "operator_assertion_not_independent_verification"
            if include_libraries
            else "not_selected",
            "notice": "Local preview only. No upload or publication occurred. Future sharing requires a separate explicit action and server-side validation.",
        },
    }


def render_benchmark_preview(preview: dict[str, Any]) -> str:
    """Render every selected payload field as escaped, standalone, offline HTML."""
    payload = preview.get("outgoing_payload")
    if not isinstance(payload, dict):
        raise BenchmarkPreviewError("The preview has no outgoing payload.")
    rows = []
    manifest = {row["field"]: row["meaning"] for row in _manifest(payload)}

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict) and value:
            for key, child in value.items():
                walk(child, path + "." + key if path else key)
        elif isinstance(value, list) and value:
            for index, child in enumerate(value):
                walk(child, path + f"[{index}]")
        else:
            display = (
                "Unknown / unavailable" if value is None else json.dumps(value, ensure_ascii=False)
            )
            rows.append(
                f"<tr><th scope='row'>{escape(path)}</th><td>{escape(manifest[path])}</td><td>{escape(display)}</td></tr>"
            )

    walk(payload, "")
    serialized = json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False)
    counts = _mapping(preview.get("local_only")).get("library_selection_counts")
    counts_html = ""
    if isinstance(counts, dict):
        counts_html = (
            "<h2>Local selection checks</h2><p>These counts are not in the outgoing payload.</p><ul>"
            + "".join(
                f"<li>{escape(str(key).replace('_', ' '))}: {escape(str(value))}</li>"
                for key, value in counts.items()
            )
            + "</ul>"
        )
    return (
        """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CodeSpyglass benchmark sharing preview</title><style>
body{font:16px/1.5 system-ui,sans-serif;color:#163047;background:#f4f7fa;margin:0}main{max-width:1200px;margin:auto;padding:1.4rem}h1{font-size:1.8rem}.notice{padding:1rem;border:2px solid #a86b15;background:#fff5df;border-radius:6px}.table-wrap{overflow:auto;background:white}table{border-collapse:collapse;width:100%;font-size:.88rem}th,td{border:1px solid #bdcad4;padding:.5rem;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{max-width:24rem}a{color:#005581;display:inline-block;padding:.4rem 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:white;padding:1rem}summary{cursor:pointer;padding:.5rem 0;min-height:24px}a:focus-visible,summary:focus-visible,[tabindex]:focus-visible{outline:3px solid #9b6000;outline-offset:3px}</style><main><h1>Benchmark sharing preview</h1><p class="notice"><strong>Nothing has been uploaded.</strong> This is a local preview, not permission to publish. Only the selected fields listed below are candidates for a future submission. The sharing service is not enabled.</p><p>Core statistics are coarsened. Detailed developer histories, names, source, paths, project names, scan IDs and credentials are excluded. Optional library records rely on an operator-supplied catalog assertion; no public-registry verification or version lookup occurred. A different reference version does not establish that a dependency is outdated or unsafe. Advisory entries are conditional version matches.</p>"""
        + counts_html
        + f"<p><a download='benchmark-contribution.json' href='data:application/json;charset=utf-8,{quote(serialized, safe='')}'>Download exactly the candidate outgoing JSON</a></p><h2>Every selected outgoing field</h2><div class='table-wrap' tabindex='0' role='group' aria-label='All selected outgoing fields'><table><caption>Complete field manifest and values, including every selected library record</caption><thead><tr><th scope='col'>Field</th><th scope='col'>Meaning</th><th scope='col'>Selected value</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div><details><summary>Read the exact outgoing JSON</summary><pre>{escape(serialized)}</pre></details></main></html>"
    )
