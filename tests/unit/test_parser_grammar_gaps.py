"""Valid source the pinned grammars cannot fully parse is measured, not called malformed."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from codespyglass.analyzers.inventory import FileInventory
from codespyglass.file_classification import is_dockerfile_name
from codespyglass.languages import treesitter
from codespyglass.languages.infrastructure.detection import detect_pack
from codespyglass.languages.infrastructure.parser import parse_document
from codespyglass.languages.runner import (
    analyze_languages,
    analyze_source,
    analyzer_statuses,
    pack_findings,
    summaries,
)

FIXTURES = Path(__file__).parents[1] / "fixtures" / "parser_gaps"


def _analyze(name: str, language: str):
    path = FIXTURES / name
    return analyze_source(language, path.read_bytes(), path.suffix.lower(), name)


def _regions(language: str, source: bytes, suffix: str = "") -> treesitter.ParseRecovery:
    return treesitter.error_recovery(treesitter._parse(language, source, suffix))


@pytest.mark.parametrize(
    ("language", "suffix", "source"),
    [
        # Import type query as the argument of a generic call with typeof.
        ("typescript", ".ts", b"const m = await importOriginal<typeof import('./x')>();\n"),
        # Import type query after a double assertion, with an array suffix.
        ("typescript", ".ts", b"const d = x as unknown as import('./types').Doc[];\n"),
        # Import type query as an explicit generic argument in TSX.
        ("typescript", ".tsx", b"const r = useLiveQuery<import('./x').Run[]>(() => 1);\n"),
        # A bare ampersand in JSX text.
        ("typescript", ".tsx", b"const E = () => <h4>Search & Filters</h4>;\n"),
        ("bash", ".sh", b'echo "${note:+ ($note${tags[*]:+; tags: $*})}"\n'),
        ("bash", ".sh", b'x="${3:-length(@)}"\n'),
        ("bash", ".sh", b'{ read -r A; read -r B; } <<<"$states"\n'),
    ],
)
def test_pinned_grammars_still_leave_a_small_bounded_gap(language, suffix, source):
    """Documents the upstream gap tolerance exists for; a grammar fix flips this test."""
    grammar = "tsx" if suffix == ".tsx" else language
    recovery = _regions(grammar, source)
    assert len(recovery.regions) == 1
    assert recovery.first_line == 1


@pytest.mark.parametrize(
    "source",
    [
        b"type T = import('./x').Foo;\n",
        b"let a: import('./x').Foo = b;\n",
    ],
)
def test_import_types_in_type_annotations_parse_cleanly(source):
    assert not _regions("typescript", source).recovered


@pytest.mark.parametrize(
    ("name", "first_line", "regions", "excluded_function_line"),
    [
        ("import_types.ts", 47, 2, 46),
        ("live_query.tsx", 63, 2, 62),
    ],
)
def test_typescript_files_with_grammar_gaps_are_recovered_and_measured(
    name, first_line, regions, excluded_function_line
):
    result = _analyze(name, "typescript")

    assert result.status == "completed"
    assert result.parsed is True
    assert result.parse_status == "recovered"
    assert result.unparsed_regions == regions
    assert result.first_unparsed_line == first_line
    assert result.reason is not None and f"line {first_line}" in result.reason
    assert "malformed" not in result.reason
    assert result.functions
    # Only callables with no unparsed region are measured.
    assert excluded_function_line not in {item.line for item in result.functions}
    assert all(not (item.line <= first_line <= item.end_line) for item in result.functions or [])


@pytest.mark.parametrize(("name", "line"), [("default_parens.sh", 27), ("brace_herestring.sh", 33)])
def test_bash_expansions_the_grammar_rejects_are_recovered(name, line):
    result = _analyze(name, "bash")

    assert result.status == "completed"
    assert result.parse_status == "recovered"
    assert result.first_unparsed_line == line
    assert result.functions


def test_bash_gap_that_derails_the_rest_of_the_file_is_localised_to_its_function():
    # tree-sitter-bash 0.25.1 loses every following line after this nested
    # expansion inside a function. Since #27 the failure is localised to the
    # top-level chunk holding it (the function on lines 21-25), and the rest of
    # the file is measured.
    assert not treesitter.tolerable(
        _regions("bash", (FIXTURES / "nested_alternate.sh").read_bytes()),
        len((FIXTURES / "nested_alternate.sh").read_bytes()),
    )
    result = _analyze("nested_alternate.sh", "bash")

    assert result.status == "completed"
    assert result.parse_status == "recovered"
    assert result.unparsed_regions == 1
    assert result.first_unparsed_line == 21
    assert result.reason is not None and "line 21" in result.reason
    assert result.functions is not None
    assert 21 not in {item.line for item in result.functions}
    assert len(result.functions) == 16


def test_mostly_garbage_source_is_still_rejected():
    result = _analyze("garbage.ts", "typescript")

    assert result.status == "partial"
    assert result.parse_status == "unparsed"
    assert result.functions is None and result.security is None
    with pytest.raises(ValueError):
        treesitter.parse_source_tolerant("typescript", (FIXTURES / "garbage.ts").read_bytes())


def test_tolerance_bounds_are_regions_and_weighted_fraction():
    recovery = treesitter.ParseRecovery(((1, 1),), treesitter.TOLERATED_REGION_MIN_BYTES)
    size = int(treesitter.TOLERATED_REGION_MIN_BYTES / treesitter.TOLERATED_UNPARSED_FRACTION)
    assert not treesitter.tolerable(recovery, size)
    assert treesitter.tolerable(recovery, size + 1)
    many = treesitter.ParseRecovery(
        tuple((line, line) for line in range(1, treesitter.TOLERATED_UNPARSED_REGIONS + 2)), 1
    )
    assert not treesitter.tolerable(many, 10**9)


def test_zero_width_missing_node_still_counts_against_a_short_file():
    source = b"const d = x as unknown as import('./types').Doc[];\n"
    recovery = _regions("typescript", source)
    assert recovery.unparsed_bytes == treesitter.TOLERATED_REGION_MIN_BYTES
    with pytest.raises(treesitter.SourceSyntaxUnavailable):
        treesitter.parse_source_tolerant("typescript", source)


def test_strict_parse_still_rejects_recovered_trees():
    with pytest.raises(ValueError, match="source syntax unavailable"):
        treesitter.parse_source("typescript", (FIXTURES / "import_types.ts").read_bytes())


def test_deadline_expiry_is_reported_as_a_deadline_not_malformed(monkeypatch):
    def expire(*_args, **_kwargs):
        raise treesitter.ParseDeadlineExceeded(7)

    monkeypatch.setattr("codespyglass.languages.runner.parse_source_tolerant", expire)
    result = analyze_source("typescript", b"const a = 1;\n", ".ts", "slow.ts")

    assert result.status == "partial"
    assert result.parse_status == "deadline"
    assert result.reason is not None
    assert "deadline of 7 s" in result.reason
    assert "not judged malformed" in result.reason


def test_dockerfile_arg_with_empty_default_parses_cleanly():
    result = _analyze("empty_arg.Dockerfile", "dockerfile")

    assert result.status == "completed"
    assert result.parse_status == "clean"
    for variant in (b"ARG IMAGE_MIRROR=\n", b"arg NAME=  \nFROM x\n", b"ARG NAME=\r\nFROM x\r\n"):
        document = parse_document("dockerfile", variant, "", "Dockerfile")
        assert document.tree is not None and not document.tree.has_error


def test_dockerfile_empty_arg_rewrite_keeps_byte_offsets_and_values():
    source = (FIXTURES / "empty_arg.Dockerfile").read_bytes()
    document = parse_document("dockerfile", source, "", "Dockerfile")
    assert document.tree is not None
    assert document.tree.end_byte == len(source)
    # A non-empty default is untouched.
    assert b"ARG BASE_TAG=3.20" in source[document.tree.start_byte : document.tree.end_byte]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Dockerfile", True),
        ("dockerfile", True),
        ("Dockerfile.dev", True),
        ("Dockerfile.prod", True),
        ("api.Dockerfile", True),
        ("api.dockerfile", True),
        ("Containerfile", True),
        ("Containerfile.ci", True),
        ("worker.Containerfile", True),
        ("Dockerfile.dockerignore", False),
        ("dockerfile.dockerignore", False),
        (".dockerignore", False),
        ("Containerfile.containerignore", False),
        ("dockerfile-inputs.mjs", False),
        ("dockerfile-inputs.d.mts", False),
        ("dockerfile-shipped-manifests.mjs", False),
        ("dockerfile-upgrade-contract-selected.test.ts", False),
        ("dockerfile_helpers.py", False),
        ("Dockerfile-dev", False),
        ("Dockerfile.mjs", False),
        ("Dockerfile.js", False),
        ("Dockerfile.ts", False),
        ("Dockerfile.d.mts", False),
        ("Dockerfile.json", False),
        ("Dockerfile.md", False),
        ("Containerfile.yaml", False),
        (".Dockerfile", False),
    ],
)
def test_only_container_build_file_names_are_dockerfiles(name, expected):
    assert is_dockerfile_name(name) is expected
    assert (detect_pack(f"scripts/lib/{name}", b"node_modules\n") == "dockerfile") is expected


@pytest.mark.parametrize(
    ("name", "language"),
    [
        ("dockerfile-inputs.mjs", "javascript"),
        ("dockerfile-upgrade-contract-selected.test.ts", "typescript"),
        ("Dockerfile.ts", "typescript"),
    ],
)
def test_source_files_named_after_dockerfiles_go_to_their_language(tmp_path, name, language):
    (tmp_path / name).write_bytes(b"export const value = 1;\n")
    results = analyze_languages(tmp_path, [FileInventory(name, "Other", 1, 0, 1, 24, False)])
    assert [(item.language, item.status) for item in results] == [(language, "completed")]


def test_dockerignore_named_after_a_dockerfile_is_not_analyzed(tmp_path):
    shutil.copy(FIXTURES / "Dockerfile.dockerignore", tmp_path / "Dockerfile.dockerignore")
    shutil.copy(FIXTURES / "empty_arg.Dockerfile", tmp_path / "Dockerfile")
    items = [
        FileInventory("Dockerfile.dockerignore", "Other", 4, 0, 4, 60, False),
        FileInventory("Dockerfile", "Other", 5, 0, 6, 200, False),
    ]
    results = analyze_languages(tmp_path, items)
    assert [(item.path, item.language, item.status) for item in results] == [
        ("Dockerfile", "dockerfile", "completed")
    ]


def test_helm_helper_template_is_not_measured_and_not_called_malformed():
    result = _analyze("chart/templates/_helpers.tpl", "helm")

    assert result.status == "partial"
    assert result.parse_status == "not_measured"
    assert result.reason is not None
    assert "not measured" in result.reason and "malformed" not in result.reason.replace(
        "not malformed", ""
    )


def test_status_summary_and_finding_separate_recovered_from_real_failures():
    results = [
        _analyze("import_types.ts", "typescript"),
        _analyze("live_query.tsx", "typescript"),
        _analyze("garbage.ts", "typescript"),
        analyze_source("typescript", b"export const ok = 1;\n", ".ts", "clean.ts"),
    ]
    summary = next(row for row in summaries(results) if row["language"] == "typescript")
    assert summary["files_total"] == 4
    assert summary["files_analyzed"] == 3
    assert summary["files_recovered"] == 2
    status = next(item for item in analyzer_statuses(results) if item.name == "language.typescript")
    assert status.message is not None and status.message.startswith(
        "Parsed 3/4 file(s); 2 recovered"
    )
    finding = next(
        item for item in pack_findings(results) if item.id == "LANG-TYPESCRIPT-INCOMPLETE-001"
    )
    failures = [item for item in finding.evidence if item.kind == "unparsed_source_file"]
    recovered = [item for item in finding.evidence if item.kind == "recovered_source_file"]
    assert [item.path for item in failures] == ["garbage.ts"]
    assert [(item.path, item.detail) for item in recovered] == [
        (
            "import_types.ts",
            "Grammar could not parse line 47 (2 region(s)); measured without them.",
        ),
        (
            "live_query.tsx",
            "Grammar could not parse line 63 (2 region(s)); measured without them.",
        ),
    ]
    assert finding.summary.startswith("Some source metrics were unavailable for 1/4 file(s).")
    assert "parser limit, not a broken file" in finding.summary


def test_helm_templates_are_listed_apart_from_failures():
    results = [_analyze("chart/templates/_helpers.tpl", "helm")]
    status = next(item for item in analyzer_statuses(results) if item.name == "language.helm")
    assert status.message is not None and "1 not measured" in status.message
    finding = next(item for item in pack_findings(results) if item.id == "LANG-HELM-INCOMPLETE-001")
    assert [item.kind for item in finding.evidence] == ["not_measured_source_file"]
    assert not finding.summary.startswith("Some source metrics were unavailable")


def test_clean_files_raise_no_incomplete_finding():
    results = [analyze_source("typescript", b"export const ok = 1;\n", ".ts", "clean.ts")]
    assert results[0].parse_status == "clean"
    assert not [item for item in pack_findings(results) if "INCOMPLETE" in item.id]
