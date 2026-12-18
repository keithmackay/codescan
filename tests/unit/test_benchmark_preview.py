"""The benchmark boundary exports only selected, typed and coarsened values."""

import json
from html import unescape
from html.parser import HTMLParser
from urllib.parse import unquote

import pytest

import codespyglass.benchmark_preview as benchmark
from codespyglass.benchmark_preview import (
    BenchmarkPreviewError,
    create_benchmark_preview,
    render_benchmark_preview,
)


def _source():
    return {
        "schema_version": "1.0",
        "scan_id": "PRIVATE_SCAN_ID",
        "root_label": "PRIVATE_COMPANY",
        "codespyglass_version": "0.1.0",
        "finished_at": "2026-12-04T12:34:56Z",
        "scope": {"analysis_profile": "custom", "exclude_patterns": ["PRIVATE_PATH"]},
        "files": [
            {"path": "PRIVATE_PATH/main.ts", "language": "TypeScript", "loc": 1500},
            {"path": "PRIVATE_PATH/styles.css", "file_format": "CSS", "loc": 500},
            {"path": "PRIVATE_PATH/unknown", "language": "PRIVATE_LANGUAGE", "loc": 1000},
        ],
        "priority_assessment_contract_version": "1.0",
        "priority_assessments": [
            {
                "metric_id": "security.secret_files",
                "level": 2,
                "confidence": "medium",
                "summary": "PRIVATE_SECRET",
            },
            {"metric_id": "PRIVATE_METRIC", "level": 1, "confidence": "high"},
        ],
        "findings": [
            {
                "id": "COVERAGE-ARTIFACT-001",
                "evidence": [{"path": "PRIVATE_COVERAGE", "detail": "93.2%"}],
            }
        ],
        "analyzers": [{"name": "PRIVATE_ANALYZER", "status": "completed"}],
        "language_analysis": {
            "contract_version": "2.0",
            "packs": [
                {"id": "typescript", "version": "1.0"},
                {"id": "PRIVATE_PACK", "version": "1.0"},
            ],
        },
        "developer_activity": {
            "status": "completed",
            "totals": {"developers": 12, "commits": 20, "additions": 12345, "deletions": 999},
            "developers": [{"id": "PRIVATE_DEV", "email": "PRIVATE_EMAIL", "name": "PRIVATE_NAME"}],
        },
        "scan_timing": {
            "version": "1.0",
            "collection_seconds": 80,
            "local_analysis_seconds": 54.2,
            "advisory_license_seconds": 20,
            "optional_static_tools_seconds": 5.8,
            "environment": {
                "os": "Darwin",
                "architecture": "arm64",
                "logical_cpu_count": 12,
                "hostname": "PRIVATE_HOST",
            },
        },
        "dependencies": [
            {
                "ecosystem": "npm",
                "name": "example-library",
                "version": "1.2.3",
                "version_kind": "resolved",
                "source_path": "PRIVATE_MANIFEST",
                "usage_scope": "runtime",
                "directness": "direct",
            }
        ],
        "vulnerabilities": [
            {
                "ecosystem": "npm",
                "package": "example-library",
                "version": "1.2.3",
                "advisory_id": "GHSA-abcd-abcd-abcd",
                "aliases": ["CVE-2026-12345"],
                "severity": "CRITICAL",
                "summary": "PRIVATE_ADVISORY",
            }
        ],
        "arbitrary": {"token": "PRIVATE_CREDENTIAL"},
    }


def _catalog():
    return {
        "version": "1.0",
        "packages": [
            {
                "ecosystem": "npm",
                "name": "example-library",
                "observed_versions": ["1.2.3"],
                "reference_version": "2.0.0",
                "reference_kind": "registry_default",
                "checked_at": "2026-12-01T10:00:00+00:00",
                "source_url": "https://registry.npmjs.org/example-library",
            }
        ],
    }


def _preview(source=None, catalog=None, include=False):
    return create_benchmark_preview(
        json.dumps(source or _source()),
        include_libraries=include,
        library_catalog=json.dumps(catalog) if catalog is not None else None,
    )


def test_default_boundary_has_no_library_identity_or_private_context_and_coarsens_statistics():
    preview = _preview()
    payload = preview["outgoing_payload"]
    assert not preview["publication_enabled"]
    assert "libraries" not in payload
    assert preview["local_only"]["library_selection_counts"] is None
    assert payload["submission_id"] != _preview()["outgoing_payload"]["submission_id"]
    text = json.dumps(preview) + render_benchmark_preview(preview)
    assert "PRIVATE_" not in text
    assert "example-library" not in text and "CVE-2026-12345" not in text
    assert "2026-12-04T12:34:56" not in text and "93.2" not in text
    core = payload["core"]
    assert core["project"]["observation_year"] == 2026
    assert core["project"]["size_kloc_band"] == "1-10"
    assert core["project"]["contributor_count_band"] == "10-20"
    assert core["timing"]["local_analysis_seconds_band"] == "30-60s"
    assert core["timing"]["logical_cpu_count_band"] == "9-33"
    assert core["test_coverage"] == {"artifact_present": True, "percentage": None}
    assert core["quality"] == [
        {"metric_id": "security.secret_files", "level": 2, "confidence": "medium"}
    ]
    assert sum(row["share_percent"] for row in core["languages"]) == 100
    assert all(row["share_percent"] % 5 == 0 for row in core["languages"])
    assert {row["language"] for row in core["languages"]} == {"TypeScript", "CSS", "Other"}


def test_explicit_library_assertions_export_only_matching_exact_versions_with_conditional_cves():
    source = _source()
    source["dependencies"] += [
        source["dependencies"][0].copy(),
        {
            "ecosystem": "npm",
            "name": "unasserted-package",
            "version": "1.0.0",
            "version_kind": "resolved",
        },
        {
            "ecosystem": "npm",
            "name": "example-library",
            "version": "^1.2.3",
            "version_kind": "declared",
        },
        {
            "ecosystem": "npm",
            "name": "PRIVATE_WORKSPACE",
            "version": "workspace:*",
            "version_kind": "non_registry",
        },
    ]
    source["vulnerabilities"] += [
        {
            "ecosystem": "npm",
            "package": "example-library",
            "version": "1.2.4",
            "advisory_id": "CVE-2026-9999",
            "severity": "HIGH",
        },
        {
            "ecosystem": "npm",
            "package": "another",
            "version": "1.2.3",
            "advisory_id": "CVE-2026-9998",
            "severity": "HIGH",
        },
        {
            "ecosystem": "npm",
            "package": "example-library",
            "version": "1.2.3",
            "advisory_id": "CVE-2026-9997",
            "severity": "LOW",
        },
        {
            "ecosystem": "npm",
            "package": "example-library",
            "version": "1.2.3",
            "advisory_id": "CVE-2026-12345",
            "severity": "HIGH",
        },
    ]
    preview = _preview(source, _catalog(), True)
    row = preview["outgoing_payload"]["libraries"][0]
    assert row["reference_provider"] == "npm_registry"
    assert row["reference_as_of"] == "2026-12-01T10:00:00Z"
    assert row["directness"] == row["usage_scope"] == "unknown"
    assert row["comparison_state"] == "different_from_reference"
    assert row["advisory_matches"] == [{"cve_id": "CVE-2026-12345", "severity": "critical"}]
    assert "outdated" not in json.dumps(row)
    assert len(preview["outgoing_payload"]["libraries"]) == 1
    counters = preview["local_only"]["library_selection_counts"]
    assert counters == {
        "dependency_records_considered": 5,
        "excluded_nonexact_or_unsupported": 2,
        "excluded_without_catalog_assertion": 1,
        "duplicate_records_combined": 1,
        "included_library_records": 1,
    }
    assert "PRIVATE_" not in json.dumps(preview)
    assert "https://registry.npmjs.org" not in json.dumps(preview)
    assert "unasserted-package" not in json.dumps(preview)


@pytest.mark.parametrize(
    "ecosystem,name,url",
    [
        ("cargo", "example", "https://crates.io/api/v1/crates/example"),
        ("go", "example.org/example", "https://proxy.golang.org/example.org/example/@v/list"),
        ("maven", "org.example:example", "https://repo.maven.apache.org/maven2/org/example"),
        ("npm", "@example/example", "https://registry.npmjs.org/@example/example"),
        ("nuget", "Example.Example", "https://api.nuget.org/v3/index.json"),
        ("pypi", "Example_Example", "https://pypi.org/pypi/example-example/json"),
        ("rubygems", "example", "https://rubygems.org/api/v1/gems/example.json"),
    ],
)
def test_reviewed_ecosystems_and_registry_providers_keep_exact_catalog_join(ecosystem, name, url):
    source = _source()
    source["dependencies"] = [
        {"ecosystem": ecosystem, "name": name, "version": "1.2.3", "version_kind": "resolved"}
    ]
    catalog = _catalog()
    catalog["packages"][0].update(
        ecosystem=ecosystem, name=name, source_url=url, reference_version="1.2.3"
    )
    row = _preview(source, catalog, True)["outgoing_payload"]["libraries"][0]
    assert row["comparison_state"] == "same_as_reference"
    assert row["ecosystem"] == ecosystem


def test_declared_exact_pypi_pin_and_unavailable_reference_are_explicit():
    source = _source()
    source["dependencies"] = [
        {
            "ecosystem": "pypi",
            "name": "Example_Example",
            "version": "==1.2.3",
            "version_kind": "declared",
        }
    ]
    catalog = _catalog()
    catalog["packages"][0].update(
        ecosystem="pypi",
        name="example-example",
        source_url="https://api.deps.dev/v3/systems/pypi",
        reference_version=None,
        reference_kind="latest_stable",
    )
    row = _preview(source, catalog, True)["outgoing_payload"]["libraries"][0]
    assert row["version_kind"] == "declared_exact"
    assert row["comparison_state"] == "unknown" and row["reference_version"] is None


@pytest.mark.parametrize(
    "url",
    [
        "http://registry.npmjs.org/example",
        "https://user:pass@registry.npmjs.org/example",
        "https://registry.npmjs.org:444/example",
        "https://registry.npmjs.org/example?token=PRIVATE_TOKEN",
        "https://registry.npmjs.org/example#secret",
        "https://registry.npmjs.org.evil.invalid/example",
        "https://registry.npmjs.org/../private",
        "https://registry.npmjs.org/%00",
        "file:///private/config",
        "https://pypi.org/project/example",
        "https://registry.npmjs.org/\\evil",
    ],
)
def test_invalid_untrusted_or_cross_ecosystem_urls_are_rejected_without_echo(url):
    catalog = _catalog()
    catalog["packages"][0]["source_url"] = url
    with pytest.raises(BenchmarkPreviewError) as exc:
        _preview(catalog=catalog, include=True)
    assert url not in str(exc.value)


@pytest.mark.parametrize(
    "field,value",
    [
        ("reference_version", "PRIVATE_CREDENTIAL"),
        ("observed_versions", ["file:../private"]),
        ("observed_versions", ["^1.2.3"]),
        ("checked_at", "2026-12-04"),
        ("checked_at", True),
        ("reference_kind", "PRIVATE_KIND"),
        ("reference_kind", {}),
        ("name", "../private"),
        ("ecosystem", "PRIVATE_ECOSYSTEM"),
    ],
)
def test_invalid_catalog_assertions_are_rejected(field, value):
    catalog = _catalog()
    catalog["packages"][0][field] = value
    with pytest.raises(BenchmarkPreviewError):
        _preview(catalog=catalog, include=True)


def test_catalog_requires_selection_and_selection_requires_catalog():
    with pytest.raises(BenchmarkPreviewError):
        _preview(include=True)
    with pytest.raises(BenchmarkPreviewError):
        _preview(catalog=_catalog())
    with pytest.raises(BenchmarkPreviewError):
        create_benchmark_preview(json.dumps(_source()), include_libraries=1)


@pytest.mark.parametrize(
    "source",
    [
        '{"schema_version":"1.0","files":[],"files":[]}',
        '{"schema_version":"1.0","ignored":NaN}',
        '{"schema_version":"1.0","ignored":Infinity}',
        '{"schema_version":"1.0","ignored":1e999}',
        "[]",
        "{bad",
        "{}",
    ],
)
def test_ambiguous_nonfinite_or_wrong_schema_json_fails_closed(source):
    with pytest.raises(BenchmarkPreviewError):
        create_benchmark_preview(source)


@pytest.mark.parametrize("field,value", [("loc", True), ("loc", -1), ("loc", 1.5), ("loc", None)])
def test_invalid_line_counts_do_not_become_valid_zero_measurements(field, value):
    source = _source()
    source["files"][0][field] = value
    with pytest.raises(BenchmarkPreviewError):
        _preview(source)


def test_unknown_measurements_stay_unknown_and_untrusted_enum_objects_never_escape():
    source = {
        "schema_version": "1.0",
        "scope": {"analysis_profile": {}},
        "priority_assessments": [
            {"metric_id": "security.secret_files", "level": None, "confidence": {"PRIVATE": "DATA"}}
        ],
        "developer_activity": {"status": {}},
        "scan_timing": {"version": "1.0", "environment": {"os": [], "architecture": {}}},
    }
    core = _preview(source)["outgoing_payload"]["core"]
    assert core["project"]["size_kloc_band"] is None
    assert core["project"]["file_count_band"] is None
    assert core["project"]["contributor_count_band"] is None
    assert core["test_coverage"]["artifact_present"] is None
    assert core["quality"][0]["level"] is None
    assert core["quality"][0]["confidence"] == "unknown"
    assert all(core["timing"][k] is None for k in core["timing"] if k.endswith("seconds_band"))


def test_metric_and_timing_boolean_numbers_are_rejected():
    source = _source()
    source["priority_assessments"][0]["level"] = True
    with pytest.raises(BenchmarkPreviewError):
        _preview(source)
    source = _source()
    source["scan_timing"]["local_analysis_seconds"] = True
    with pytest.raises(BenchmarkPreviewError):
        _preview(source)


def test_input_size_and_record_limits_are_enforced(monkeypatch):
    monkeypatch.setattr(benchmark, "MAX_SOURCE_BYTES", 10)
    with pytest.raises(BenchmarkPreviewError):
        _preview()
    monkeypatch.setattr(benchmark, "MAX_SOURCE_BYTES", 100000)
    monkeypatch.setattr(benchmark, "MAX_CATALOG_BYTES", 10)
    with pytest.raises(BenchmarkPreviewError):
        _preview(catalog=_catalog(), include=True)
    monkeypatch.setattr(benchmark, "MAX_CATALOG_BYTES", 100000)
    monkeypatch.setattr(benchmark, "MAX_DEPENDENCIES", 0)
    with pytest.raises(BenchmarkPreviewError):
        _preview(catalog=_catalog(), include=True)


@pytest.mark.parametrize(
    "statuses,expected",
    [
        ([], None),
        (["partial"], None),
        (["failed"], None),
        (["skipped"], None),
        (["completed"], "0-1"),
        (["completed", "failed"], None),
    ],
)
def test_empty_unavailable_inventory_does_not_establish_zero_size(statuses, expected):
    source = _source()
    source["files"] = []
    source["analyzers"] = [{"name": "inventory", "status": state} for state in statuses]
    project = _preview(source)["outgoing_payload"]["core"]["project"]
    assert project["size_kloc_band"] == expected
    assert project["file_count_band"] == ("0-10" if expected else None)
    assert project["inventory_status"] == (statuses[0] if len(set(statuses)) == 1 else "unknown")


def test_nonempty_partial_inventory_retains_observed_counts_with_exact_check_status():
    source = _source()
    source["analyzers"] = [{"name": "inventory", "status": "partial"}]
    project = _preview(source)["outgoing_payload"]["core"]["project"]
    assert project["size_kloc_band"] == "1-10"
    assert project["file_count_band"] == "0-10"
    assert project["inventory_status"] == "partial"


def test_missing_inventory_remains_unknown_even_with_inconsistent_completed_status():
    source = _source()
    source.pop("files")
    source["analyzers"] = [{"name": "inventory", "status": "completed"}]
    project = _preview(source)["outgoing_payload"]["core"]["project"]
    assert project["size_kloc_band"] is None
    assert project["file_count_band"] is None


class _HtmlAudit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.download = None

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        values = dict(attrs)
        if tag == "a" and values.get("download"):
            self.download = values["href"]


def test_html_has_complete_manifest_download_and_no_remote_resources_or_scripts():
    preview = _preview(catalog=_catalog(), include=True)
    rendered = render_benchmark_preview(preview)
    audit = _HtmlAudit()
    audit.feed(rendered)
    assert "script" not in audit.tags and "iframe" not in audit.tags and "img" not in audit.tags
    assert "Nothing has been uploaded" in rendered
    assert "operator-supplied catalog assertion" in rendered
    for row in preview["field_manifest"]:
        assert row["field"] in unescape(rendered)
    downloaded = json.loads(unquote(audit.download.split(",", 1)[1]))
    assert downloaded == preview["outgoing_payload"]
    assert "local_only" not in downloaded and "field_manifest" not in downloaded
    assert "PRIVATE_" not in rendered


def test_future_or_ignored_hostile_fields_cannot_turn_into_html_or_publishable_values():
    source = _source()
    hostile = "</script><img src=x onerror=alert(1)>PRIVATE_HOSTILE"
    source["root_label"] = hostile
    source["codespyglass_version"] = hostile
    source["files"][0]["file_format"] = hostile
    source["priority_assessments"][0]["summary"] = hostile
    source["analyzers"][0]["name"] = hostile
    source["language_analysis"]["packs"][0]["version"] = hostile
    preview = _preview(source)
    assert hostile not in json.dumps(preview) and "PRIVATE_HOSTILE" not in render_benchmark_preview(
        preview
    )


def test_preview_helper_performs_no_network_or_filesystem_operations(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("no network or target I/O permitted")

    monkeypatch.setattr("urllib.request.urlopen", denied)
    monkeypatch.setattr("pathlib.Path.read_text", denied)
    monkeypatch.setattr("pathlib.Path.write_text", denied)
    assert _preview(catalog=_catalog(), include=True)["publication_enabled"] is False


def test_deeply_nested_json_produces_a_sanitized_preview_error():
    raw = '{"schema_version":"1.0","ignored":' + "[" * 2000 + "0" + "]" * 2000 + "}"
    with pytest.raises(BenchmarkPreviewError, match="valid, unambiguous JSON"):
        create_benchmark_preview(raw)


def test_cargo_osv_ecosystem_alias_joins_without_exporting_registry_urls():
    source = _source()
    source["dependencies"] = [
        {"ecosystem": "cargo", "name": "example", "version": "1.2.3", "version_kind": "resolved"}
    ]
    source["vulnerabilities"] = [
        {
            "ecosystem": "crates.io",
            "package": "example",
            "version": "1.2.3",
            "advisory_id": "CVE-2026-12345",
            "severity": "HIGH",
        }
    ]
    catalog = _catalog()
    catalog["packages"][0].update(
        ecosystem="cargo", name="example", source_url="https://crates.io/api/v1/crates/example"
    )
    row = _preview(source, catalog, True)["outgoing_payload"]["libraries"][0]
    assert row["advisory_matches"] == [{"cve_id": "CVE-2026-12345", "severity": "high"}]


def test_old_or_missing_definition_versions_are_never_replaced_by_current_versions():
    source = {"schema_version": "1.0", "codespyglass_version": "0.0.1"}
    definitions = _preview(source)["outgoing_payload"]["core"]["definitions"]
    assert definitions["codespyglass_version"] == "0.0.1"
    assert definitions["priority_contract_version"] is None
    assert definitions["language_contract_version"] is None
    source.pop("codespyglass_version")
    assert (
        _preview(source)["outgoing_payload"]["core"]["definitions"]["codespyglass_version"] is None
    )


@pytest.mark.parametrize(
    "status,commits",
    [
        ("failed", None),
        ("skipped", None),
        ("partial", None),
        ("completed", None),
        ("failed", 0),
        ("unknown", 10),
    ],
)
def test_unmeasured_git_defaults_are_unknown_not_zero_bands(status, commits):
    source = _source()
    source["developer_activity"] = {
        "status": status,
        "totals": {"commits": commits, "developers": 0, "additions": 0, "deletions": 0},
    }
    project = _preview(source)["outgoing_payload"]["core"]["project"]
    assert project["contributor_count_band"] is None
    assert project["history_additions_band"] is None
    assert project["history_deletions_band"] is None


@pytest.mark.parametrize(
    "status,commits,developers,additions",
    [
        ("completed", 0, 0, 0),
        ("completed", 20, 12, 12345),
        ("partial", 20, 12, 12345),
    ],
)
def test_measured_git_samples_preserve_zero_and_partial_observed_counts(
    status, commits, developers, additions
):
    source = _source()
    source["developer_activity"] = {
        "status": status,
        "totals": {
            "commits": commits,
            "developers": developers,
            "additions": additions,
            "deletions": 0,
        },
    }
    project = _preview(source)["outgoing_payload"]["core"]["project"]
    assert project["contributor_count_band"] == ("0-1" if developers == 0 else "10-20")
    assert project["history_additions_band"] == ("0-1000" if additions == 0 else "10000-100000")
    assert project["history_deletions_band"] == "0-1000"
    assert project["history_status"] == status


@pytest.mark.parametrize(
    "statuses,present,expected",
    [
        ([], False, None),
        (["partial"], False, None),
        (["failed"], False, None),
        (["skipped"], False, None),
        (["completed"], False, False),
        (["completed", "failed"], False, None),
        (["completed", "completed"], False, False),
        (["partial"], True, True),
        ([], True, True),
    ],
)
def test_coverage_absence_requires_unambiguous_completed_discovery(statuses, present, expected):
    source = _source()
    source["analyzers"] = [{"name": "tests_docs_discovery", "status": state} for state in statuses]
    source["findings"] = [{"id": "COVERAGE-ARTIFACT-001"}] if present else []
    assert (
        _preview(source)["outgoing_payload"]["core"]["test_coverage"]["artifact_present"]
        is expected
    )


@pytest.mark.parametrize(
    "statuses,expected",
    [
        ([], "unknown"),
        (["completed"], "completed"),
        (["partial"], "partial"),
        (["failed"], "failed"),
        (["skipped"], "skipped"),
        (["unknown"], "unknown"),
        (["completed", "completed"], "completed"),
        (["completed", "failed"], "unknown"),
        ([{}], "unknown"),
    ],
)
def test_each_library_retains_exact_advisory_check_status_even_with_empty_matches(
    statuses, expected
):
    source = _source()
    source["vulnerabilities"] = []
    source["analyzers"] = [{"name": "vulnerability_lookup", "status": state} for state in statuses]
    # Other completed checks cannot establish a completed vulnerability lookup.
    source["analyzers"].append({"name": "inventory", "status": "completed"})
    preview = _preview(source, _catalog(), True)
    row = preview["outgoing_payload"]["libraries"][0]
    assert row["advisory_lookup_status"] == expected
    assert row["advisory_matches"] == []
    assert any(
        item["field"].endswith("advisory_lookup_status") and "empty matches" in item["meaning"]
        for item in preview["field_manifest"]
    )


def test_ghsa_only_high_matches_remain_positive_without_exporting_arbitrary_identifiers():
    source = _source()
    source["analyzers"] = [{"name": "vulnerability_lookup", "status": "completed"}]
    match = {
        "ecosystem": "npm",
        "package": "example-library",
        "version": "1.2.3",
        "advisory_id": "GHSA-abcd-abcd-abcd",
        "severity": "HIGH",
        "aliases": [],
    }
    source["vulnerabilities"] = [
        match,
        match.copy(),
        match | {"version": "1.2.4"},
        match | {"package": "other"},
        match | {"severity": "LOW"},
    ]
    preview = _preview(source, _catalog(), True)
    row = preview["outgoing_payload"]["libraries"][0]
    assert row["advisory_lookup_status"] == "completed"
    assert row["advisory_matches"] == []
    assert row["critical_high_matches_without_cve"] == 2
    assert "GHSA-abcd-abcd-abcd" not in json.dumps(preview)
    assert any(
        item["field"].endswith("critical_high_matches_without_cve")
        and "not a distinct vulnerability count" in item["meaning"]
        for item in preview["field_manifest"]
    )


def test_advisory_with_any_valid_cve_does_not_also_count_as_a_record_without_cve():
    source = _source()
    source["vulnerabilities"] += [
        source["vulnerabilities"][0] | {"advisory_id": "CVE-2026-12345", "aliases": []}
    ]
    row = _preview(source, _catalog(), True)["outgoing_payload"]["libraries"][0]
    assert row["advisory_matches"] == [{"cve_id": "CVE-2026-12345", "severity": "critical"}]
    assert row["critical_high_matches_without_cve"] == 0


@pytest.mark.parametrize("include_libraries", [False, True])
def test_run_contact_is_never_in_benchmark_payload_manifest_or_html(include_libraries):
    source = _source()
    source["run_contact"] = {
        "name": "CONFIDENTIAL_CONTACT_NAME_37829",
        "email": "confidential-contact-37829@example.invalid",
        "phone": "+1 (555) 378-2900",
        "arbitrary": "</script><img src=x onerror=alert(1)>CONFIDENTIAL_CONTACT_HOSTILE",
    }
    preview = _preview(source, _catalog() if include_libraries else None, include_libraries)
    serialized = json.dumps(preview) + render_benchmark_preview(preview)
    assert "run_contact" not in serialized
    for value in source["run_contact"].values():
        assert value not in serialized
    assert "CONFIDENTIAL_CONTACT" not in serialized
