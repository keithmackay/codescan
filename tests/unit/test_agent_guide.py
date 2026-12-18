"""The agent guide ships in every delivery form and its links cannot silently rot."""

import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

from codespyglass.cli import main
from codespyglass.release import ReleaseError
from codespyglass.release_artifacts import (
    _ROOT_FILES,
    RELEASE_GUIDE_FILES,
    build_development_bundle,
)

PROJECT = Path(__file__).resolve().parents[2]
GUIDE = PROJECT / "AGENT_GUIDE.md"
PACKAGED = PROJECT / "src/codespyglass/data/AGENT_GUIDE.md"


def _relative_links(text: str) -> set[str]:
    targets = re.findall(r"\]\(([^)\s]+)\)", text)
    return {
        target.split("#", 1)[0]
        for target in targets
        if not re.match(r"[a-z]+:", target) and target.split("#", 1)[0]
    }


def test_every_relative_link_resolves_and_ships_in_the_release_payload():
    links = _relative_links(GUIDE.read_text(encoding="utf-8"))
    assert links
    for link in links:
        assert (GUIDE.parent / link).is_file(), f"{link} does not exist"
        assert link in _ROOT_FILES, f"{link} is linked but not shipped in the release payload"


def test_payload_guide_files_exist_and_include_the_guide():
    assert "AGENT_GUIDE.md" in RELEASE_GUIDE_FILES
    for name in RELEASE_GUIDE_FILES:
        assert (PROJECT / name).is_file(), name


def test_packaged_copy_matches_the_top_level_guide():
    assert PACKAGED.read_bytes() == GUIDE.read_bytes(), (
        "run: cp AGENT_GUIDE.md src/codespyglass/data/AGENT_GUIDE.md"
    )


def test_release_bundle_from_this_repository_contains_the_guide_and_linked_docs(tmp_path):
    options = {
        "release_id": "0.1.0-dev.1",
        "source_revision": "a" * 40,
        "created_at": datetime(2026, 12, 18, tzinfo=UTC),
    }
    first = build_development_bundle(PROJECT, tmp_path / "one", **options)
    second = build_development_bundle(PROJECT, tmp_path / "two", **options)
    assert first["archive_sha256"] == second["archive_sha256"]
    with zipfile.ZipFile(first["archive"]) as archive:
        names = set(archive.namelist())
        assert set(RELEASE_GUIDE_FILES) <= names
        assert "src/codespyglass/data/AGENT_GUIDE.md" in names
        assert archive.read("AGENT_GUIDE.md") == GUIDE.read_bytes()
        assert not any(name.startswith(("docs/research", "docs/plans")) for name in names)


def test_bundle_fails_closed_when_the_guide_or_a_linked_doc_is_missing(tmp_path):
    for missing in ("AGENT_GUIDE.md", "docs/PRIVACY.md"):
        source = tmp_path / missing.replace("/", "_")
        (source / "src/codespyglass").mkdir(parents=True)
        (source / "install").mkdir()
        (source / "docs").mkdir()
        for name in (
            "pyproject.toml",
            "uv.lock",
            "README.md",
            "CodeSpyglass.cmd",
            "CodeSpyglass.command",
            "codespyglass.sh",
            "install/bootstrap.sh",
            "install/bootstrap.ps1",
            "install/uv-pins.tsv",
            "src/codespyglass/__init__.py",
            *(name for name in RELEASE_GUIDE_FILES if name != missing),
        ):
            (source / name).write_text("fixture\n")
        with pytest.raises(ReleaseError):
            build_development_bundle(
                source,
                tmp_path / f"out-{source.name}",
                release_id="0.1.0-dev.1",
                source_revision="a" * 40,
            )


def test_agent_guide_command_prints_and_writes_the_guide(tmp_path, capsys):
    assert main(["agent-guide"]) == 0
    assert capsys.readouterr().out == GUIDE.read_text(encoding="utf-8")
    target = tmp_path / "nested" / "GUIDE.md"
    assert main(["agent-guide", "--output", str(target)]) == 0
    assert target.read_bytes() == GUIDE.read_bytes()
    assert main(["agent-guide", "--output", str(target)]) == 2
    assert "use --force" in capsys.readouterr().err
    target.write_text("old")
    assert main(["agent-guide", "--output", str(target), "--force"]) == 0
    assert target.read_bytes() == GUIDE.read_bytes()
