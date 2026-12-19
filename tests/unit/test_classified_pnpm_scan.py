"""Classified inventory and pnpm coordinates reach the shared report/license path."""

import csv
import io
import json
import subprocess

from codespyglass.analyzers.osv_scanner import OsvScanResult, _deps_dev_http_batch_fallback
from codespyglass.scan import write_scan


def test_pnpm_licenses_and_classified_outputs_reconcile_without_target_execution(
    tmp_path, monkeypatch
):
    root = tmp_path / "project"
    root.mkdir()
    lock = """lockfileVersion: '9.0'
settings:
  autoInstallPeers: true
importers:
  .:
    dependencies:
      '@scope/lib':
        specifier: ^1.2.3
        version: 1.2.3
packages:
  '@scope/lib@1.2.3':
    resolution:
      integrity: sha512-fixture
snapshots:
  '@scope/lib@1.2.3': {}
"""
    files = {
        "pnpm-lock.yaml": lock,
        "web/pnpm-lock.yaml": lock,
        "package-lock.json": json.dumps(
            {"lockfileVersion": 3, "packages": {"node_modules/@scope/lib": {"version": "1.2.3"}}}
        ),
        "web/package.json": '{"name":"fixture-web","private":true}',
        "web/main.ts": "export function run(value: number) {\n return value;\n}\n",
        "web/theme.css": "body { color: black; }\n",
        "api/config.json": '{"enabled":true}\n',
        "api/obj/Debug/net8.0/Api.AssemblyInfo.cs": "// Generated assembly metadata\n",
        "README.md": "# Fixture documentation\n",
        "odd.opaque": "Unrecognized fixture format\n",
        "logo.png": b"\x89PNG\x00binary",
    }
    for name, value in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else value.encode("utf-8"))

    requested = []

    def fake_http(command, **kwargs):
        assert command[0] == "fixture-curl"
        requests = json.loads(kwargs["input"])["requests"]
        requested.extend(requests)
        responses = [
            {"request": item, "version": {"versionKey": item["versionKey"], "licenses": ["MIT"]}}
            for item in requests
        ]
        return subprocess.CompletedProcess(
            command, 0, json.dumps({"responses": responses}) + "\n200", ""
        )

    def fake_scanner(_root, *, dependencies, **_kwargs):
        assert len(dependencies) == 1
        assert dependencies[0].source_paths == (
            "package-lock.json",
            "pnpm-lock.yaml",
            "web/pnpm-lock.yaml",
        )
        records, status, message, *_ = _deps_dev_http_batch_fallback(dependencies)
        return OsvScanResult(
            status, "online", licenses=records, license_status=status, license_message=message
        )

    monkeypatch.setattr("codespyglass.analyzers.osv_scanner.shutil.which", lambda _: "fixture-curl")
    monkeypatch.setattr(subprocess, "run", fake_http)
    monkeypatch.setattr("codespyglass.scan.run_osv_scanner", fake_scanner)
    output = tmp_path / "output"
    write_scan(
        root,
        output,
        vulnerability_mode="online",
        include_package_licenses=True,
        report_layout="overall",
        activity_view="aggregate",
    )
    data = json.loads((output / "results.json").read_text())
    assert len(data["dependencies"]) == len(data["package_licenses"]) == 1
    assert data["package_licenses"][0]["licenses"] == ["MIT"]
    assert requested == [
        {"versionKey": {"system": "NPM", "name": "@scope/lib", "version": "1.2.3"}}
    ]
    inventory = {row["path"]: row for row in data["files"]}
    assert len(inventory) == len(files)
    assert inventory["pnpm-lock.yaml"]["file_category"] == "dependency_metadata"
    assert inventory["api/config.json"]["file_category"] == "configuration_data"
    assert inventory["README.md"]["file_category"] == "documentation"
    assert (
        inventory["api/obj/Debug/net8.0/Api.AssemblyInfo.cs"]["file_category"] == "generated_build"
    )
    assert inventory["odd.opaque"]["file_category"] == "unknown"
    assert inventory["api/config.json"]["language"] == "unknown"
    assert inventory["api/config.json"]["file_format"] == "JSON"
    assert inventory["logo.png"]["loc"] == 0
    composition = data["project_structure"]
    assert sum(row["loc"] for row in composition["categories"]) == sum(
        row["loc"] for row in inventory.values()
    )
    assert sum(row["files"] for row in composition["categories"]) == len(inventory)
    assert composition["source_loc"] == sum(
        row["loc"] for row in inventory.values() if row["file_category"] == "source_code"
    )
    csv_rows = list(csv.DictReader(io.StringIO((output / "files.csv").read_text())))
    assert {row["path"] for row in csv_rows} == set(inventory)
    for row in csv_rows:
        assert row["file_category"] == inventory[row["path"]]["file_category"]
    tree = {row["path"]: row for row in data["composition_graph"]["inventory_files"]}
    assert tree["api/config.json"]["file_format"] == "JSON"
    assert not tree["api/obj/Debug/net8.0/Api.AssemblyInfo.cs"]["mapped"]
