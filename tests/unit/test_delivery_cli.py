"""User-facing offline delivery-work commands preserve target Git state."""

import json
import os
import subprocess
from pathlib import Path

from codespyglass.cli import main


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def _repository(root: Path) -> str:
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    _git(root, "config", "user.name", "Private Test Author")
    _git(root, "config", "user.email", "private@example.invalid")
    (root / "app.py").write_text("first\n", encoding="utf-8")
    _git(root, "add", "app.py")
    env = os.environ | {
        "GIT_AUTHOR_DATE": "2025-05-12T10:00:00+00:00",
        "GIT_COMMITTER_DATE": "2025-05-12T10:00:00+00:00",
    }
    subprocess.run(
        ["git", "-C", str(root), "commit", "-q", "-m", "feat: new capability"], env=env, check=True
    )
    return _git(root, "rev-parse", "HEAD")


def test_delivery_commands_classify_append_and_write_quarterly_report(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    root = tmp_path / "project"
    oid = _repository(root)
    config = tmp_path / "config"
    monkeypatch.setenv("CODESPYGLASS_CONFIG_DIR", str(config))
    head_before = _git(root, "rev-parse", "HEAD")
    refs_before = _git(root, "show-ref")

    assert main(["delivery", "commits", str(root)]) == 0
    listed = capsys.readouterr().out
    assert oid in listed and "Unknown" in listed
    assert "feat:" not in listed

    assert (
        main(
            [
                "delivery",
                "classify",
                str(root),
                "--commit",
                oid,
                "--category",
                "Innovation",
                "--reviewer",
                "reviewer-01",
                "--rationale",
                "Approved product capability work.",
            ]
        )
        == 0
    )
    classified = capsys.readouterr().out
    assert "No Git tag, note, branch, or commit was written." in classified

    output = tmp_path / "delivery-report"
    assert (
        main(
            [
                "delivery",
                "report",
                str(root),
                "--output",
                str(output),
                "--as-of",
                "2026-12-14T12:00:00Z",
            ]
        )
        == 0
    )
    capsys.readouterr()
    data_path, html_path = output / "delivery.json", output / "delivery.html"
    data = json.loads(data_path.read_text(encoding="utf-8"))
    assert len(data["quarters"]) == 12
    q2 = next(row for row in data["quarters"] if row["period"] == "2025-Q2")
    assert q2["counts"]["Innovation"] == 1
    assert q2["eligible_commits"] == 1
    assert oid not in data_path.read_text(encoding="utf-8")
    assert oid not in html_path.read_text(encoding="utf-8")
    assert _git(root, "rev-parse", "HEAD") == head_before
    assert _git(root, "show-ref") == refs_before


def test_delivery_report_requires_an_output_outside_target(tmp_path: Path, capsys) -> None:
    root = tmp_path / "project"
    _repository(root)

    result = main(["delivery", "report", str(root), "--output", str(root / "reports")])

    assert result == 2
    assert "outside the project folder" in capsys.readouterr().err
    assert not (root / "reports").exists()


def test_delivery_report_deduplicates_explicitly_selected_clone_histories(
    tmp_path: Path, capsys
) -> None:
    root = tmp_path / "project"
    _repository(root)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(root), str(clone)], check=True)
    output = tmp_path / "combined-report"

    result = main(
        [
            "delivery",
            "report",
            str(root),
            "--repository",
            str(clone),
            "--output",
            str(output),
            "--as-of",
            "2026-12-14T12:00:00Z",
        ]
    )

    assert result == 0
    capsys.readouterr()
    data = json.loads((output / "delivery.json").read_text(encoding="utf-8"))
    assert data["scope"]["repositories"] == 2
    assert data["coverage"]["eligible_commits"] == 1
    q2 = next(row for row in data["quarters"] if row["period"] == "2025-Q2")
    assert q2["counts"]["Unknown"] == 1
