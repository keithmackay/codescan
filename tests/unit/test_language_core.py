"""Independent checks of language-pack scope, unknowns, failures, and privacy."""

import json
from dataclasses import asdict
from importlib import metadata
from types import SimpleNamespace

import pytest

from codespyglass.analyzers.inventory import FileInventory
from codespyglass.languages.registry import PACK_IDS, language_for_suffix
from codespyglass.languages.runner import (
    MAX_SOURCE_BYTES,
    analyze_languages,
    analyze_source,
    pack_findings,
    summaries,
)


@pytest.mark.parametrize("language", PACK_IDS)
@pytest.mark.parametrize("source", [b"\xffPRIVATE_SAMPLE", b"\x00PRIVATE_SAMPLE"])
def test_invalid_encoding_and_binary_are_unknown_not_zero(language, source):
    result = analyze_source(language, source, path="sample.src")

    assert result.status == "partial"
    assert result.functions is None
    assert result.security is None
    assert result.reason
    assert "PRIVATE_SAMPLE" not in repr(result)
    summary = next(item for item in summaries([result]) if item["language"] == language)
    assert summary["status"] == "partial"
    assert summary["files_total"] == 1
    assert summary["files_analyzed"] == 0
    assert summary["functions"] is None
    assert summary["hotspots"] is None
    assert summary["security_candidates"] is None


def test_oversized_source_is_unknown_and_never_calls_parser(monkeypatch):
    def unexpected_parse(*_args, **_kwargs):
        raise AssertionError("oversized source must not reach the parser")

    monkeypatch.setattr("codespyglass.languages.runner.parse_source_tolerant", unexpected_parse)
    result = analyze_source("javascript", b" " * (MAX_SOURCE_BYTES + 1))

    assert result.status == "partial"
    assert result.functions is None
    assert result.security is None


def test_completed_zero_and_unavailable_metrics_stay_distinct():
    complete = analyze_source("python", b"value = 1\n", path="complete.py")
    partial = analyze_source("python", b"def broken(:\n", path="broken.py")

    assert complete.status == "completed"
    assert complete.functions == []
    assert complete.security == []
    mixed = next(item for item in summaries([complete, partial]) if item["language"] == "python")
    assert mixed["status"] == "partial"
    assert mixed["files_analyzed"] == 1
    assert mixed["files_total"] == 2
    assert mixed["functions"] == 0
    absent = next(item for item in summaries([complete]) if item["language"] == "php")
    assert absent["status"] == "skipped"
    assert absent["functions"] is None
    assert absent["security_candidates"] is None


@pytest.mark.parametrize("failure_type", [RuntimeError, ValueError, RecursionError])
def test_pack_implementation_failure_is_isolated_and_sanitized(monkeypatch, failure_type):
    from codespyglass.languages import runner

    real_import = runner.import_module

    def fail_measurement(*_args, **_kwargs):
        raise failure_type("PRIVATE_SOURCE_MARKER must never enter reports")

    def import_with_broken_pack(name):
        if name == "codespyglass.languages.javascript.complexity":
            return SimpleNamespace(measure_functions=fail_measurement)
        return real_import(name)

    monkeypatch.setattr(runner, "import_module", import_with_broken_pack)
    failed = analyze_source("javascript", b"const value = 1;", path="failure.js")
    complete = analyze_source("python", b"value = 1\n", path="complete.py")

    assert failed.status == "failed"
    assert failed.functions is None
    assert failed.security is None
    assert failed.reason == f"Language pack failed ({failure_type.__name__})."
    assert complete.status == "completed"
    serialized = json.dumps([asdict(failed), asdict(complete)]) + repr(pack_findings([failed]))
    assert "PRIVATE_SOURCE_MARKER" not in serialized
    assert "const value" not in serialized


def test_missing_parser_distribution_does_not_abort_other_languages(monkeypatch):
    from codespyglass.languages import runner

    real_version = runner.metadata.version

    def missing_javascript(distribution):
        if distribution == "tree-sitter-javascript":
            raise metadata.PackageNotFoundError("PRIVATE_PACKAGE_MARKER")
        return real_version(distribution)

    monkeypatch.setattr(runner.metadata, "version", missing_javascript)
    failed = analyze_source("javascript", b"const value = 1;", path="missing.js")
    complete = analyze_source("python", b"value = 1\n", path="complete.py")

    assert failed.status == "failed"
    assert failed.functions is None
    assert failed.security is None
    assert "PRIVATE_PACKAGE_MARKER" not in repr(failed)
    assert complete.status == "completed"


def test_reopened_inventory_file_cannot_follow_outside_symlink(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("eval('PRIVATE_OUTSIDE_MARKER')\n", encoding="utf-8")
    entry = FileInventory("source.py", "Python", 1, 0, 1, 20)
    source = root / entry.path
    source.write_text("pass\n", encoding="utf-8")
    source.unlink()
    try:
        source.symlink_to(outside)
    except OSError:
        pytest.skip("file symlinks are unavailable on this platform")

    results = analyze_languages(root, [entry])

    assert len(results) == 1
    assert results[0].status == "partial"
    assert results[0].functions is None
    assert results[0].security is None


@pytest.mark.parametrize("absolute", [False, True])
def test_inventory_paths_outside_scope_are_never_parsed(tmp_path, absolute):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("eval('PRIVATE_OUTSIDE_MARKER')\n", encoding="utf-8")
    path = str(outside) if absolute else "../outside.py"

    results = analyze_languages(root, [FileInventory(path, "Python", 1, 0, 1, 20)])

    assert results[0].status == "partial"
    assert results[0].functions is None
    assert results[0].security is None


def test_python_match_guard_and_comprehension_are_excluded_by_profile():
    source = b"""def decide(value, a, b, items):
    match value:
        case _ if a and b:
            return [item for item in items if a and b]
        case _:
            return []
"""
    result = analyze_source("python", source)

    assert result.status == "completed"
    assert result.functions is not None
    # The guarded case is a nondefault case; neither guard/comprehension
    # implementation contributes boolean decisions in syntax-decisions-v1.
    assert [asdict(item) for item in result.functions] == [
        {"line": 1, "end_line": 6, "cyclomatic": 2, "nesting": 1}
    ]


def test_python_nested_callables_and_classes_have_independent_scopes():
    source = b"""def outer(a):
    callback = lambda b: 1 if b else 0
    class Inner:
        field = 1 if a else 0
        def method(self, b):
            if b:
                return 1
    return callback(a)
"""
    result = analyze_source("python", source)

    assert result.functions is not None
    assert [(item.line, item.cyclomatic, item.nesting) for item in result.functions] == [
        (1, 1, 0),
        (2, 2, 1),
        (5, 2, 1),
    ]


@pytest.mark.parametrize(
    "suffix,language",
    [
        (".PYI", "python"),
        (".MJS", "javascript"),
        (".CJS", "javascript"),
        (".JSX", "javascript"),
        (".MTS", "typescript"),
        (".CTS", "typescript"),
        (".TSX", "typescript"),
        (".JAVA", "java"),
        (".CS", "csharp"),
        (".PHP", "php"),
        (".vue", None),
        (".swift", None),
    ],
)
def test_extensions_are_case_insensitive_and_unsupported_is_explicit(suffix, language):
    assert language_for_suffix(suffix) == language


def test_tsx_uses_the_grammar_selected_by_inventory_extension(tmp_path):
    source = "export const View = (shown: boolean) => <p>{shown ? 'yes' : 'no'}</p>;\n"
    (tmp_path / "component.TSX").write_text(source, encoding="utf-8")
    results = analyze_languages(
        tmp_path, [FileInventory("component.TSX", "TypeScript", 1, 0, 1, len(source))]
    )

    assert len(results) == 1
    assert results[0].status == "completed"
    assert results[0].functions is not None
    assert results[0].functions[0].cyclomatic == 2


def test_unreadable_source_is_partial_without_source_or_error_payload(tmp_path, monkeypatch):
    def read_without_private_error(*_args, **_kwargs):
        raise PermissionError("PRIVATE_PATH_MARKER")

    monkeypatch.setattr("codespyglass.languages.runner._read_source", read_without_private_error)
    results = analyze_languages(tmp_path, [FileInventory("unreadable.py", "Python", 1, 0, 1, 1)])

    assert results[0].status == "partial"
    assert results[0].functions is None
    assert results[0].security is None
    assert "PRIVATE_PATH_MARKER" not in repr(results)


@pytest.mark.parametrize("python_candidate", [False, True])
def test_python_assessment_excludes_other_language_security_findings(python_candidate):
    from codespyglass.assessments import build_metric_assessments
    from codespyglass.models import AnalyzerStatus, Finding

    findings = [Finding("SEC-JS-EVAL-001", "security", "JavaScript candidate", "Syntax only")]
    if python_candidate:
        findings.append(
            Finding("SEC-PY-DYNAMIC-EXEC-001", "security", "Python candidate", "Syntax only")
        )
    result = next(
        item
        for item in build_metric_assessments(
            findings, [AnalyzerStatus("source_security", "completed")], []
        )
        if item.metric_id == "code.security.python"
    )

    assert result.status == ("attention_candidate" if python_candidate else "insufficient_evidence")
    assert "finding:SEC-JS-EVAL-001" not in result.evidence_refs
    assert ("finding:SEC-PY-DYNAMIC-EXEC-001" in result.evidence_refs) is python_candidate


@pytest.mark.parametrize("include_hidden", [False, True])
def test_legacy_python_findings_use_the_same_hidden_source_scope_as_inventory(
    tmp_path, include_hidden
):
    from codespyglass.scan import write_scan

    root = tmp_path / "project"
    root.mkdir()
    (root / "visible.py").write_text("pass\n", encoding="utf-8")
    (root / ".hidden.py").write_text(
        "def long_function():\n" + "    value = 1\n" * 51 + "    eval(value)\n",
        encoding="utf-8",
    )
    output = tmp_path / "out"

    write_scan(
        root,
        output,
        include_hidden=include_hidden,
        vulnerability_mode=None,
        include_package_licenses=False,
    )
    payload = json.loads((output / "results.json").read_text(encoding="utf-8"))
    files = {item["path"] for item in payload["files"]}
    findings = {item["id"] for item in payload["findings"]}

    assert (".hidden.py" in files) is include_hidden
    assert ("COMPLEXITY-HOTSPOT-001" in findings) is include_hidden
    assert ("SEC-PY-DYNAMIC-EXEC-001" in findings) is include_hidden
    analysis = payload["language_analysis"]["files"]
    assert any(item["path"] == ".hidden.py" for item in analysis) is include_hidden
