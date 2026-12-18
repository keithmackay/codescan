"""Contributor-visible gates reject contract drift and unsafe fixture metadata."""

from __future__ import annotations

import copy
import json
import shutil
from dataclasses import replace

import pytest

from codespyglass.languages import validation
from codespyglass.languages.base import FunctionMetric


@pytest.fixture
def fixture_root(tmp_path):
    root = tmp_path / "fixtures"
    shutil.copytree(validation.DEFAULT_FIXTURES_ROOT / "java", root / "java")
    return root


def _cases(root):
    return json.loads((root / "java" / "conformance.json").read_text(encoding="utf-8"))


def _write_cases(root, cases):
    (root / "java" / "conformance.json").write_text(json.dumps(cases), encoding="utf-8")


def _tamper_manifest(monkeypatch, change):
    original = validation.manifest

    def manifests(language_id):
        config = copy.deepcopy(original(language_id))
        if language_id == "java":
            change(config)
        return config

    monkeypatch.setattr(validation, "manifest", manifests)


def _assert_failed(result, message):
    assert result["passed"] is False
    pack = result["packs"][0]
    assert pack["passed"] is False
    assert any(message in error for error in pack["errors"]), pack["errors"]


def test_valid_packs_match_golden_values_offline_and_deterministically():
    first = validation.validate_packs(["java", "csharp"])
    assert first == validation.validate_packs(["java", "csharp"])
    assert first["passed"] is True
    assert [pack["cases_checked"] for pack in first["packs"]] == [5, 5]


def test_corpus_root_can_be_supplied_for_an_installed_cli(fixture_root):
    assert validation.validate_packs(["java"], fixture_root)["passed"] is True


def test_modified_golden_value_fails(fixture_root):
    data = _cases(fixture_root)
    data["cases"][1]["functions"][0]["cyclomatic"] = 2
    _write_cases(fixture_root, data)
    _assert_failed(validation.validate_packs(["java"], fixture_root), "golden values")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda config: config.update(bundle_version="999.0"), "version or language ID"),
        (lambda config: config.update(extensions=[".cs"]), "another language pack"),
        (lambda config: config.update(extensions=[".go"]), "another language pack"),
        (lambda config: config.update(extensions=[".JAVA"]), "lowercase filename suffixes"),
        (lambda config: config["metrics"][0].update(id="invented.metric"), "Metric ID"),
        (
            lambda config: config["metrics"][0].update(implementation="arbitrary.module"),
            "implementation module",
        ),
        (lambda config: config["metrics"][0].update(status="unsupported"), "capability"),
        (lambda config: config["privacy"].update(network=True), "Privacy flags"),
        (lambda config: config["privacy"].update(emits_source=0), "Privacy flags"),
        (
            lambda config: config["resource_limits"].update(max_file_bytes=10_000_000),
            "Resource limits",
        ),
        (lambda config: config["parser"].update(version="0.0.0"), "manifest pin"),
        (
            lambda config: config.update(fixtures="../outside/conformance.json"),
            "Fixture declaration",
        ),
        (lambda config: config.update(unexpected="field"), "Manifest fields"),
    ],
)
def test_invalid_manifest_contracts_fail_without_executing_fixtures(
    monkeypatch, fixture_root, change, message
):
    _tamper_manifest(monkeypatch, change)
    result = validation.validate_packs(["java"], fixture_root)
    _assert_failed(result, message)
    assert result["packs"][0]["cases_checked"] == 0


def test_required_case_family_cannot_be_removed(fixture_root):
    data = _cases(fixture_root)
    data["cases"] = [case for case in data["cases"] if case["kind"] != "ambiguity"]
    _write_cases(fixture_root, data)
    _assert_failed(validation.validate_packs(["java"], fixture_root), "requires positive")


@pytest.mark.parametrize(
    "bad_path", ["../outside.java", "/etc/passwd", "C:\\outside.java", "x/../../outside.java"]
)
def test_fixture_paths_cannot_escape_the_corpus(fixture_root, bad_path):
    data = _cases(fixture_root)
    data["cases"][0]["path"] = bad_path
    _write_cases(fixture_root, data)
    result = validation.validate_packs(["java"], fixture_root)
    _assert_failed(result, "source path")
    assert bad_path not in json.dumps(result)


def test_symlink_fixture_and_ancestor_are_rejected(fixture_root, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "copied.java").write_bytes((fixture_root / "java" / "Portable.java").read_bytes())
    link = fixture_root / "java" / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation is unavailable")
    data = _cases(fixture_root)
    data["cases"][0]["path"] = "linked/copied.java"
    _write_cases(fixture_root, data)
    _assert_failed(validation.validate_packs(["java"], fixture_root), "source path")
    (fixture_root / "java" / "Portable.java").unlink()
    (fixture_root / "java" / "Portable.java").symlink_to(outside / "copied.java")
    data["cases"][0]["path"] = "Portable.java"
    _write_cases(fixture_root, data)
    _assert_failed(validation.validate_packs(["java"], fixture_root), "source path")


def test_invalid_utf8_is_unavailable_and_cannot_be_a_completed_measurement(fixture_root):
    (fixture_root / "java" / "Portable.java").write_bytes(b"\xff\n" * 12)
    _assert_failed(validation.validate_packs(["java"], fixture_root), "status does not match")
    data = _cases(fixture_root)
    malformed = next(case for case in data["cases"] if case["kind"] == "malformed")
    (fixture_root / "java" / malformed["path"]).write_bytes(b"\xff")
    shutil.copyfile(
        validation.DEFAULT_FIXTURES_ROOT / "java" / "Portable.java",
        fixture_root / "java" / "Portable.java",
    )
    assert validation.validate_packs(["java"], fixture_root)["passed"] is True


def test_malformed_inputs_cannot_expect_fabricated_values(fixture_root):
    data = _cases(fixture_root)
    case = next(case for case in data["cases"] if case["kind"] == "malformed")
    case["status"] = "completed"
    _write_cases(fixture_root, data)
    _assert_failed(validation.validate_packs(["java"], fixture_root), "must expect partial")


def test_out_of_range_evidence_lines_and_unknown_rule_ids_fail(fixture_root):
    data = _cases(fixture_root)
    case = next(case for case in data["cases"] if case["kind"] == "positive")
    case["security"][0]["line"] = 99999
    case["security"][1]["rule_id"] = "SEC-UNKNOWN-001"
    _write_cases(fixture_root, data)
    _assert_failed(validation.validate_packs(["java"], fixture_root), "evidence locations")


def test_rule_requires_positive_fixture_coverage(fixture_root, monkeypatch):
    original = validation.rules

    def with_extra_rule(language_id):
        current = original(language_id)
        return (
            (*current, replace(current[0], id="SEC-JAVA-NEW-001"))
            if language_id == "java"
            else current
        )

    monkeypatch.setattr(validation, "rules", with_extra_rule)
    _assert_failed(
        validation.validate_packs(["java"], fixture_root), "Every declared security rule"
    )


def test_nondeterministic_outputs_fail(fixture_root, monkeypatch):
    original = validation.analyze_source
    calls = 0

    def alternating(*args, **kwargs):
        nonlocal calls
        calls += 1
        result = original(*args, **kwargs)
        if calls % 2 == 0 and result.functions:
            return replace(result, functions=[FunctionMetric(1, 1, 1, 0)])
        return result

    monkeypatch.setattr(validation, "analyze_source", alternating)
    _assert_failed(validation.validate_packs(["java"], fixture_root), "nondeterministic")


def test_contributor_exceptions_do_not_leak_source_or_messages(fixture_root, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("SYNTHETIC_LITERAL_MUST_STAY_PRIVATE")

    monkeypatch.setattr(validation, "analyze_source", broken)
    result = validation.validate_packs(["java"], fixture_root)
    _assert_failed(result, "raised an exception")
    assert "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE" not in json.dumps(result)


def test_oversized_source_and_metadata_are_bounded(fixture_root):
    (fixture_root / "java" / "Portable.java").write_bytes(b" " * (validation.MAX_SOURCE_BYTES + 1))
    _assert_failed(
        validation.validate_packs(["java"], fixture_root), "source path, suffix, or size"
    )
    metadata_path = fixture_root / "java" / "conformance.json"
    metadata_path.write_bytes(b" " * (validation.MAX_CONFORMANCE_BYTES + 1))
    _assert_failed(validation.validate_packs(["java"], fixture_root), "metadata is missing")


def test_binary_source_is_unavailable_instead_of_a_completed_measurement(fixture_root):
    data = _cases(fixture_root)
    malformed = next(case for case in data["cases"] if case["kind"] == "malformed")
    (fixture_root / "java" / malformed["path"]).write_bytes(b"\x00")
    assert validation.validate_packs(["java"], fixture_root)["passed"] is True


@pytest.mark.parametrize("bad_status", [[], {}, 0, None])
def test_malformed_case_metadata_never_crashes(fixture_root, bad_status):
    data = _cases(fixture_root)
    data["cases"][0]["status"] = bad_status
    _write_cases(fixture_root, data)
    _assert_failed(validation.validate_packs(["java"], fixture_root), "metadata fields")


@pytest.mark.parametrize("ids", [[], ["unknown"], ["java", "unknown"]])
def test_unknown_pack_selection_is_an_input_error(ids):
    with pytest.raises(ValueError, match="known language packs"):
        validation.validate_packs(ids)
