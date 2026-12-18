"""Every analyzer that reports partial or skipped says which limit or condition it hit.

The scans below are representative: a blobless partial clone of a small mixed-language
project with an unparsable file, SQL without a dialect, an unreadable coverage
artifact and a lowered composition-graph cap; a collection folder whose root is not a
repository; and a section-restricted scan. Every partial or skipped status they produce
must carry a specific, non-empty reason. A partial reason must include a count or limit.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from codespyglass import composition_graph
from codespyglass.analyzers.inventory import FileInventory
from codespyglass.cli import main
from codespyglass.composition_graph import (
    build_composition_graph,
    composition_status_message,
    parse_byte_size,
    validate_graph_max_bytes,
    validate_graph_max_call_sites,
    validate_graph_max_nodes,
)
from codespyglass.languages.runner import analyze_languages
from codespyglass.repository_activity import (
    RepositoryActivity,
    RepositoryActivityReport,
    activity_status_message,
)

# Messages that state a status, or counts alone, without saying why the result is incomplete.
GENERIC = re.compile(
    r"^(?:partial|skipped|incomplete|unavailable|failed|analyzer failed|not available|"
    r"see (?:the )?report|n/?a|none)\.?$",
    re.IGNORECASE,
)
COUNT_ONLY = (
    re.compile(r"^\d+ repository record\(s\); presentation=\w+\.$"),
    re.compile(
        r"^\d+ source-file nodes; \d+ directed static call links\. "
        r"Unresolved calls and coverage limits are reported separately\.$"
    ),
    re.compile(
        r"^Parsed \d+/\d+ file\(s\); [\w-]+; "
        r"per-metric applicability and coverage are reported separately\.$"
    ),
    re.compile(
        r"^Pseudonymous author evidence across selected local Git roots; "
        r"decoder identities are separate\.$"
    ),
)


def reason_problem(status: dict) -> str | None:
    """Why a status's reason is missing or generic, or None when it is specific."""
    if status["status"] not in {"partial", "skipped"}:
        return None
    message = (status.get("message") or "").strip()
    if not message:
        return "empty reason"
    if GENERIC.match(message) or len(message.split()) < 4:
        return "generic reason"
    if any(pattern.match(message) for pattern in COUNT_ONLY):
        return "counts without the cause"
    if status["status"] == "partial" and not re.search(r"\d", message):
        return "partial reason names no count or limit"
    return None


def _git(repo: Path, *args: str) -> None:
    environment = os.environ | {
        "GIT_AUTHOR_NAME": "Dev",
        "GIT_AUTHOR_EMAIL": "dev@example.invalid",
        "GIT_COMMITTER_NAME": "Dev",
        "GIT_COMMITTER_EMAIL": "dev@example.invalid",
        "GIT_AUTHOR_DATE": "2026-03-01T12:00:00+00:00",
        "GIT_COMMITTER_DATE": "2026-03-01T12:00:00+00:00",
    }
    subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, env=environment
    )


def _project(root: Path) -> None:
    files = {
        "app/main.py": "def f(x):\n    if x:\n        return g(x)\n    return 0\n\n\ndef g(y):\n"
        "    return y\n",
        "app/use.py": "from app.main import f\n\n\ndef h():\n    return f(1)\n",
        "app/broken.py": "def broken(:\n",
        "app/view.js": "function v() { return w(); }\nfunction w() { return 1; }\n",
        "app/client.generated.js": "function z() { return 1; }\n",
        "db/query.sql": "SELECT 1;\n",
        "coverage.xml": "<not-coverage/>\n",
        "README.md": "# Example\n",
    }
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@pytest.fixture(scope="module")
def partial_clone(tmp_path_factory) -> Path:
    base = tmp_path_factory.mktemp("status-reasons")
    origin = base / "origin"
    origin.mkdir()
    _git(origin, "init", "-q")
    _git(origin, "config", "uploadpack.allowFilter", "true")
    _project(origin)
    _git(origin, "add", "-A")
    _git(origin, "commit", "-qm", "feat: first")
    (origin / "app" / "use.py").write_text("def h():\n    return 2\n", encoding="utf-8")
    _git(origin, "commit", "-qam", "fix: second")
    clone = base / "clone"
    subprocess.run(
        ["git", "clone", "-q", "--filter=blob:none", f"file://{origin}", str(clone)],
        check=True,
        capture_output=True,
    )
    return clone


def _scan(target: Path, output: Path, *options: str) -> list[dict]:
    arguments = [
        "scan",
        str(target),
        "--output",
        str(output),
        "--vulnerability-scan",
        "disabled",
        "--no-license-scan",
        "--developer-pseudonyms",
        *options,
    ]
    assert main(arguments) == 0
    return json.loads((output / "results.json").read_text(encoding="utf-8"))["analyzers"]


def _problems(statuses: list[dict]) -> list[str]:
    return [
        f"{status['name']} ({status['status']}): {problem}: {status.get('message')!r}"
        for status in statuses
        if (problem := reason_problem(status))
    ]


def test_partial_clone_scan_gives_every_incomplete_analyzer_a_specific_reason(
    partial_clone, tmp_path
):
    statuses = _scan(partial_clone, tmp_path / "out", "--graph-max-nodes", "2")
    by_name = {status["name"]: status for status in statuses}
    # The scan must actually exercise the partial paths this test guards.
    for name in (
        "git_history",
        "repository_activity",
        "developer_activity",
        "composition_graph",
        "language.python",
        "language.sql",
        "tests_docs_discovery",
    ):
        assert by_name[name]["status"] == "partial", by_name[name]
    assert _problems(statuses) == []
    graph = by_name["composition_graph"]["message"]
    assert "Stopped at the 2-node graph cap" in graph
    assert "generated and third-party files were left out first" in graph
    assert "--graph-max-nodes" in graph
    assert "Partial clone without local file contents" in by_name["git_history"]["message"]
    assert "repository . partial: Partial clone" in by_name["repository_activity"]["message"]
    assert "SQL dialect has not been selected" in by_name["language.sql"]["message"]
    assert "coverage.xml" in by_name["tests_docs_discovery"]["message"]


def test_collection_root_and_section_scans_give_specific_reasons(partial_clone, tmp_path):
    collection = tmp_path / "collection"
    collection.mkdir()
    subprocess.run(
        ["git", "clone", "-q", str(partial_clone), str(collection / "service")],
        check=True,
        capture_output=True,
    )
    statuses = _scan(
        collection,
        tmp_path / "collection-out",
        "--report-layout",
        "overall",
        "--activity-view",
        "aggregate",
    )
    git_history = next(status for status in statuses if status["name"] == "git_history")
    assert git_history["status"] == "skipped"
    assert "not a Git repository" in git_history["message"]
    assert _problems(statuses) == []
    sections = _scan(partial_clone, tmp_path / "section-out", "--section", "documentation")
    assert any(status["status"] == "skipped" for status in sections)
    assert _problems(sections) == []


def test_reason_checker_rejects_empty_generic_and_count_only_reasons():
    assert reason_problem({"status": "partial", "message": None}) == "empty reason"
    assert reason_problem({"status": "skipped", "message": "Skipped."}) == "generic reason"
    assert (
        reason_problem(
            {"status": "partial", "message": "1 repository record(s); presentation=aggregate."}
        )
        == "counts without the cause"
    )
    assert (
        reason_problem(
            {
                "status": "partial",
                "message": "10000 source-file nodes; 3560 directed static call links. "
                "Unresolved calls and coverage limits are reported separately.",
            }
        )
        == "counts without the cause"
    )
    assert reason_problem({"status": "partial", "message": "The clone is shallow here."}) == (
        "partial reason names no count or limit"
    )
    assert reason_problem({"status": "completed", "message": None}) is None


def test_activity_message_names_the_truncated_window():
    record = RepositoryActivity(
        ".",
        "repo",
        "partial",
        commits=2500,
        reason="Only the newest 2,500 commit(s) (2026-09-01 to 2026-12-18) were read; the "
        "requested history (up to 10,000 commits) exceeded the 16 MiB Git output limit.",
    )
    message = activity_status_message(
        RepositoryActivityReport("aggregate", "partial", [record], None)
    )
    assert message.startswith("1 repository record(s); presentation=aggregate.")
    assert "Only the newest 2,500 commit(s)" in message
    assert "16 MiB Git output limit" in message
    empty = activity_status_message(RepositoryActivityReport("separate", "skipped", [], None))
    assert "No Git repository was found" in empty


def _inventory(root: Path, files: dict[str, str]) -> list[FileInventory]:
    items = []
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        items.append(FileInventory(relative, "Python", 2, 0, 2, len(text)))
    return items


def test_graph_cap_drops_generated_files_before_first_party(tmp_path):
    items = _inventory(
        tmp_path,
        {
            "a_first.py": "def a():\n    return 1\n",
            "b_first.py": "def b():\n    return 2\n",
            # Sorted first by path, but classified as generated, so left out first.
            "a_client.generated.py": "def c():\n    return 3\n",
            "coverage/a_report.py": "def d():\n    return 4\n",
        },
    )
    analysis = analyze_languages(tmp_path, items)
    graph = build_composition_graph(tmp_path, items, analysis, {}, max_nodes=2)
    assert sorted(node["path"] for node in graph["nodes"]) == ["a_first.py", "b_first.py"]
    coverage = graph["coverage"]
    assert coverage["node_cap"] == 2
    assert coverage["omitted_files"] == 2
    assert coverage["omitted_first_party_files"] == 0
    assert coverage["omitted_generated_or_third_party_files"] == 2
    assert graph["status"] == "partial"
    message = composition_status_message(graph)
    assert "Stopped at the 2-node graph cap: 2 of 4 eligible source files not graphed" in message
    assert "(0 first-party, 2 generated or third-party;" in message
    assert "then tests" in message
    uncapped = build_composition_graph(tmp_path, items, analysis, {})
    assert uncapped["coverage"]["omitted_files"] == 0
    assert "graph cap" not in composition_status_message(uncapped)


@pytest.mark.parametrize("value", [0, -1, 200_001, True, 1.5])
def test_graph_node_cap_is_validated(value):
    with pytest.raises(ValueError, match="graph node cap"):
        validate_graph_max_nodes(value)


@pytest.mark.parametrize("value", ["0", "abc", "200001"])
def test_graph_max_nodes_cli_option_rejects_invalid_values(tmp_path, capsys, value):
    arguments = ["scan", str(tmp_path), "--output", str(tmp_path / "o")]
    assert main([*arguments, "--graph-max-nodes", value]) == 2
    assert "--graph-max-nodes" in capsys.readouterr().err


def test_graph_cap_keeps_production_then_tests_then_generated(tmp_path):
    items = _inventory(
        tmp_path,
        {
            "a_client.generated.py": "def c():\n    return 3\n",
            "tests/test_app.py": "def t():\n    return 2\n",
            "z_app.py": "def a():\n    return 1\n",
        },
    )
    analysis = analyze_languages(tmp_path, items)
    kept = [
        sorted(
            node["path"]
            for node in build_composition_graph(tmp_path, items, analysis, {}, max_nodes=cap)[
                "nodes"
            ]
        )
        for cap in (1, 2)
    ]
    assert kept == [["z_app.py"], ["tests/test_app.py", "z_app.py"]]


def _three_files(tmp_path):
    items = _inventory(
        tmp_path,
        {
            "a.py": "def a():\n    return b()\n",
            "b.py": "def b():\n    return c()\n",
            "c.py": "def c():\n    return a()\n",
        },
    )
    return items, analyze_languages(tmp_path, items)


def test_byte_cap_reports_unread_files_not_unparsed(tmp_path):
    items, analysis = _three_files(tmp_path)
    graph = build_composition_graph(tmp_path, items, analysis, {}, max_total_bytes=items[0].bytes)
    coverage = graph["coverage"]
    assert coverage["parsed_files"] == 1
    assert coverage["byte_cap"] == items[0].bytes
    assert coverage["byte_cap_reached"] is True
    assert coverage["unread_files"] == coverage["unread_byte_cap_files"] == 2
    assert coverage["unparsed_files"] == 0
    message = composition_status_message(graph)
    assert "2 graphed file(s) were never read: 2 because the" in message
    assert "total source byte cap was reached (raise --graph-max-bytes)" in message
    assert "could not be parsed" not in message
    assert reason_problem({"status": "partial", "message": message}) is None


def test_call_site_cap_reports_unread_files(tmp_path):
    items, analysis = _three_files(tmp_path)
    graph = build_composition_graph(tmp_path, items, analysis, {}, max_call_sites=1)
    coverage = graph["coverage"]
    assert coverage["call_site_cap"] == 1
    assert coverage["call_site_cap_reached"] is True
    assert coverage["unread_call_site_cap_files"] == 2
    assert coverage["unparsed_files"] == 0
    message = composition_status_message(graph)
    assert "the 1 retained call-site cap was reached (raise --graph-max-call-sites)" in message


def test_per_file_size_cap_reports_unread_file(tmp_path):
    items, analysis = _three_files(tmp_path)
    oversized = dataclasses.replace(items[1], bytes=composition_graph.MAX_SOURCE_BYTES + 1)
    graph = build_composition_graph(tmp_path, [items[0], oversized, items[2]], analysis, {})
    coverage = graph["coverage"]
    assert coverage["unread_file_size_files"] == 1
    assert coverage["unread_files"] == 1
    assert coverage["parsed_files"] == 2
    assert "exceeds the 2 MiB per-file size cap" in composition_status_message(graph)


def test_read_but_unparsable_file_is_counted_apart_from_unread(tmp_path):
    items = _inventory(tmp_path, {"good.py": "def a():\n    return 1\n", "bad.py": "def (:\n"})
    analysis = analyze_languages(tmp_path, items)
    graph = build_composition_graph(tmp_path, items, analysis, {})
    coverage = graph["coverage"]
    assert coverage["unparsed_files"] == 1
    assert coverage["unread_files"] == 0
    message = composition_status_message(graph)
    assert "1 graphed file(s) were read but could not be parsed for calls" in message
    assert "never read" not in message


def test_tolerant_parser_is_used_when_available(tmp_path, monkeypatch):
    from codespyglass.languages import treesitter

    path = tmp_path / "main.js"
    path.write_text("function a() { return b(); }\nfunction b( {\n", encoding="utf-8")
    items = [FileInventory("main.js", "JavaScript", 2, 0, 2, path.stat().st_size)]
    analysis = analyze_languages(tmp_path, items)
    strict = build_composition_graph(tmp_path, items, analysis, {})
    assert strict["coverage"]["parsed_files"] == 0
    assert strict["coverage"]["unparsed_files"] == 1
    calls = []

    def tolerant(language, source, suffix=""):
        calls.append(language)
        from tree_sitter import Parser

        return Parser(treesitter._language(language)).parse(source).root_node, None

    monkeypatch.setattr(treesitter, "parse_source_tolerant", tolerant, raising=False)
    recovered = build_composition_graph(tmp_path, items, analysis, {})
    assert calls == ["javascript"]
    assert recovered["coverage"]["parsed_files"] == 1
    assert recovered["coverage"]["unparsed_files"] == 0


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1048576", 1 << 20), ("512M", 512 << 20), ("512MiB", 512 << 20), ("2g", 2 << 30)],
)
def test_parse_byte_size(text, expected):
    assert parse_byte_size(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "1.5G", "-1", "12T"])
def test_parse_byte_size_rejects_invalid_text(text):
    with pytest.raises(ValueError):
        parse_byte_size(text)


@pytest.mark.parametrize(
    ("validator", "value"),
    [
        (validate_graph_max_bytes, 0),
        (validate_graph_max_bytes, 17 << 30),
        (validate_graph_max_call_sites, 0),
        (validate_graph_max_call_sites, True),
        (validate_graph_max_call_sites, 50_000_001),
    ],
)
def test_graph_byte_and_call_site_caps_are_validated(validator, value):
    with pytest.raises(ValueError, match="graph (source byte|call-site) cap"):
        validator(value)


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("--graph-max-bytes", "0"),
        ("--graph-max-bytes", "lots"),
        ("--graph-max-bytes", "17G"),
        ("--graph-max-call-sites", "0"),
        ("--graph-max-call-sites", "x"),
    ],
)
def test_graph_cap_cli_options_reject_invalid_values(tmp_path, capsys, option, value):
    arguments = ["scan", str(tmp_path), "--output", str(tmp_path / "o")]
    assert main([*arguments, option, value]) == 2
    assert option in capsys.readouterr().err
