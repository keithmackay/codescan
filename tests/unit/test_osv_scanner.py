import json
import subprocess

import pytest

from codespyglass.analyzers.osv_scanner import normalize_osv_results, run_osv_scanner


def test_normalization_keeps_advisory_provenance_and_relative_paths(tmp_path):
    payload = {
        "results": [
            {
                "source": {"path": str(tmp_path / "requirements.txt"), "type": "lockfile"},
                "packages": [
                    {
                        "package": {"name": "requests", "version": "2.19.0", "ecosystem": "PyPI"},
                        "vulnerabilities": [
                            {
                                "id": "GHSA-test-1234-abcd",
                                "aliases": ["CVE-2025-0001"],
                                "summary": "Synthetic issue",
                                "affected": [
                                    {
                                        "ranges": [
                                            {
                                                "type": "SEMVER",
                                                "events": [
                                                    {"introduced": "0"},
                                                    {"fixed": "2.20.0"},
                                                ],
                                            }
                                        ]
                                    }
                                ],
                                "severity": [{"type": "CVSS_V3", "score": "8.1"}],
                                "modified": "2026-10-01T12:00:00Z",
                            }
                        ],
                    }
                ],
            }
        ]
    }
    normalized = normalize_osv_results(payload, tmp_path)
    assert len(normalized) == 1
    result = normalized[0]
    assert result.advisory_id == "GHSA-test-1234-abcd"
    assert result.aliases == ["CVE-2025-0001"]
    assert result.fixed_versions == ["2.20.0"]
    assert result.affected_ranges == ["SEMVER: introduced=0; fixed=2.20.0"]
    assert result.severity == "high"
    assert result.cvss_score == 8.1
    assert result.cvss_vector is None
    assert result.modified == "2026-10-01T12:00:00Z"
    assert result.source_path == "requirements.txt"
    assert str(tmp_path) not in json.dumps(result.to_dict())


def test_normalization_sanitizes_paths_outside_scan_root(tmp_path):
    payload = {
        "results": [
            {
                "source": {"path": "../../sensitive/project/package-lock.json"},
                "packages": [
                    {
                        "package": {"name": "pkg", "version": "1.0", "ecosystem": "npm"},
                        "vulnerabilities": [{"id": "GHSA-test-1234-abcd"}],
                    }
                ],
            }
        ]
    }
    result = normalize_osv_results(payload, tmp_path)[0]
    assert result.source_path == "package-lock.json"


def test_osv_runner_uses_offline_flag_and_never_runs_fix(tmp_path, monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if "--version" in command:
            return subprocess.CompletedProcess(command, 0, "osv-scanner 2.0.0", "")
        return subprocess.CompletedProcess(command, 0, '{"results": []}', "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = run_osv_scanner(tmp_path, mode="offline")
    assert result.status == "completed"
    assert "--offline" in calls[-1]
    assert "fix" not in calls[-1]
    assert "fix" not in " ".join(calls[-1])


def test_missing_scanner_is_skipped_not_zero_vulnerability_claim(tmp_path, monkeypatch):
    def missing(*_args, **_kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", missing)
    result = run_osv_scanner(tmp_path, executable="missing-osv-scanner", mode="online")
    assert result.status == "skipped"
    assert result.vulnerabilities == []
    assert "not installed" in (result.message or "")


def test_license_fallback_never_queries_non_registry_even_with_version_like_selector(monkeypatch):
    from codespyglass.analyzers.dependencies import Dependency
    from codespyglass.analyzers.osv_scanner import _deps_dev_http_batch_fallback

    monkeypatch.setattr("codespyglass.analyzers.osv_scanner.shutil.which", lambda _: "curl")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: pytest.fail("Non-registry dependencies must not be queried"),
    )
    licenses, status, message, *_ = _deps_dev_http_batch_fallback(
        [Dependency("npm", "local-package", "1.2.3", "pnpm-lock.yaml", "non_registry")]
    )
    assert licenses == []
    assert status == "partial"
    assert "no exact supported dependency versions" in message


def test_invalid_json_or_nonresult_exit_is_partial(tmp_path, monkeypatch):
    def fake_run(command, **kwargs):
        if "--version" in command:
            return subprocess.CompletedProcess(command, 0, "osv-scanner 2.0", "")
        return subprocess.CompletedProcess(command, 2, "not json", "internal error")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = run_osv_scanner(tmp_path, mode="online")
    assert result.status == "partial"
    assert result.vulnerabilities == []


def test_online_mode_is_only_selected_explicitly_and_accepts_findings_exit(tmp_path, monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if "--version" in command:
            return subprocess.CompletedProcess(command, 0, "osv-scanner 2.1.0", "")
        return subprocess.CompletedProcess(command, 1, '{"results": []}', "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = run_osv_scanner(tmp_path, mode="online")
    assert result.status == "completed"
    assert "--offline" not in calls[-1]
    assert result.scanner_version == "2.1.0"


def test_license_normalization_preserves_package_and_license_evidence(tmp_path):
    from codespyglass.analyzers.osv_scanner import normalize_osv_licenses

    payload = {
        "results": [
            {
                "source": {"path": str(tmp_path / "package-lock.json")},
                "packages": [
                    {
                        "package": {"name": "example", "version": "1.2.0", "ecosystem": "npm"},
                        "licenses": ["MIT", "Apache-2.0"],
                        "license_violations": ["GPL-3.0-only"],
                    }
                ],
            }
        ]
    }
    results = normalize_osv_licenses(payload, tmp_path)
    assert results[0].licenses == ["Apache-2.0", "MIT"]
    assert results[0].violations == ["GPL-3.0-only"]
    assert results[0].source_path == "package-lock.json"


def test_license_scan_is_rejected_without_explicit_online_mode(tmp_path):
    import pytest

    with pytest.raises(ValueError, match="online mode"):
        run_osv_scanner(tmp_path, mode="offline", include_licenses=True)


def test_license_mode_adds_explicit_scanner_option(tmp_path, monkeypatch):
    import subprocess

    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if "--version" in command:
            return subprocess.CompletedProcess(command, 0, "osv-scanner 2.0.0", "")
        return subprocess.CompletedProcess(command, 0, '{"results": []}', "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = run_osv_scanner(tmp_path, mode="online", include_licenses=True)
    assert "--licenses" in calls[-1]
    assert result.status == "completed"


def test_package_license_evidence_reaches_scan_artifacts(tmp_path, monkeypatch):
    from codespyglass.analyzers.osv_scanner import OsvScanResult, PackageLicense
    from codespyglass.scan import write_scan

    license_result = PackageLicense(
        package="example",
        ecosystem="npm",
        version="1.0.0",
        licenses=["MIT"],
        violations=[],
        source_path="package-lock.json",
    )
    monkeypatch.setattr(
        "codespyglass.scan.run_osv_scanner",
        lambda *_args, **_kwargs: OsvScanResult(
            "completed", "online", "2.0.0", licenses=[license_result]
        ),
    )
    output = tmp_path / "output"
    write_scan(tmp_path, output, vulnerability_mode="online", include_package_licenses=True)
    import json

    results = json.loads((output / "results.json").read_text(encoding="utf-8"))
    report = (output / "report.md").read_text(encoding="utf-8")
    assert results["package_licenses"][0]["licenses"] == ["MIT"]
    assert "Dependency license evidence" in report


def test_offline_results_do_not_claim_freshness_when_database_age_is_unknown(tmp_path, monkeypatch):
    from codespyglass.analyzers.osv_scanner import OsvScanResult
    from codespyglass.scan import write_scan

    monkeypatch.setattr(
        "codespyglass.scan.run_osv_scanner",
        lambda *_args, **_kwargs: OsvScanResult("completed", "offline", "2.0.0"),
    )
    output = tmp_path / "output"

    write_scan(tmp_path, output, vulnerability_mode="offline")

    import json

    results = json.loads((output / "results.json").read_text(encoding="utf-8"))
    status = next(item for item in results["analyzers"] if item["name"] == "vulnerability_lookup")
    assert status["status"] == "partial"
    assert "freshness is unknown" in status["message"]


@pytest.mark.parametrize("identifiers,expected_status", [(["MIT"], "completed"), ([], "partial")])
def test_http_license_fallback_requires_an_identifier_for_complete_coverage(
    monkeypatch, identifiers, expected_status
):
    from codespyglass.analyzers.dependencies import Dependency
    from codespyglass.analyzers.osv_scanner import _deps_dev_http_batch_fallback

    version_key = {"system": "NPM", "name": "example", "version": "1.0.0"}
    response = {
        "responses": [
            {
                "request": {"versionKey": version_key},
                "version": {"versionKey": version_key, "licenses": identifiers},
            }
        ]
    }

    def fake_run(command, **kwargs):
        request = json.loads(kwargs["input"])
        assert request["requests"] == [{"versionKey": version_key}]
        assert command[-1] == "https://api.deps.dev/v3alpha/versionbatch"
        return subprocess.CompletedProcess(command, 0, json.dumps(response) + "\n200", "")

    monkeypatch.setattr("codespyglass.analyzers.osv_scanner.shutil.which", lambda _: "curl")
    monkeypatch.setattr(subprocess, "run", fake_run)
    licenses, status, message, *_ = _deps_dev_http_batch_fallback(
        [Dependency("npm", "example", "1.0.0", "package-lock.json")]
    )

    assert status == expected_status
    assert len(licenses) == 1
    assert licenses[0].licenses == identifiers
    assert licenses[0].source_path == "package-lock.json"
    assert ("0 returned no identifier" if identifiers else "1 returned no identifier") in message
    if not identifiers:
        assert "Confirm the license for 1 package version(s)" in message
        assert "the registry supplied no identifier" in message


def test_http_license_fallback_queries_exact_requirements_pin_and_preserves_declaration(
    monkeypatch, tmp_path
):
    from codespyglass.analyzers.dependencies import discover_dependencies
    from codespyglass.analyzers.osv_scanner import _deps_dev_http_batch_fallback

    (tmp_path / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    dependencies, errors = discover_dependencies(tmp_path, include_errors=True)
    assert errors == []
    dependency = dependencies[0]
    assert dependency.version == "==2.31.0" and dependency.version_kind == "declared"
    key = {"system": "PYPI", "name": "requests", "version": "2.31.0"}

    def fake_run(command, **kwargs):
        assert json.loads(kwargs["input"])["requests"] == [{"versionKey": key}]
        payload = {
            "responses": [
                {
                    "request": {"versionKey": key},
                    "version": {"versionKey": key, "licenses": ["Apache-2.0"]},
                }
            ]
        }
        return subprocess.CompletedProcess(command, 0, json.dumps(payload) + "\n200", "")

    monkeypatch.setattr("codespyglass.analyzers.osv_scanner.shutil.which", lambda _: "curl")
    monkeypatch.setattr(subprocess, "run", fake_run)
    licenses, status, _, *_ = _deps_dev_http_batch_fallback(dependencies)

    assert status == "completed" and len(licenses) == 1
    assert licenses[0].licenses == ["Apache-2.0"]
    assert licenses[0].version == dependency.version == "==2.31.0"
    assert licenses[0].source_path == "requirements.txt"
    assert licenses[0].source == "deps.dev v3alpha HTTP batch via CodeSpyglass"


@pytest.mark.parametrize(
    "ecosystem,version,version_kind",
    [
        ("pypi", "==2.31.*", "declared"),
        ("pypi", "==2.31.0,!=2.31.1", "declared"),
        ("pypi", ">=2.31.0", "declared"),
        ("pypi", "~=2.31.0", "declared"),
        ("pypi", "===2.31.0", "declared"),
        ("pypi", "==https://example.invalid/2.31.0", "declared"),
        ("pypi", "==2.31.0", "non_registry"),
        ("npm", "==2.31.0", "declared"),
    ],
)
def test_http_license_fallback_does_not_query_nonexact_or_nonregistry_equality(
    monkeypatch, ecosystem, version, version_kind
):
    from codespyglass.analyzers.dependencies import Dependency
    from codespyglass.analyzers.osv_scanner import _deps_dev_http_batch_fallback

    monkeypatch.setattr("codespyglass.analyzers.osv_scanner.shutil.which", lambda _: "curl")
    monkeypatch.setattr(
        subprocess, "run", lambda *args, **kwargs: pytest.fail("Nonexact selector was queried")
    )
    dependency = Dependency(
        ecosystem, "requests", version, "requirements.txt", version_kind=version_kind
    )
    licenses, status, _, *_ = _deps_dev_http_batch_fallback([dependency])
    assert licenses == [] and status == "partial"


@pytest.mark.parametrize(
    "returned_version_key",
    [
        None,
        {},
        {"system": "NPM", "name": "example"},
        {"system": "PYPI", "name": "example", "version": "1.0.0"},
        {"system": "NPM", "name": "different-package", "version": "1.0.0"},
        {"system": "NPM", "name": "example", "version": "2.0.0"},
        {"system": "NPM", "name": "example", "version": 1},
    ],
)
def test_http_license_fallback_rejects_missing_or_mismatched_version_identity(
    monkeypatch, returned_version_key
):
    from codespyglass.analyzers.dependencies import Dependency
    from codespyglass.analyzers.osv_scanner import _deps_dev_http_batch_fallback

    requested_key = {"system": "NPM", "name": "example", "version": "1.0.0"}
    version_metadata = {"licenses": ["MIT"]}
    if returned_version_key is not None:
        version_metadata["versionKey"] = returned_version_key
    response = {
        "responses": [{"request": {"versionKey": requested_key}, "version": version_metadata}]
    }

    def fake_run(command, **kwargs):
        assert json.loads(kwargs["input"])["requests"] == [{"versionKey": requested_key}]
        return subprocess.CompletedProcess(command, 0, json.dumps(response) + "\n200", "")

    monkeypatch.setattr("codespyglass.analyzers.osv_scanner.shutil.which", lambda _: "curl")
    monkeypatch.setattr(subprocess, "run", fake_run)

    licenses, status, message, *_ = _deps_dev_http_batch_fallback(
        [Dependency("npm", "example", "1.0.0", "package-lock.json")]
    )

    assert licenses == []
    assert status == "partial"
    assert "1 exact version response(s) were missing" in message


@pytest.mark.parametrize(
    "ecosystem,name,version,system,canonical_name,canonical_version",
    [
        ("NuGet", "Azure.Data.Tables", "12.9.0", "NUGET", "azure.data.tables", "12.9.0"),
        ("NuGet", "Example.Package", "01.02.003.0+build", "NUGET", "example.package", "1.2.3"),
        ("NuGet", "Example.Package", "1", "NUGET", "example.package", "1.0.0"),
        (
            "NuGet",
            "Example.Package",
            "1.2.3-ALPHA.4+build",
            "NUGET",
            "example.package",
            "1.2.3-alpha.4",
        ),
        ("NuGet", "Example.Package", "1.2.3.4", "NUGET", "example.package", "1.2.3.4"),
        ("PyPI", "Example_Package.Name", "1.2.3", "PYPI", "example-package-name", "1.2.3"),
    ],
)
def test_http_license_fallback_accepts_only_documented_canonical_identities(
    monkeypatch, ecosystem, name, version, system, canonical_name, canonical_version
):
    from codespyglass.analyzers.dependencies import Dependency
    from codespyglass.analyzers.osv_scanner import _deps_dev_http_batch_fallback

    canonical_key = {"system": system, "name": canonical_name, "version": canonical_version}
    # The API can echo the original spelling while its metadata uses the
    # ecosystem's normalized identity. Neither spelling identifies a new version.
    response = {
        "responses": [
            {
                "request": {"versionKey": {"system": system, "name": name, "version": version}},
                "version": {"versionKey": canonical_key, "licenses": ["MIT"]},
            }
        ]
    }

    def fake_run(command, **kwargs):
        assert json.loads(kwargs["input"])["requests"] == [{"versionKey": canonical_key}]
        return subprocess.CompletedProcess(command, 0, json.dumps(response) + "\n200", "")

    monkeypatch.setattr("codespyglass.analyzers.osv_scanner.shutil.which", lambda _: "curl")
    monkeypatch.setattr(subprocess, "run", fake_run)
    licenses, status, message, *_ = _deps_dev_http_batch_fallback(
        [Dependency(ecosystem, name, version, "package-manifest")]
    )

    assert status == "completed"
    assert len(licenses) == 1
    assert (licenses[0].package, licenses[0].version) == (name, version)
    assert licenses[0].licenses == ["MIT"]
    assert "0 exact version response(s) were missing" in message


@pytest.mark.parametrize(
    "ecosystem,name,version,returned_key",
    [
        (
            "NuGet",
            "Example.Package",
            "1.2.3",
            {"system": "NUGET", "name": "another.package", "version": "1.2.3"},
        ),
        (
            "NuGet",
            "Example.Package",
            "1.2.3",
            {"system": "NUGET", "name": "example.package", "version": "1.2.4"},
        ),
        (
            "NuGet",
            "Example.Package",
            "1.2.3-alpha",
            {"system": "NUGET", "name": "example.package", "version": "1.2.3-beta"},
        ),
        (
            "npm",
            "CaseSensitive",
            "1.2.3",
            {"system": "NPM", "name": "casesensitive", "version": "1.2.3"},
        ),
        ("npm", "example", "1.2.3", {"system": "NPM", "name": "example", "version": "1.2.3.0"}),
        ("PyPI", "example", "1.2.3", {"system": "PYPI", "name": "example", "version": "1.2.3.0"}),
    ],
)
def test_http_license_normalization_does_not_merge_other_packages_or_versions(
    monkeypatch, ecosystem, name, version, returned_key
):
    from codespyglass.analyzers.dependencies import Dependency
    from codespyglass.analyzers.osv_scanner import _deps_dev_http_batch_fallback

    def fake_run(command, **kwargs):
        requested = json.loads(kwargs["input"])["requests"][0]
        response = {
            "responses": [
                {"request": requested, "version": {"versionKey": returned_key, "licenses": ["MIT"]}}
            ]
        }
        return subprocess.CompletedProcess(command, 0, json.dumps(response) + "\n200", "")

    monkeypatch.setattr("codespyglass.analyzers.osv_scanner.shutil.which", lambda _: "curl")
    monkeypatch.setattr(subprocess, "run", fake_run)
    licenses, status, message, *_ = _deps_dev_http_batch_fallback(
        [Dependency(ecosystem, name, version, "package-manifest")]
    )
    assert licenses == []
    assert status == "partial"
    assert "1 exact version response(s) were missing" in message


def _fake_osv(monkeypatch, calls, *, first, second=None):
    outcomes = [first] + ([second] if second else [])

    def fake_run(command, **kwargs):
        calls.append(command)
        if "--version" in command:
            return subprocess.CompletedProcess(command, 0, "osv-scanner 2.7.1", "")
        return outcomes[min(len(calls) - 2, len(outcomes) - 1)]

    monkeypatch.setattr(subprocess, "run", fake_run)


def _no_sources():
    return subprocess.CompletedProcess(
        [], 128, "", "Scanning dir /x\nNo package sources found, --help for usage information.\n"
    )


def test_exit_128_without_lockfiles_is_skipped_not_unusable_or_clean(tmp_path, monkeypatch):
    calls = []
    _fake_osv(monkeypatch, calls, first=_no_sources())
    result = run_osv_scanner(tmp_path, executable="osv-scanner", mode="online")
    assert result.status == "skipped"
    assert result.vulnerabilities == []
    assert "no supported lockfiles" in (result.message or "")
    assert "unusable" not in (result.message or "")
    assert len(calls) == 2  # version + one scan; no retry when CodeSpyglass found no manifests


def test_exit_128_with_known_manifests_retries_without_gitignore(tmp_path, monkeypatch):
    from codespyglass.analyzers.dependencies import Dependency

    calls = []
    ok = subprocess.CompletedProcess([], 1, '{"results": []}', "")
    _fake_osv(monkeypatch, calls, first=_no_sources(), second=ok)
    dependency = Dependency("npm", "a", "1.0.0", "pnpm-lock.yaml")
    result = run_osv_scanner(
        tmp_path, executable="osv-scanner", mode="online", dependencies=[dependency]
    )
    assert "--no-ignore" not in calls[1]
    assert "--no-ignore" in calls[2]
    assert result.status == "completed"
    assert ".gitignore" in (result.message or "")


def test_exit_128_still_empty_after_retry_with_manifests_is_partial(tmp_path, monkeypatch):
    from codespyglass.analyzers.dependencies import Dependency

    calls = []
    _fake_osv(monkeypatch, calls, first=_no_sources())
    result = run_osv_scanner(
        tmp_path,
        executable="osv-scanner",
        mode="online",
        dependencies=[Dependency("npm", "a", "1.0.0", "package-lock.json")],
    )
    assert result.status == "partial"
    assert "detected" in (result.message or "")
    assert len(calls) == 3


def test_exit_128_with_other_stderr_stays_a_sanitized_failure(tmp_path, monkeypatch):
    calls = []
    secret = "/Users/someone/private/path token=abc"
    failure = subprocess.CompletedProcess([], 128, "", f"fatal: {secret}")
    _fake_osv(monkeypatch, calls, first=failure)
    result = run_osv_scanner(tmp_path, executable="osv-scanner", mode="online")
    assert result.status == "partial"
    assert "exit 128" in (result.message or "")
    assert secret not in (result.message or "")


def test_missing_scanner_message_names_the_fixing_command(tmp_path, monkeypatch):
    def missing(*_args, **_kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", missing)
    result = run_osv_scanner(tmp_path, executable="missing-osv-scanner", mode="online")
    assert "codespyglass tools prepare osv" in (result.message or "")
    assert result.executable_source == "explicit"


def test_resolution_order_and_explicit_always_wins(tmp_path, monkeypatch):
    from codespyglass import optional_tools as tools

    prepared = tmp_path / "bin" / "osv-scanner"
    prepared.parent.mkdir()
    prepared.write_text("")
    monkeypatch.setattr(tools, "prepared_osv_executable", lambda cache_dir=None: prepared)

    monkeypatch.setattr(tools.shutil, "which", lambda name: "/usr/bin/osv-scanner")
    assert tools.resolve_osv_executable(None) == ("osv-scanner", "path")
    assert tools.resolve_osv_executable("custom-osv") == ("custom-osv", "explicit")
    assert tools.resolve_osv_executable("osv-scanner") == ("osv-scanner", "explicit")
    assert tools.resolve_osv_executable(str(prepared)) == (str(prepared), "prepared")

    monkeypatch.setattr(tools.shutil, "which", lambda name: None)
    assert tools.resolve_osv_executable(None) == (str(prepared), "prepared")
    assert tools.resolve_osv_executable("custom-osv") == ("custom-osv", "explicit")

    monkeypatch.setattr(tools, "prepared_osv_executable", lambda cache_dir=None: None)
    assert tools.resolve_osv_executable(None) == ("osv-scanner", "path")


def test_run_uses_prepared_binary_by_default_and_reports_path_free_source(tmp_path, monkeypatch):
    from codespyglass import optional_tools as tools

    prepared = tmp_path / "prepared-osv"
    monkeypatch.setattr(tools, "prepared_osv_executable", lambda cache_dir=None: prepared)
    monkeypatch.setattr(tools.shutil, "which", lambda name: None)
    calls = []
    ok = subprocess.CompletedProcess([], 0, '{"results": []}', "")
    _fake_osv(monkeypatch, calls, first=ok)
    result = run_osv_scanner(tmp_path, mode="online")
    assert calls[0][0] == str(prepared)
    assert result.executable_source == "prepared"
    assert str(prepared) not in repr(result)


def _finding(root, relative, package, advisory):
    return {
        "source": {"path": str(root / relative), "type": "lockfile"},
        "packages": [
            {
                "package": {"name": package, "version": "1.0.0", "ecosystem": "npm"},
                "vulnerabilities": [{"id": advisory}],
                "licenses": ["MIT"],
            }
        ],
    }


def test_findings_outside_scan_scope_are_dropped_and_counted(tmp_path, monkeypatch):
    payload = {
        "results": [
            _finding(tmp_path, "app/package-lock.json", "kept", "GHSA-kept"),
            _finding(tmp_path, "!archive/old/package-lock.json", "excluded", "GHSA-excl"),
            _finding(tmp_path, "svc/bin/Release/net8.0/app.deps.json", "built", "GHSA-build"),
            _finding(tmp_path, ".worktrees/x/package-lock.json", "hidden", "GHSA-hidden"),
            # Same finding in an in-scope and an out-of-scope lockfile must stay in scope.
            _finding(tmp_path, "app/package-lock.json", "shared", "GHSA-shared"),
            _finding(tmp_path, "!archive/old/package-lock.json", "shared", "GHSA-shared"),
        ]
    }
    ok = subprocess.CompletedProcess([], 1, json.dumps(payload), "")
    _fake_osv(monkeypatch, [], first=ok)
    result = run_osv_scanner(
        tmp_path,
        executable="osv-scanner",
        mode="online",
        include_licenses=True,
        scope_paths=frozenset({"app/package-lock.json"}),
    )
    assert {item.advisory_id for item in result.vulnerabilities} == {"GHSA-kept", "GHSA-shared"}
    assert {item.source_path for item in result.vulnerabilities} == {"app/package-lock.json"}
    assert {item.package for item in result.licenses} == {"kept", "shared"}
    assert result.out_of_scope_vulnerabilities == 3
    assert result.out_of_scope_licenses == 3
    assert "Dropped 3 advisory finding(s) and 3 license record(s)" in (result.message or "")
    assert "archive" not in (result.message or "")


def test_no_scope_filter_keeps_everything(tmp_path, monkeypatch):
    payload = {"results": [_finding(tmp_path, "a/package-lock.json", "p", "GHSA-1")]}
    _fake_osv(monkeypatch, [], first=subprocess.CompletedProcess([], 1, json.dumps(payload), ""))
    result = run_osv_scanner(tmp_path, executable="osv-scanner", mode="online")
    assert len(result.vulnerabilities) == 1 and result.out_of_scope_vulnerabilities == 0


def test_scope_filter_also_applies_after_no_ignore_retry(tmp_path, monkeypatch):
    from codespyglass.analyzers.dependencies import Dependency

    payload = {
        "results": [
            _finding(tmp_path, "keep/package-lock.json", "k", "GHSA-k"),
            _finding(tmp_path, "skip/package-lock.json", "s", "GHSA-s"),
        ]
    }
    calls = []
    ok = subprocess.CompletedProcess([], 1, json.dumps(payload), "")
    _fake_osv(monkeypatch, calls, first=_no_sources(), second=ok)
    result = run_osv_scanner(
        tmp_path,
        executable="osv-scanner",
        mode="online",
        dependencies=[Dependency("npm", "k", "1.0.0", "keep/package-lock.json")],
        scope_paths=frozenset({"keep/package-lock.json"}),
    )
    assert "--no-ignore" in calls[2]
    assert [item.advisory_id for item in result.vulnerabilities] == ["GHSA-k"]
    assert result.out_of_scope_vulnerabilities == 1


def test_osv_scope_paths_honours_excludes_hidden_and_build_output(tmp_path):
    from codespyglass.scan import osv_scope_paths

    for relative in (
        "app/package-lock.json",
        "!archive/old/package-lock.json",
        "svc/bin/Release/net8.0/app.deps.json",
        ".worktrees/x/package-lock.json",
        "node_modules/x/package-lock.json",
        "out/package-lock.json",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    scope = osv_scope_paths(tmp_path, excludes=("!archive/**",), exclude_paths=(tmp_path / "out",))
    # Build output is in scope with a generated label; excludes, ignored and hidden still apply.
    assert scope == {"app/package-lock.json", "svc/bin/Release/net8.0/app.deps.json"}
    assert "app/package-lock.json" in osv_scope_paths(tmp_path, include_hidden=True) - {
        ".worktrees/x/package-lock.json"
    }
