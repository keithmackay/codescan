import json

from codespyglass.analyzers.package_licenses import discover_declared_package_licenses
from codespyglass.scan import write_scan


def test_reads_supported_license_declarations_with_source_and_confidence(tmp_path):
    (tmp_path / "package.json").write_text(
        json.dumps({"name": "web-app", "version": "1.2.0", "license": "MIT"}),
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "api"\nversion = "2.0.0"\nlicense = { text = "Apache-2.0" }\n',
        encoding="utf-8",
    )
    (tmp_path / "pom.xml").write_text(
        "<project><groupId>org.example</groupId><artifactId>service</artifactId>"
        "<version>3.0</version><dependencies><dependency><groupId>org.dependency</groupId>"
        "<artifactId>other</artifactId><version>99.0</version></dependency></dependencies>"
        "<licenses><license><name>BSD-3-Clause</name></license>"
        "</licenses></project>",
        encoding="utf-8",
    )
    (tmp_path / "Library.csproj").write_text(
        "<Project><PropertyGroup><PackageId>Library</PackageId><PackageVersion>4.0</PackageVersion>"
        "<PackageLicenseExpression>MIT</PackageLicenseExpression></PropertyGroup></Project>",
        encoding="utf-8",
    )

    declarations, errors = discover_declared_package_licenses(tmp_path)

    assert errors == []
    assert {
        (
            item.ecosystem,
            item.package,
            item.version,
            item.license,
            item.source_path,
            item.confidence,
        )
        for item in declarations
    } == {
        ("npm", "web-app", "1.2.0", "MIT", "package.json", "declared"),
        ("pypi", "api", "2.0.0", "Apache-2.0", "pyproject.toml", "declared"),
        ("maven", "org.example:service", "3.0", "BSD-3-Clause", "pom.xml", "declared"),
        ("nuget", "Library", "4.0", "MIT", "Library.csproj", "declared"),
    }


def test_license_parse_failures_are_reported_as_partial_scan_evidence(tmp_path):
    (tmp_path / "package.json").write_text("invalid json", encoding="utf-8")
    output = tmp_path / "output"

    write_scan(tmp_path, output)

    results = json.loads((output / "results.json").read_text(encoding="utf-8"))
    status = next(
        item for item in results["analyzers"] if item["name"] == "declared_package_licenses"
    )
    finding = next(
        item for item in results["findings"] if item["id"] == "PACKAGE-LICENSE-PARSE-001"
    )
    assert status["status"] == "partial"
    assert finding["evidence"][0]["path"] == "package.json"


def test_declarations_and_online_license_metadata_remain_separate(tmp_path, monkeypatch):
    from codespyglass.analyzers.osv_scanner import OsvScanResult, PackageLicense

    (tmp_path / "package.json").write_text(
        json.dumps({"name": "web-app", "license": "MIT"}), encoding="utf-8"
    )
    registry_license = PackageLicense(
        package="web-app",
        ecosystem="npm",
        version="1.0.0",
        licenses=["Apache-2.0"],
        violations=[],
        source_path="package-lock.json",
    )
    monkeypatch.setattr(
        "codespyglass.scan.run_osv_scanner",
        lambda *_args, **_kwargs: OsvScanResult(
            "completed", "online", "2.0.0", licenses=[registry_license]
        ),
    )
    output = tmp_path / "output"

    write_scan(tmp_path, output, vulnerability_mode="online", include_package_licenses=True)

    results = json.loads((output / "results.json").read_text(encoding="utf-8"))
    report = (output / "report.md").read_text(encoding="utf-8")
    assert results["declared_package_licenses"][0]["license"] == "MIT"
    assert results["package_licenses"][0]["licenses"] == ["Apache-2.0"]
    assert "Manifest declarations" in report
    assert "Online registry metadata" in report
    assert "| declared |" in report
    assert "deps.dev via OSV-Scanner" in report
