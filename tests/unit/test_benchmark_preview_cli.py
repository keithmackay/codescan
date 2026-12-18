"""Explicit local previews never publish or overwrite their evidence inputs."""

import json

from codespyglass.cli import main


def _input(tmp_path):
    source = tmp_path / "results.json"
    source.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "root_label": "PRIVATE_PROJECT_DO_NOT_SHARE",
                "scan_id": "PRIVATE_SCAN_DO_NOT_SHARE",
                "files": [
                    {
                        "path": "PRIVATE_PATH.py",
                        "language": "Python",
                        "loc": 100,
                        "is_binary": False,
                    }
                ],
                "analyzers": [{"name": "inventory", "status": "completed"}],
                "findings": [],
                "dependencies": [],
            }
        )
    )
    return source


def test_preview_writes_readable_html_and_allowlisted_json_only_locally(tmp_path, capsys):
    source = _input(tmp_path)
    original = source.read_bytes()
    output = tmp_path / "preview" / "contribution.json"
    assert main(["benchmarks", "preview", str(source), "--output", str(output)]) == 0
    payload = json.loads(output.read_text())
    assert payload["version"] == "1.0"
    assert payload["publication_enabled"] is False
    assert "libraries" not in payload["outgoing_payload"]
    assert payload["outgoing_payload"]["selection"]["public_library_inventory"] is False
    html = output.with_suffix(".html").read_text()
    assert "<html" in html and "</html>" in html
    assert source.read_bytes() == original
    assert "PRIVATE_" not in output.read_text() + html
    assert "Nothing was uploaded" in capsys.readouterr().out


def test_preview_refuses_either_existing_output_until_explicit_force(tmp_path, capsys):
    source = _input(tmp_path)
    output = tmp_path / "preview.json"
    html = output.with_suffix(".html")
    html.write_text("keep this review")
    args = ["benchmarks", "preview", str(source), "--output", str(output)]
    assert main(args) == 2
    assert not output.exists() and html.read_text() == "keep this review"
    assert "use --force" in capsys.readouterr().err
    assert main(args + ["--force"]) == 0
    assert json.loads(output.read_text())["version"] == "1.0"


def test_preview_protects_source_and_catalog_even_with_force(tmp_path):
    source = _input(tmp_path)
    original = source.read_bytes()
    assert main(["benchmarks", "preview", str(source), "--output", str(source), "--force"]) == 2
    assert source.read_bytes() == original
    catalog = tmp_path / "catalog.json"
    catalog.write_text('{"version":"1.0","packages":[]}')
    args = [
        "benchmarks",
        "preview",
        str(source),
        "--include-libraries",
        "--library-catalog",
        str(catalog),
    ]
    assert main(args + ["--output", str(catalog), "--force"]) == 2
    assert catalog.read_text() == '{"version":"1.0","packages":[]}'


def test_preview_rejects_bad_encoding_and_requires_explicit_library_selection(tmp_path):
    source = _input(tmp_path)
    output = tmp_path / "preview.json"
    args = ["benchmarks", "preview", str(source), "--output", str(output)]
    assert main(args + ["--include-libraries"]) == 2
    source.write_bytes(b"\xff")
    assert main(args) == 2
    assert not output.exists() and not output.with_suffix(".html").exists()


def test_explicit_catalog_selection_retains_reference_unknowns_and_positive_non_cve_matches(
    tmp_path,
):
    source = _input(tmp_path)
    data = json.loads(source.read_text())
    data["dependencies"] = [
        {
            "ecosystem": "npm",
            "name": "react",
            "version": "18.3.1",
            "version_kind": "resolved",
            "source_path": "PRIVATE_PACKAGE.json",
        }
    ]
    data["analyzers"].append({"name": "vulnerability_lookup", "status": "completed"})
    data["vulnerabilities"] = [
        {
            "ecosystem": "npm",
            "package": "react",
            "version": "18.3.1",
            "severity": "HIGH",
            "advisory_id": "GHSA-abcd-1234-efgh",
            "aliases": [],
        }
    ]
    source.write_text(json.dumps(data))
    catalog = tmp_path / "catalog.json"
    catalog.write_text(
        json.dumps(
            {
                "version": "1.0",
                "packages": [
                    {
                        "ecosystem": "npm",
                        "name": "react",
                        "observed_versions": ["18.3.1"],
                        "reference_version": None,
                        "reference_kind": "registry_default",
                        "checked_at": "2026-12-04T00:00:00Z",
                        "source_url": "https://registry.npmjs.org/react",
                    }
                ],
            }
        )
    )
    output = tmp_path / "preview.json"
    assert (
        main(
            [
                "benchmarks",
                "preview",
                str(source),
                "--output",
                str(output),
                "--include-libraries",
                "--library-catalog",
                str(catalog),
            ]
        )
        == 0
    )
    row = json.loads(output.read_text())["outgoing_payload"]["libraries"][0]
    assert row["name"] == "react" and row["observed_version"] == "18.3.1"
    assert row["reference_version"] is None and row["comparison_state"] == "unknown"
    assert row["advisory_lookup_status"] == "completed"
    assert row["critical_high_matches_without_cve"] == 1
    assert "PRIVATE_" not in output.read_text() + output.with_suffix(".html").read_text()
