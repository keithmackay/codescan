"""The GitHub permission list behind the documentation tables."""

from pathlib import Path

from codespyglass.insights.github_signals import GROUP_SPECS
from codespyglass.integrations.github_token import (
    GITHUB_PERMISSIONS,
    NOT_NEEDED_NOTE,
    github_permission_table,
)


def test_docs_tables_match_the_permission_list():
    root = Path(__file__).resolve().parents[2]
    for doc in (root / "README.md", root / "docs" / "EXECUTIVE_BRIEF.md"):
        body = doc.read_text()
        start = body.index("<!-- github-permissions:start")
        table = body[body.index("\n", start) + 1 : body.index("<!-- github-permissions:end -->")]
        assert table.strip() == github_permission_table(), f"regenerate the table in {doc.name}"
        assert NOT_NEEDED_NOTE in body
        assert "gh auth refresh -s read:project" in body


def test_every_permission_a_group_declares_is_in_the_table():
    labels = {item.label for item in GITHUB_PERMISSIONS}
    declared = {permission for spec in GROUP_SPECS.values() for permission in spec.permissions}
    named = {
        "Dependabot alerts (Read)", "Code scanning alerts (Read)", "Secret scanning alerts (Read)",
        "Checks (Read) and Commit statuses (Read)", "Metadata (Read)", "Actions (Read)",
        "Pull requests (Read)", "Issues (Read)", "Deployments (Read)", "Contents (Read)",
        "Administration (Read)",
    }  # fmt: skip
    assert named <= labels and declared - {p for p in declared if "read:project" in p} <= labels
    rows = github_permission_table().splitlines()[2:]
    assert len(rows) == len(GITHUB_PERMISSIONS)
    assert all(row.endswith("| yes |") for row in rows)  # every listed permission is read today
