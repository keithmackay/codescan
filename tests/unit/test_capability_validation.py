"""Contributor gates distinguish unsupported/N/A/unknown from measured zero."""

from __future__ import annotations

import copy
import json
import shutil
from dataclasses import asdict, replace

import pytest

from codespyglass.languages import runner, validation
from codespyglass.languages.base import MetricValue


@pytest.fixture
def ruby_corpus(tmp_path):
    root = tmp_path / "fixtures"
    shutil.copytree(validation.DEFAULT_FIXTURES_ROOT / "ruby", root / "ruby")
    return root


@pytest.fixture
def sql_corpus(tmp_path):
    root = tmp_path / "fixtures"
    shutil.copytree(validation.DEFAULT_FIXTURES_ROOT / "sql", root / "sql")
    return root


def _changed_config(monkeypatch, language, change, *, runtime=False):
    original = validation.manifest

    def manifests(language_id):
        result = copy.deepcopy(original(language_id))
        if language_id == language:
            change(result)
        return result

    monkeypatch.setattr(validation, "manifest", manifests)
    if runtime:
        monkeypatch.setattr(runner, "manifest", manifests)
    return manifests


def _errors(result):
    assert result["passed"] is False
    return "\n".join(result["packs"][0]["errors"])


def _change_metric(config, metric_id, **fields):
    metric = next(value for value in config["metrics"] if value["id"] == metric_id)
    metric.clear()
    metric.update(id=metric_id, **fields)


def test_v1_and_v2_syntax_and_dialect_profiles_validate_together():
    result = validation.validate_packs(
        ["python", "ruby", "kotlin", "scala", "bash", "powershell", "sql"]
    )
    assert result["contract_version"] == "2.0"
    assert result["passed"] is True
    assert all(pack["cases_checked"] >= 5 for pack in result["packs"])


@pytest.mark.parametrize(
    "change, expected",
    [
        (lambda config: config.update(metric_profile="invented-profile"), "profile is unsupported"),
        (lambda config: config.update(metric_profile=[]), "profile is unsupported"),
        (lambda config: config.update(bundle_version=[]), "version or language ID"),
        (
            lambda config: config["metrics"].append(copy.deepcopy(config["metrics"][0])),
            "exactly once",
        ),
        (
            lambda config: _change_metric(
                config, "complexity.nesting.syntax", status="unsupported"
            ),
            "requires a reason",
        ),
        (
            lambda config: _change_metric(
                config, "complexity.nesting.syntax", status="unsupported", reason=""
            ),
            "requires a reason",
        ),
        (
            lambda config: _change_metric(
                config,
                "complexity.nesting.syntax",
                status="unsupported",
                reason="Not implemented",
                implementation="codespyglass.languages.ruby.complexity",
            ),
            "requires a reason",
        ),
        (
            lambda config: _change_metric(
                config,
                "complexity.nesting.syntax",
                status="supported",
                implementation="codespyglass.languages.python.complexity",
            ),
            "implementation module",
        ),
        (lambda config: config.update(extensions=[".h"]), "ambiguous header"),
        (lambda config: config.update(extensions=[]), "lowercase filename suffixes"),
        (
            lambda config: config.update(detection="path_context"),
            "requires filename or path selectors",
        ),
        (
            lambda config: config.update(detection="path_context", path_patterns=["../private/*"]),
            "selectors must be bounded",
        ),
        (
            lambda config: config.update(
                dialects={"generic": {"name": "Generic", "status": "supported"}}
            ),
            "only valid",
        ),
    ],
)
def test_v2_metadata_tampering_fails_before_fixture_execution(
    monkeypatch, ruby_corpus, change, expected
):
    _changed_config(monkeypatch, "ruby", change)
    result = validation.validate_packs(["ruby"], ruby_corpus)
    assert expected in _errors(result)
    assert result["packs"][0]["cases_checked"] == 0


def test_valid_unimplemented_metric_is_explicit_not_zero(monkeypatch, ruby_corpus):
    reason = "This candidate pack does not implement nesting yet."
    _changed_config(
        monkeypatch,
        "ruby",
        lambda config: _change_metric(
            config, "complexity.nesting.syntax", status="unsupported", reason=reason
        ),
        runtime=True,
    )
    location = ruby_corpus / "ruby" / "conformance.json"
    cases = json.loads(location.read_text())
    for case in cases["cases"]:
        functions = case["functions"]
        records = []
        for metric_id, field, unit in (
            ("complexity.functions.count", None, "count"),
            ("complexity.cyclomatic.syntax", "cyclomatic", "decisions"),
            ("complexity.function.physical_lines", "span", "lines"),
            ("complexity.nesting.syntax", "nesting", "levels"),
            ("security.code.candidates", None, "count"),
        ):
            if metric_id == "complexity.nesting.syntax":
                records.append(MetricValue(metric_id, "unsupported", None, reason=reason))
            elif case["status"] == "partial":
                records.append(
                    MetricValue(
                        metric_id,
                        "partial",
                        None,
                        reason="Source syntax or required dialect/context is unavailable.",
                    )
                )
            elif metric_id == "complexity.functions.count":
                records.append(MetricValue(metric_id, "completed", len(functions)))
            elif metric_id == "security.code.candidates":
                records.append(MetricValue(metric_id, "completed", len(case["security"])))
            elif not functions:
                records.append(
                    MetricValue(
                        metric_id,
                        "not_applicable",
                        None,
                        reason="No executable callable body in this file.",
                    )
                )
            else:
                for function in functions:
                    value = (
                        function["end_line"] - function["line"] + 1
                        if field == "span"
                        else function[field]
                    )
                    records.append(
                        MetricValue(metric_id, "completed", value, unit, line=function["line"])
                    )
        case["functions"] = []
        case["metrics"] = [asdict(record) for record in records]
    location.write_text(json.dumps(cases))
    result = validation.validate_packs(["ruby"], ruby_corpus)
    assert result["passed"] is True
    measured = runner.analyze_source("ruby", b"def plain()\n 1\nend\n")
    nesting = next(
        value for value in measured.metrics if value.metric_id == "complexity.nesting.syntax"
    )
    assert nesting.status == "unsupported"
    assert nesting.value is None
    assert nesting.reason == reason


def test_unsupported_security_requires_no_import_or_synthetic_clean_count(monkeypatch, ruby_corpus):
    _changed_config(
        monkeypatch,
        "ruby",
        lambda config: _change_metric(
            config,
            "security.code.candidates",
            status="unsupported",
            reason="No validated rule implementation in this candidate.",
        ),
        runtime=True,
    )
    location = ruby_corpus / "ruby" / "conformance.json"
    cases = json.loads(location.read_text())
    for case in cases["cases"]:
        case["security"] = []
    location.write_text(json.dumps(cases))

    def forbidden_rules(_language):
        raise AssertionError("unsupported security must not load rule code")

    monkeypatch.setattr(validation, "rules", forbidden_rules)
    result = validation.validate_packs(["ruby"], ruby_corpus)
    assert result["passed"] is True
    measured = runner.analyze_source("ruby", b"eval(value)\n")
    security = next(
        value for value in measured.metrics if value.metric_id == "security.code.candidates"
    )
    assert measured.security is None
    assert security.status == "unsupported" and security.value is None


def test_declarative_profiles_cannot_claim_callable_complexity(monkeypatch, sql_corpus):
    _changed_config(
        monkeypatch,
        "sql",
        lambda config: _change_metric(
            config,
            "complexity.cyclomatic.syntax",
            status="supported",
            implementation="codespyglass.languages.sql.complexity",
        ),
    )
    assert "require not_applicable callable" in _errors(
        validation.validate_packs(["sql"], sql_corpus)
    )


def test_not_applicable_golden_value_cannot_be_replaced_with_zero(sql_corpus):
    location = sql_corpus / "sql" / "conformance.json"
    cases = json.loads(location.read_text())
    cases["cases"][0]["metrics"][0].update(status="completed", value=0, reason=None)
    location.write_text(json.dumps(cases))
    assert "applicability" in _errors(validation.validate_packs(["sql"], sql_corpus))


def test_runtime_cannot_override_na_capability_with_completed_zero(monkeypatch, sql_corpus):
    original = validation.analyze_source

    def fabricated(*args, **kwargs):
        measured = original(*args, **kwargs)
        return replace(
            measured,
            metrics=[
                MetricValue(value.metric_id, "completed", 0)
                if value.metric_id == "complexity.cyclomatic.syntax"
                else value
                for value in measured.metrics
            ],
        )

    monkeypatch.setattr(validation, "analyze_source", fabricated)
    assert "invalid profile metrics" in _errors(validation.validate_packs(["sql"], sql_corpus))


def test_unknown_sql_dialect_cannot_become_a_clean_zero(sql_corpus):
    location = sql_corpus / "sql" / "conformance.json"
    cases = json.loads(location.read_text())
    unknown = next(case for case in cases["cases"] if case["name"] == "unknown-dialect")
    for value in unknown["metrics"]:
        if value["status"] == "partial":
            value.update(status="completed", value=0, reason=None)
    location.write_text(json.dumps(cases))
    assert "golden values" in _errors(validation.validate_packs(["sql"], sql_corpus))


def test_sql_dialect_declarations_and_fixture_coverage_are_reviewable(monkeypatch, sql_corpus):
    _changed_config(
        monkeypatch,
        "sql",
        lambda config: config["dialects"].update(
            unreviewed={
                "name": "Unreviewed engine",
                "status": "unsupported",
                "reason": "No reviewed parser yet.",
            }
        ),
    )
    assert "Every declared SQL dialect" in _errors(validation.validate_packs(["sql"], sql_corpus))


def test_missing_dialect_map_or_fallback_claims_fail(monkeypatch, sql_corpus):
    _changed_config(
        monkeypatch, "sql", lambda config: config["dialects"]["hana"].update(status="supported")
    )
    assert "explicit grammar and procedural scope" in _errors(
        validation.validate_packs(["sql"], sql_corpus)
    )


def test_profile_golden_metrics_are_required_for_sql(sql_corpus):
    location = sql_corpus / "sql" / "conformance.json"
    cases = json.loads(location.read_text())
    cases["cases"][0].pop("metrics")
    location.write_text(json.dumps(cases))
    assert "expected profile metrics" in _errors(validation.validate_packs(["sql"], sql_corpus))


def test_sql_procedural_partial_preserves_only_declared_known_envelopes():
    result = validation.validate_packs(["sql"])
    assert result["passed"] is True
    fixture = validation.DEFAULT_FIXTURES_ROOT / "sql" / "tsql_routine.sql"
    measured = runner.analyze_source(
        "sql", fixture.read_bytes(), ".sql", "routine.sql", dialect="tsql"
    )
    assert measured.status == "partial"
    by_id = {value.metric_id: value for value in measured.metrics}
    assert by_id["sql.routines.count"].status == "completed"
    assert by_id["sql.routines.count"].value == 1
    assert by_id["sql.query.joins.count"].status == "partial"
    assert by_id["sql.query.joins.count"].value is None


def test_conditional_detection_allows_extensionless_scoped_pack(monkeypatch, ruby_corpus):
    _changed_config(
        monkeypatch,
        "ruby",
        lambda config: config.update(
            extensions=[], detection="path_context", filenames=["Gemfile"]
        ),
    )
    assert validation.validate_packs(["ruby"], ruby_corpus)["passed"] is True


def test_conditional_shared_extensions_require_distinct_explicit_selectors(
    monkeypatch, ruby_corpus
):
    original = validation.manifest

    def conditional(language_id):
        config = copy.deepcopy(original(language_id))
        if language_id in {"ruby", "kotlin"}:
            config.update(extensions=[".yaml"], detection="path_context", filenames=["same.yaml"])
        return config

    monkeypatch.setattr(validation, "manifest", conditional)
    result = validation.validate_packs(["ruby"], ruby_corpus)
    assert "Conditional detection conflicts" in _errors(result)
    assert result["packs"][0]["cases_checked"] == 0


def test_shared_conditional_extension_does_not_look_like_global_claim(monkeypatch, ruby_corpus):
    original = validation.manifest

    def conditional(language_id):
        config = copy.deepcopy(original(language_id))
        if language_id in {"ruby", "kotlin"}:
            config.update(
                extensions=[".yaml"], detection="path_context", filenames=[language_id + ".yaml"]
            )
        return config

    monkeypatch.setattr(validation, "manifest", conditional)
    assert validation.validate_packs(["ruby"], ruby_corpus)["passed"] is True


def test_failed_metric_reasons_and_numeric_types_are_not_silent_defaults(monkeypatch, sql_corpus):
    original = validation.analyze_source

    def fabricated(*args, **kwargs):
        measured = original(*args, **kwargs)
        values = [asdict(value) for value in measured.metrics]
        values[0].update(status="not_applicable", value=False)
        # Preserve the shared record type while bypassing constructor checks to
        # represent a broken contributor returning malformed runtime values.
        bad = object.__new__(MetricValue)
        for field, value in values[0].items():
            object.__setattr__(bad, field, value)
        return replace(measured, metrics=[bad, *measured.metrics[1:]])

    monkeypatch.setattr(validation, "analyze_source", fabricated)
    assert "invalid profile metrics" in _errors(validation.validate_packs(["sql"], sql_corpus))
