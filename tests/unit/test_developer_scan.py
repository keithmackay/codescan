import csv
import json
import os
import subprocess

from codespyglass.cli import main
from codespyglass.scan import write_scan


def _repository(path, *, identity="Private Author", email="private@example.invalid"):
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    (path / "main.py").write_text("print(1)\n")
    subprocess.run(["git", "-C", str(path), "add", "main.py"], check=True)
    environment = os.environ | {
        "GIT_AUTHOR_NAME": identity,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": identity,
        "GIT_COMMITTER_EMAIL": email,
        "GIT_AUTHOR_DATE": "2026-06-01T12:00:00Z",
        "GIT_COMMITTER_DATE": "2026-06-01T12:00:00Z",
    }
    subprocess.run(
        ["git", "-C", str(path), "commit", "-qm", "initial"], env=environment, check=True
    )


def test_nested_pseudonyms_and_explicit_private_decoder_reconcile_without_identity_leaks(tmp_path):
    root = tmp_path / "target"
    _repository(root / "api")
    _repository(root / "web")
    output = tmp_path / "report"
    decoder = tmp_path / "private" / "decoder.csv"
    decoder.parent.mkdir()
    handles = tmp_path / "handles.json"
    handles.write_text(
        json.dumps(
            {
                "format_version": 1,
                "mappings": [
                    {
                        "name": "Private Author",
                        "email": "private@example.invalid",
                        "github_handle": "verified-by-operator",
                    }
                ],
            }
        )
    )
    write_scan(
        root,
        output,
        vulnerability_mode=None,
        include_package_licenses=False,
        developer_pseudonyms=True,
        developer_decoder_path=decoder,
        developer_handle_mapping_path=handles,
    )
    result = json.loads((output / "results.json").read_text())
    activity = result["developer_activity"]
    assert activity["status"] == "completed"
    assert activity["identity_mode"] == "scan_local"
    assert activity["totals"]["commits"] == 2
    assert len(activity["developers"]) == 1
    assert activity["developers"][0]["id"] == "dev01"
    assert activity["developers"][0]["repository_count"] == 2
    assert sum(row["commits"] for row in activity["timeline"]) == 2
    assert sum(row["commits"] for row in activity["repository_developers"]) == 2
    assert {row["repository"] for row in activity["areas"]} == {"api", "web"}
    for name in ["results.json", "report.html", "report.md"]:
        public = (output / name).read_text()
        assert "Private Author" not in public and "private@example.invalid" not in public
        assert "verified-by-operator" not in public
        assert "dev 01" in public
    assert not (output / "developer-identities.enc.json").exists()
    rows = list(csv.DictReader(decoder.open()))
    assert len(rows) == 1
    assert rows[0]["github_handle"] == "verified-by-operator"
    assert "Private Author" in decoder.read_text()
    if os.name == "posix":
        assert decoder.stat().st_mode & 0o777 == 0o600


def test_cli_minimal_can_explicitly_enable_scan_local_developers_without_seed_prompt(
    tmp_path, monkeypatch
):
    root = tmp_path / "repo"
    _repository(root)
    monkeypatch.setattr(
        "codespyglass.cli._prompt_seed",
        lambda _: (_ for _ in ()).throw(AssertionError("unexpected seed prompt")),
    )
    output = tmp_path / "out"
    assert (
        main(
            [
                "scan",
                str(root),
                "--minimal",
                "--developer-pseudonyms",
                "--report-layout",
                "overall",
                "--activity-view",
                "aggregate",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    result = json.loads((output / "results.json").read_text())
    assert result["scope"]["analysis_profile"] == "custom"
    assert result["developer_activity"]["totals"]["commits"] == 1


def test_decoder_inside_shared_output_is_rejected_before_writing_scan(tmp_path):
    root = tmp_path / "repo"
    _repository(root)
    output = tmp_path / "out"
    assert (
        main(
            [
                "scan",
                str(root),
                "--minimal",
                "--developer-decoder",
                str(output / "decoder.csv"),
                "--report-layout",
                "overall",
                "--activity-view",
                "aggregate",
                "--output",
                str(output),
            ]
        )
        == 2
    )
    assert not output.exists()


def test_failed_developer_collection_keeps_unknown_totals_and_sanitizes_exception(
    tmp_path, monkeypatch
):
    root = tmp_path / "repo"
    _repository(root)

    def fail(*args, **kwargs):
        raise RuntimeError("private identity payload")

    monkeypatch.setattr("codespyglass.scan.collect_developer_report", fail)
    output = tmp_path / "out"
    write_scan(
        root,
        output,
        vulnerability_mode=None,
        include_package_licenses=False,
        developer_pseudonyms=True,
    )
    result = json.loads((output / "results.json").read_text())
    assert result["developer_activity"]["status"] == "partial"
    assert result["developer_activity"]["totals"]["commits"] is None
    assert result["developer_activity"]["totals"]["file_change_entries"] is None
    assert (
        next(row for row in result["analyzers"] if row["name"] == "developer_activity")["status"]
        == "failed"
    )
    assert "private identity payload" not in (output / "results.json").read_text()


def test_invalid_handle_mapping_is_rejected_before_report_creation(tmp_path):
    root = tmp_path / "repo"
    _repository(root)
    invalid = tmp_path / "invalid.json"
    invalid.write_text(json.dumps({"dev01": "stale-alias-handle"}))
    output = tmp_path / "out"
    assert (
        main(
            [
                "scan",
                str(root),
                "--minimal",
                "--developer-decoder",
                str(tmp_path / "decoder.csv"),
                "--developer-handle-mapping",
                str(invalid),
                "--report-layout",
                "overall",
                "--activity-view",
                "aggregate",
                "--output",
                str(output),
            ]
        )
        == 2
    )
    assert not output.exists()
