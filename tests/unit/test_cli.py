from codespyglass.cli import main


def test_version_prints_version(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == "codespyglass 1.0.0"


def test_scan_help_is_available(capsys):
    assert main(["scan", "--help"]) == 0
    assert "PATH" in capsys.readouterr().out


def test_gitlab_integration_cli_writes_separate_json(tmp_path, monkeypatch, capsys):
    import json

    from codespyglass.integrations.base import IntegrationCapabilities, IntegrationResult

    monkeypatch.setattr(
        "codespyglass.cli.collect_gitlab",
        lambda *args, **kwargs: IntegrationResult(
            "gitlab", "group/project", "completed", IntegrationCapabilities("gitlab", "test")
        ),
    )
    output = tmp_path / "nested" / "gitlab.json"
    assert main(["integrate", "gitlab", "group/project", "--output", str(output)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["provider"] == "gitlab"
    assert "GitLab integration completed" in capsys.readouterr().out


def test_azure_devops_git_cli_writes_separate_json(tmp_path, monkeypatch, capsys):
    import json

    from codespyglass.integrations.base import IntegrationCapabilities, IntegrationResult

    monkeypatch.setattr(
        "codespyglass.cli.collect_azure_devops_git",
        lambda *args, **kwargs: IntegrationResult(
            "azure_devops_git",
            "org/project/repo",
            "completed",
            IntegrationCapabilities("azure_devops_git", "test"),
        ),
    )
    output = tmp_path / "nested" / "azdo.json"
    assert (
        main(["integrate", "azure-devops-git", "org", "project", "repo", "--output", str(output)])
        == 0
    )
    assert json.loads(output.read_text(encoding="utf-8"))["provider"] == "azure_devops_git"
    assert "Azure DevOps Git integration completed" in capsys.readouterr().out


def test_azure_boards_cli_writes_separate_json(tmp_path, monkeypatch, capsys):
    import json

    from codespyglass.integrations.base import IntegrationCapabilities, IntegrationResult

    monkeypatch.setattr(
        "codespyglass.cli.collect_azure_boards",
        lambda *args, **kwargs: IntegrationResult(
            "azure_boards",
            "org/project",
            "completed",
            IntegrationCapabilities("azure_boards", "test"),
        ),
    )
    output = tmp_path / "nested" / "boards.json"
    assert main(["integrate", "azure-boards", "org", "project", "--output", str(output)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["provider"] == "azure_boards"
    assert "Azure Boards integration completed" in capsys.readouterr().out


def test_jira_cli_writes_separate_json(tmp_path, monkeypatch, capsys):
    import json

    from codespyglass.integrations.base import IntegrationCapabilities, IntegrationResult

    monkeypatch.setattr(
        "codespyglass.cli.collect_jira_cloud",
        lambda *args, **kwargs: IntegrationResult(
            "jira_cloud", "PROJ", "completed", IntegrationCapabilities("jira_cloud", "test")
        ),
    )
    output = tmp_path / "nested" / "jira.json"
    assert (
        main(
            ["integrate", "jira", "https://example.atlassian.net", "PROJ", "--output", str(output)]
        )
        == 0
    )
    assert json.loads(output.read_text(encoding="utf-8"))["provider"] == "jira_cloud"
    assert "Jira Cloud integration completed" in capsys.readouterr().out


def test_bitbucket_cloud_cli_writes_separate_json(tmp_path, monkeypatch, capsys):
    import json

    from codespyglass.integrations.base import IntegrationCapabilities, IntegrationResult

    monkeypatch.setattr(
        "codespyglass.cli.collect_bitbucket_cloud",
        lambda *args, **kwargs: IntegrationResult(
            "bitbucket_cloud",
            "workspace/repo",
            "completed",
            IntegrationCapabilities("bitbucket_cloud", "test"),
        ),
    )
    output = tmp_path / "nested" / "bitbucket.json"
    assert main(["integrate", "bitbucket-cloud", "workspace", "repo", "--output", str(output)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["provider"] == "bitbucket_cloud"
    assert "Bitbucket Cloud integration completed" in capsys.readouterr().out


def test_youtrack_cli_writes_separate_json(tmp_path, monkeypatch, capsys):
    import json

    from codespyglass.integrations.base import IntegrationCapabilities, IntegrationResult

    monkeypatch.setattr(
        "codespyglass.cli.collect_youtrack",
        lambda *args, **kwargs: IntegrationResult(
            "youtrack", "PROJECT", "completed", IntegrationCapabilities("youtrack", "test")
        ),
    )
    output = tmp_path / "nested" / "youtrack.json"
    assert (
        main(
            [
                "integrate",
                "youtrack",
                "https://youtrack.example.com",
                "PROJECT",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    assert json.loads(output.read_text(encoding="utf-8"))["provider"] == "youtrack"
    assert "YouTrack integration completed" in capsys.readouterr().out


def test_azure_devops_tfvc_cli_writes_separate_json(tmp_path, monkeypatch, capsys):
    import json

    from codespyglass.integrations.base import IntegrationCapabilities, IntegrationResult

    monkeypatch.setattr(
        "codespyglass.cli.collect_azure_devops_tfvc",
        lambda *args, **kwargs: IntegrationResult(
            "azure_devops_tfvc",
            "org/project",
            "completed",
            IntegrationCapabilities("azure_devops_tfvc", "test"),
        ),
    )
    output = tmp_path / "nested" / "tfvc.json"
    assert (
        main(
            [
                "integrate",
                "azure-devops-tfvc",
                "org",
                "project",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    assert json.loads(output.read_text(encoding="utf-8"))["provider"] == "azure_devops_tfvc"
    assert "Azure DevOps TFVC integration completed" in capsys.readouterr().out


def test_hosted_integration_can_encrypt_reviewer_names_and_write_decryptable_map(
    tmp_path, monkeypatch, capsys
):
    import json

    from codespyglass.identity_crypto import decrypt_identity_map
    from codespyglass.integrations.base import (
        HostedEvidence,
        IntegrationCapabilities,
        IntegrationResult,
    )

    monkeypatch.setattr("codespyglass.cli._prompt_seed", lambda _prompt: "test encryption seed")
    monkeypatch.setattr(
        "codespyglass.cli.collect_github",
        lambda *args, **kwargs: IntegrationResult(
            "github",
            "owner/repo",
            "completed",
            IntegrationCapabilities("github", "test", pull_requests=True, reviews=True),
            [
                HostedEvidence(
                    "pull_request",
                    "42",
                    reviewers=("reviewer-login",),
                    review_states=("reviewer-login:approved",),
                    detail="author=author-login; draft=False",
                )
            ],
        ),
    )
    output = tmp_path / "hosted" / "github.json"
    assert (
        main(
            [
                "integrate",
                "github",
                "owner/repo",
                "--output",
                str(output),
                "--encrypt-developer-identities",
            ]
        )
        == 0
    )
    captured = capsys.readouterr()
    artifact = json.loads(output.read_text(encoding="utf-8"))
    private_map_path = output.with_name("github.identities.enc.json")
    private_map = decrypt_identity_map(
        private_map_path.read_text(encoding="utf-8"), "test encryption seed"
    )
    evidence = artifact["evidence"][0]
    assert "reviewer-login" not in output.read_text(encoding="utf-8")
    assert "author-login" not in output.read_text(encoding="utf-8")
    assert evidence["reviewers"][0].startswith("DEV-")
    assert evidence["review_states"][0].endswith(":approved")
    assert "author=DEV-" in evidence["detail"]
    assert {value["name"] for value in private_map.values()} == {
        "reviewer-login",
        "author-login",
    }
    assert "Encrypted developer identity map written" in captured.out


def test_hosted_identity_encryption_requires_interactive_nonempty_matching_seed(
    capsys, monkeypatch, tmp_path
):
    output = tmp_path / "github.json"
    monkeypatch.setattr("codespyglass.cli.sys.stdin.isatty", lambda: False)
    assert (
        main(
            [
                "integrate",
                "github",
                "owner/repo",
                "--output",
                str(output),
                "--encrypt-developer-identities",
            ]
        )
        == 2
    )
    assert "interactive terminal" in capsys.readouterr().err

    prompts = iter(("", ""))
    monkeypatch.setattr("codespyglass.cli._prompt_seed", lambda _prompt: next(prompts))
    assert (
        main(
            [
                "integrate",
                "github",
                "owner/repo",
                "--output",
                str(output),
                "--encrypt-developer-identities",
            ]
        )
        == 2
    )
    assert "seed must not be empty" in capsys.readouterr().err


def test_agent_bundle_cli_writes_selective_redacted_artifact(tmp_path, capsys):
    import json

    source = tmp_path / "results.json"
    source.write_text(
        json.dumps(
            {
                "scan_id": "scan-1",
                "findings": [
                    {
                        "id": "FINDING-1",
                        "title": "Example",
                        "summary": "Evidence for dev@example.com",
                        "evidence": [{"kind": "source", "path": "C:\\Users\\user\\src.py"}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "bundle.json"
    assert (
        main(
            [
                "agent-bundle",
                str(source),
                "--output",
                str(output),
                "--finding-id",
                "FINDING-1",
            ]
        )
        == 0
    )
    bundle_text = output.read_text(encoding="utf-8")
    bundle = json.loads(bundle_text)
    assert [item["id"] for item in bundle["findings"]] == ["FINDING-1"]
    assert "dev@example.com" not in bundle_text
    assert "C:\\Users" not in bundle_text
    assert "Redacted agent bundle written" in capsys.readouterr().out
    assert main(["agent-bundle", str(source), "--output", str(output)]) == 2
    assert "use --force" in capsys.readouterr().err


def test_agent_bundle_cli_defaults_to_all_sections_and_applies_budget_options(tmp_path, capsys):
    import json

    source = tmp_path / "results.json"
    source.write_text(
        json.dumps(
            {
                "scan_id": "scan-1",
                "findings": [
                    {
                        "id": f"FINDING-{index:03d}",
                        "title": "Example",
                        "summary": "Many files.",
                        "evidence": [
                            {"kind": "file", "path": f"src/file_{row:04d}.py"} for row in range(500)
                        ],
                    }
                    for index in range(40)
                ],
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "bundle.json"
    assert main(["agent-bundle", str(source), "--output", str(output), "--max-examples", "3"]) == 0
    bundle = json.loads(output.read_text(encoding="utf-8"))
    assert bundle["included_sections"][0] == "brief"
    assert "priorities" in bundle and "scope" in bundle
    assert {len(item["evidence"]) for item in bundle["findings"]} == {3}
    assert {item["evidence_omitted"] for item in bundle["findings"]} == {497}
    capsys.readouterr()

    assert (
        main(
            [
                "agent-bundle",
                str(source),
                "--output",
                str(output),
                "--force",
                "--section",
                "findings",
                "--max-bytes",
                "1000",
            ]
        )
        == 0
    )
    bundle = json.loads(output.read_text(encoding="utf-8"))
    assert bundle["included_sections"] == ["findings"]
    assert bundle["budget"]["within_budget"] is False
    assert "larger than --max-bytes 1000" in capsys.readouterr().err

    assert (
        main(["agent-bundle", str(source), "--output", str(output), "--force", "--max-bytes", "5"])
        == 2
    )
    assert "max bytes must be an integer" in capsys.readouterr().err


def test_scan_rejects_output_holding_only_findings_markdown(capsys, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    output = tmp_path / "out"
    output.mkdir()
    (output / "findings.md").write_text("keep existing", encoding="utf-8")

    assert main(["scan", str(project), "--minimal", "--output", str(output)]) == 2
    assert (output / "findings.md").read_text(encoding="utf-8") == "keep existing"
    assert "findings.md" in capsys.readouterr().err
    assert main(["scan", str(project), "--minimal", "--output", str(output), "--force"]) == 0
    assert (
        (output / "findings.md")
        .read_text(encoding="utf-8")
        .startswith("# CodeSpyglass findings: complete evidence")
    )


def test_scan_rejects_missing_path(capsys, tmp_path):
    missing = tmp_path / "missing"
    assert main(["scan", str(missing)]) == 2
    assert "does not exist" in capsys.readouterr().err


def test_scan_rejects_existing_artifacts_without_force(capsys, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    output = tmp_path / "out"
    output.mkdir()
    (output / "report.md").write_text("keep existing", encoding="utf-8")

    assert main(["scan", str(project), "--minimal", "--output", str(output)]) == 2
    assert (output / "report.md").read_text(encoding="utf-8") == "keep existing"
    assert "use --force" in capsys.readouterr().err


def test_scan_returns_fatal_code_for_output_write_failure(capsys, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    output = tmp_path / "out"
    output.mkdir()
    (output / "report.md").mkdir()

    assert main(["scan", str(project), "--minimal", "--output", str(output), "--force"]) == 1
    assert "unable to write scan output" in capsys.readouterr().err
    assert list(output.glob(".*.tmp")) == []


def test_scan_returns_usage_code_for_unknown_option(capsys, tmp_path):
    project = tmp_path / "project"
    project.mkdir()

    assert main(["scan", str(project), "--unknown-option"]) == 2
    assert "unrecognized arguments" in capsys.readouterr().err


def test_scan_rejects_invalid_or_reversed_git_dates(capsys, tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(
        "codespyglass.cli.write_scan",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("scan should not run")),
    )

    assert main(["scan", str(project), "--since", "2026-02-30"]) == 2
    assert "date must use YYYY-MM-DD" in capsys.readouterr().err
    assert main(["scan", str(project), "--since", "2026-12-31", "--until", "2026-01-01"]) == 2
    assert "--since must be on or before --until" in capsys.readouterr().err


def test_scan_writes_report_csv_and_json(tmp_path, capsys):
    import csv
    import json

    project = tmp_path / "project"
    project.mkdir()
    (project / "main.py").write_text(
        "import logging\n"
        "logging.warning('private event payload')\n"
        "def long_function():\n" + "    value = 1\n" * 55,
        encoding="utf-8",
    )
    (project / "openapi.yaml").write_text("openapi: 3.1.0\n", encoding="utf-8")
    (project / "asset.bin").write_bytes(b"\x00binary")
    output = tmp_path / "out"

    assert (
        main(
            [
                "scan",
                str(project),
                "--minimal",
                "--output",
                str(output),
                "--since",
                "2026-01-01",
                "--until",
                "2026-12-31",
            ]
        )
        == 0
    )
    assert {path.name for path in output.iterdir()} == {
        "report.html",
        "evidence.html",
        "report.md",
        "findings.md",
        "files.csv",
        "results.json",
    }
    payload = json.loads((output / "results.json").read_text(encoding="utf-8"))
    with (output / "files.csv").open(encoding="utf-8", newline="") as stream:
        csv_rows = list(csv.DictReader(stream))
    report = (output / "report.md").read_text(encoding="utf-8")
    html_report = (output / "report.html").read_text(encoding="utf-8")
    assert [row["path"] for row in csv_rows] == [row["path"] for row in payload["files"]]
    assert sum(int(row["loc"]) for row in csv_rows) == sum(row["loc"] for row in payload["files"])
    assert f"- Files inventoried: {len(csv_rows)}" in report
    from html import escape

    from codespyglass.renderers.line_units import format_kloc

    assert (
        "- Nonblank physical lines (LOC): "
        + escape(format_kloc(sum(row["loc"] for row in payload["files"])), quote=False)
        in report
    )
    assert all(f"(`{finding['id']}`)" in report for finding in payload["findings"])
    assert "<!doctype html>" in html_report
    assert "2. Analysis" in html_report
    assert (
        html_report.index("1. Composition")
        < html_report.index("2. Analysis")
        < html_report.index("3. What is missing")
    )
    assert payload["priority_assessment_contract_version"] == "1.0"
    assert payload["priority_assessments"]
    assert "## What to fix first" in report
    for assessment in payload["priority_assessments"]:
        assert assessment["title"] in report
    assert "Metric explanations and evidence" in html_report
    assert all(finding["id"] in html_report for finding in payload["findings"])
    assert payload["started_at"].endswith("Z")
    assert payload["finished_at"].endswith("Z")
    assert payload["started_at"] <= payload["finished_at"]
    assert payload["scope"]["analysis_profile"] == "minimal"
    assert payload["scope"]["history_since"] == "2026-01-01"
    assert payload["scope"]["history_until"] == "2026-12-31"
    layer = next(item for item in payload["application_layers"] if item["path"] == "main.py")
    assert layer["layer"] == "unknown"
    assert layer["rule_id"].startswith("codespyglass.application_layer.path_rules.")
    assert payload["application_layer_classifier"]["version"] == "1.0"
    assert "## Application layer context" in report
    assert f"Classified **0/{len(csv_rows)}** inventoried files" in report
    binary_file = next(item for item in payload["files"] if item["path"] == "asset.bin")
    assert binary_file["is_binary"] is True
    assert binary_file["loc"] == 0
    complexity = next(item for item in payload["analyzers"] if item["name"] == "complexity")
    assert complexity["status"] == "completed"
    assert any(item["name"] == "observability_standards" for item in payload["analyzers"])
    assert any(item["id"] == "COMPLEXITY-HOTSPOT-001" for item in payload["findings"])
    assert any(item["id"] == "OBSERVABILITY-EVIDENCE-001" for item in payload["findings"])
    assert any(item["id"] == "STANDARDS-EVIDENCE-001" for item in payload["findings"])
    assert "private event payload" not in report
    assert "written" in capsys.readouterr().out


def test_scan_isolates_analyzer_failure_and_writes_remaining_artifacts(tmp_path, monkeypatch):
    import json

    from codespyglass.cli import main

    project = tmp_path / "project"
    project.mkdir()
    (project / "main.py").write_text("print('still scanned')\n", encoding="utf-8")
    monkeypatch.setattr(
        "codespyglass.scan.analyze_repository",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("sensitive detail must not leak")
        ),
    )

    assert main(["scan", str(project), "--minimal", "--output", str(tmp_path / "out")]) == 0

    payload = json.loads((tmp_path / "out" / "results.json").read_text(encoding="utf-8"))
    status = next(item for item in payload["analyzers"] if item["name"] == "repository_hygiene")
    failure = next(
        item for item in payload["findings"] if item["id"] == "ANALYZER-FAILED-REPOSITORY_HYGIENE"
    )
    assert status["status"] == "failed"
    assert "RuntimeError" in status["message"]
    assert all("sensitive detail" not in str(item) for item in payload["findings"])
    assert len(payload["files"]) == 1
    assert failure["category"] == "analyzer_status"


def test_scan_reports_unreadable_inventory_files_as_partial(tmp_path, monkeypatch):
    import json

    from codespyglass.analyzers.inventory import inventory_file as real_inventory_file

    project = tmp_path / "project"
    project.mkdir()
    unreadable = project / "private.py"
    unreadable.write_text("pass\n", encoding="utf-8")
    (project / "readable.py").write_text("pass\n", encoding="utf-8")

    def inventory_with_permission_error(path, root):
        if path == unreadable:
            raise PermissionError("test-only permission failure")
        return real_inventory_file(path, root)

    monkeypatch.setattr("codespyglass.scan.inventory_file", inventory_with_permission_error)
    output = tmp_path / "out"
    assert main(["scan", str(project), "--minimal", "--output", str(output)]) == 0

    payload = json.loads((output / "results.json").read_text(encoding="utf-8"))
    status = next(item for item in payload["analyzers"] if item["name"] == "inventory")
    finding = next(item for item in payload["findings"] if item["id"] == "INVENTORY-UNREADABLE-001")
    assert status["status"] == "partial"
    assert finding["evidence"][0]["path"] == "private.py"
    assert [item["path"] for item in payload["files"]] == ["readable.py"]


def test_scan_excludes_custom_output_and_cli_excludes_from_all_analyzers(tmp_path):
    import json

    project = tmp_path / "project"
    project.mkdir()
    (project / "src").mkdir()
    (project / "src" / "main.py").write_text("pass\n", encoding="utf-8")
    excluded = project / "skip"
    excluded.mkdir()
    (excluded / "test_skip.py").write_text("pass\n", encoding="utf-8")
    (excluded / ".env").write_text("TOKEN=not-a-secret\n", encoding="utf-8")
    (excluded / "azure-pipelines.yml").write_text("steps: []\n", encoding="utf-8")
    (excluded / "package.json").write_text('{"dependencies":{"example":"1.0.0"}}', encoding="utf-8")
    output = project / "custom-reports"

    args = ["scan", str(project), "--minimal", "--output", str(output), "--exclude", "skip"]
    assert main(args) == 0
    assert main([*args, "--force"]) == 0

    payload = json.loads((output / "results.json").read_text(encoding="utf-8"))
    report = (output / "report.md").read_text(encoding="utf-8")
    all_evidence = str(payload["findings"])
    assert [item["path"] for item in payload["files"]] == ["src/main.py"]
    assert payload["dependencies"] == []
    assert "test_skip.py" not in all_evidence
    assert ".env" not in all_evidence
    assert "azure-pipelines.yml" not in all_evidence
    assert payload["scope"]["excluded_output_paths"] == ["custom-reports"]
    assert "custom-reports" in report


def test_installed_console_entrypoint_prints_version():
    import os
    import subprocess
    import sys
    from pathlib import Path

    executable = Path(sys.executable).with_name(
        "codespyglass" + (".exe" if os.name == "nt" else "")
    )
    if not executable.exists():
        import pytest

        pytest.skip("CodeSpyglass console entry point is not installed")

    result = subprocess.run(
        [str(executable), "--version"], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0
    assert result.stdout.strip() == "codespyglass 1.0.0"


def test_decrypt_identities_cli_prompts_and_emits_csv(tmp_path, capsys, monkeypatch):
    from codespyglass.identity_crypto import encrypt_identity_map

    encrypted_path = tmp_path / "developers.enc.json"
    encrypted_path.write_text(
        encrypt_identity_map(
            {
                "DEV-123": {
                    "name": "Ada",
                    "email": "ada@example.invalid",
                    "activity_by_year": '{"2025":{"commits":2,"files_changed":3}}',
                }
            },
            "seed",
        ),
        encoding="utf-8",
    )

    class InteractiveInput:
        @staticmethod
        def isatty():
            return True

    monkeypatch.setattr("codespyglass.cli.sys.stdin", InteractiveInput())
    monkeypatch.setattr("codespyglass.cli.getpass.getpass", lambda _prompt: "seed")

    assert main(["decrypt-identities", str(encrypted_path)]) == 0
    output = capsys.readouterr().out
    assert "developer_id,name,email" in output
    assert "DEV-123,Ada,ada@example.invalid" in output
    assert "activity_by_year" in output
    assert "2025" in output


def test_scan_default_tracking_refuses_noninteractive_stdin(tmp_path, capsys):
    project = tmp_path / "repo"
    project.mkdir()
    assert main(["scan", str(project)]) == 2
    assert "interactive terminal" in capsys.readouterr().err


def test_scan_default_profile_keeps_online_lookups_and_encrypted_tracking(
    tmp_path, capsys, monkeypatch
):
    from inspect import signature

    from codespyglass.scan import write_scan

    project = tmp_path / "repo"
    project.mkdir()
    captured = {}
    prompts = []

    def capture_scan(*args, **kwargs):
        captured.update(signature(write_scan).bind(*args, **kwargs).arguments)

    def prompt_seed(prompt):
        prompts.append(prompt)
        return "synthetic-seed"

    monkeypatch.setattr("codespyglass.cli.write_scan", capture_scan)
    monkeypatch.setattr("codespyglass.cli._prompt_seed", prompt_seed)

    assert main(["scan", str(project)]) == 0
    assert prompts == ["Encryption seed: ", "Confirm encryption seed: "]
    assert captured["identity_seed"] == "synthetic-seed"
    assert captured["vulnerability_mode"] == "online"
    assert captured["include_package_licenses"] is True
    assert captured["analysis_profile"] == "full"
    assert "sends package names, versions, and ecosystems" in capsys.readouterr().err


def test_scan_rejects_empty_seed_before_running_scan(tmp_path, capsys, monkeypatch):
    project = tmp_path / "repo"
    project.mkdir()
    monkeypatch.setattr(
        "codespyglass.cli.write_scan",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("scan should not run")),
    )
    for seed in ("", "   "):
        monkeypatch.setattr("codespyglass.cli._prompt_seed", lambda _prompt, seed=seed: seed)
        assert main(["scan", str(project)]) == 2
        assert "encryption seed must not be empty" in capsys.readouterr().err


def test_developer_mapping_requires_tracking_and_valid_json(tmp_path, capsys, monkeypatch):
    project = tmp_path / "repo"
    project.mkdir()
    mapping = tmp_path / "mapping.json"
    mapping.write_text("not json", encoding="utf-8")

    assert main(["scan", str(project), "--minimal", "--developer-mapping", str(mapping)]) == 2
    assert "requires developer tracking" in capsys.readouterr().err

    monkeypatch.setattr(
        "codespyglass.cli.write_scan",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("scan should not run")),
    )
    assert (
        main(
            [
                "scan",
                str(project),
                "--developer-mapping",
                str(mapping),
            ]
        )
        == 2
    )
    assert "could not be read as valid JSON" in capsys.readouterr().err


def test_online_vulnerability_mode_displays_transfer_notice(tmp_path, capsys, monkeypatch):
    project = tmp_path / "repo"
    project.mkdir()
    monkeypatch.setattr("codespyglass.cli.write_scan", lambda *_args, **_kwargs: None)

    assert (
        main(["scan", str(project), "--no-developer-tracking", "--vulnerability-scan", "online"])
        == 0
    )
    assert "sends package names, versions, and ecosystems" in capsys.readouterr().err


def test_license_scan_requires_online_mode(tmp_path, capsys, monkeypatch):
    project = tmp_path / "repo"
    project.mkdir()
    monkeypatch.setattr(
        "codespyglass.cli.write_scan",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("scan should not run")),
    )
    assert (
        main(
            [
                "scan",
                str(project),
                "--no-developer-tracking",
                "--vulnerability-scan",
                "offline",
                "--license-scan",
            ]
        )
        == 2
    )
    assert "requires --vulnerability-scan online" in capsys.readouterr().err


def test_agent_commentary_cli_writes_separate_redacted_artifact(tmp_path, capsys):
    import json

    from codespyglass.agent_bundle import create_agent_bundle

    bundle = tmp_path / "bundle.json"
    bundle.write_text(
        create_agent_bundle(
            json.dumps(
                {
                    "scan_id": "scan-cli",
                    "schema_version": "1.0",
                    "findings": [{"id": "QUALITY-001", "summary": "example"}],
                }
            )
        ),
        encoding="utf-8",
    )
    response = tmp_path / "response.md"
    response.write_text(
        "Review [QUALITY-001] from /home/private/project by dev@example.com.",
        encoding="utf-8",
    )
    output = tmp_path / "artifacts" / "commentary.json"

    assert (
        main(
            [
                "agent-commentary",
                str(bundle),
                str(response),
                "--output",
                str(output),
                "--assistant",
                "Codex",
                "--prompt-version",
                "1.0",
                "--created-at",
                "2026-11-12T12:00:00Z",
            ]
        )
        == 0
    )
    artifact = json.loads(output.read_text(encoding="utf-8"))
    assert artifact["source"]["scan_id"] == "scan-cli"
    assert artifact["referenced_finding_ids"] == ["QUALITY-001"]
    assert "dev@example.com" not in artifact["commentary_markdown"]
    assert "/home/private/project" not in artifact["commentary_markdown"]
    assert "Attributed agent commentary written" in capsys.readouterr().out
    assert bundle.exists() and response.exists()


def test_agent_commentary_cli_rejects_invalid_reference_and_overwrite(tmp_path, capsys):
    import json

    from codespyglass.agent_bundle import create_agent_bundle

    bundle = tmp_path / "bundle.json"
    bundle.write_text(
        create_agent_bundle(
            json.dumps({"scan_id": "scan-cli", "findings": [{"id": "QUALITY-001"}]})
        ),
        encoding="utf-8",
    )
    response = tmp_path / "response.md"
    response.write_text("Review [UNKNOWN-999].", encoding="utf-8")
    output = tmp_path / "commentary.json"
    args = [
        "agent-commentary",
        str(bundle),
        str(response),
        "--output",
        str(output),
        "--assistant",
        "Codex",
        "--prompt-version",
        "1.0",
    ]
    assert main(args) == 2
    assert "not in the supplied bundle" in capsys.readouterr().err
    response.write_text("Review [QUALITY-001].", encoding="utf-8")
    assert main(args) == 0
    capsys.readouterr()
    assert main(args) == 2
    assert "already exists" in capsys.readouterr().err
