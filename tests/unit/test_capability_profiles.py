"""Capability status, applicability and aggregation are independently testable."""

from copy import deepcopy

import pytest

from codespyglass.languages.base import FunctionMetric, MetricValue
from codespyglass.languages.profiles import (
    CALLABLE_METRICS,
    normalize_metrics,
    summarize_metrics,
    unavailable_metrics,
)
from codespyglass.languages.registry import manifest


@pytest.mark.parametrize(
    "kwargs",
    [
        {"status": "unknown", "value": None, "reason": "unknown"},
        {"status": "completed", "value": None},
        {"status": "completed", "value": True},
        {"status": "completed", "value": -1},
        {"status": "unsupported", "value": 0, "reason": "unsupported"},
        {"status": "not_applicable", "value": 0, "reason": "not applicable"},
        {"status": "failed", "value": 0, "reason": "failed"},
        {"status": "partial", "value": None},
        {"status": "unsupported", "value": None},
        {"status": "not_applicable", "value": None},
        {"status": "completed", "value": 1, "line": 0},
        {"status": "completed", "value": 1, "line": True},
    ],
)
def test_metric_values_reject_unknown_as_zero_and_invalid_counts(kwargs):
    with pytest.raises(ValueError):
        MetricValue("test.metric", **kwargs)


def test_completed_zero_and_explicit_unavailable_remain_distinct():
    assert MetricValue("test.metric", "completed", 0).value == 0
    assert MetricValue("test.metric", "partial", None, reason="partial input").value is None
    assert MetricValue("test.metric", "unsupported", None, reason="no implementation").value is None
    assert (
        MetricValue("test.metric", "not_applicable", None, reason="no callable scope").value is None
    )


def test_declarative_profile_keeps_not_applicable_on_parse_failure():
    config = manifest("sql")
    values = {
        value.metric_id: value for value in unavailable_metrics(config, "partial", "no dialect")
    }
    assert set(values) == {declaration["id"] for declaration in config["metrics"]}
    for metric_id in CALLABLE_METRICS:
        assert values[metric_id].status == "not_applicable"
        assert values[metric_id].value is None
        assert values[metric_id].reason == config["metrics"][0]["reason"]
    assert values["sql.statements.count"].status == "partial"
    assert values["sql.statements.count"].value is None
    assert values["sql.statements.count"].reason == "no dialect"


def test_supported_metric_omission_is_partial_not_zero():
    values = {
        value.metric_id: value for value in normalize_metrics(manifest("python"), [], None, None)
    }
    assert all(value.status == "partial" and value.value is None for value in values.values())


def test_valid_file_without_functions_has_zero_count_and_na_per_function_metrics():
    values = {value.metric_id: value for value in normalize_metrics(manifest("python"), [], [], [])}
    assert values["complexity.functions.count"].value == 0
    assert values["complexity.functions.count"].status == "completed"
    for metric_id in CALLABLE_METRICS[1:]:
        assert values[metric_id].status == "not_applicable"
        assert values[metric_id].value is None
    assert values["security.code.candidates"].value == 0


def test_normalization_rejects_an_undeclared_metric():
    with pytest.raises(ValueError, match="undeclared metric"):
        normalize_metrics(
            manifest("python"), [MetricValue("unreviewed.metric", "completed", 1)], [], []
        )


def test_declared_unsupported_does_not_invoke_its_implementation(monkeypatch):
    from codespyglass.languages import runner

    config = deepcopy(manifest("python"))
    for declaration in config["metrics"]:
        if declaration["id"] in CALLABLE_METRICS:
            declaration["status"] = "unsupported"
            declaration["reason"] = "Synthetic contract test has no callable implementation."
            declaration.pop("implementation")
    real_import = runner.import_module

    def selected_import(name):
        if name.endswith(".complexity"):
            raise AssertionError("an unsupported implementation must not run")
        return real_import(name)

    monkeypatch.setattr(runner, "manifest", lambda _language: config)
    monkeypatch.setattr(runner, "import_module", selected_import)
    result = runner.analyze_source("python", b"eval('1 + 1')\n")
    assert result.status == "completed"
    assert result.functions is None
    assert len(result.security) == 1
    for value in result.metrics:
        if value.metric_id in CALLABLE_METRICS:
            assert value.status == "unsupported" and value.value is None


def test_callable_aggregates_use_maximum_while_counts_use_sum():
    config = manifest("python")
    first = normalize_metrics(
        config, [], [FunctionMetric(1, 3, 2, 1), FunctionMetric(5, 8, 7, 3)], []
    )
    second = normalize_metrics(config, [], [FunctionMetric(2, 5, 4, 2)], [])
    values = {value["metric_id"]: value for value in summarize_metrics(config, [first, second])}
    assert values["complexity.functions.count"]["value"] == 3
    assert values["complexity.functions.count"]["aggregation"] == "sum"
    assert values["complexity.cyclomatic.syntax"]["value"] == 7
    assert values["complexity.nesting.syntax"]["value"] == 3
    assert values["complexity.function.physical_lines"]["value"] == 4
    assert values["complexity.cyclomatic.syntax"]["aggregation"] == "max"
    assert values["security.code.candidates"]["value"] == 0


def test_not_applicable_files_are_not_in_applicable_coverage_numerator():
    config = manifest("python")
    no_functions = normalize_metrics(config, [], [], [])
    with_function = normalize_metrics(config, [], [FunctionMetric(1, 3, 2, 1)], [])
    values = {
        value["metric_id"]: value
        for value in summarize_metrics(config, [no_functions, with_function])
    }
    cyclomatic = values["complexity.cyclomatic.syntax"]
    assert cyclomatic["files_total"] == 2
    assert cyclomatic["files_applicable"] == 1
    assert cyclomatic["files_measured"] == 1
    assert cyclomatic["value"] == 2


@pytest.mark.parametrize("unmeasured_kind", ["not_applicable", "partial"])
@pytest.mark.parametrize("measured_first", [False, True])
def test_summary_units_do_not_depend_on_first_file_applicability(unmeasured_kind, measured_first):
    config = manifest("typescript")
    unmeasured = (
        normalize_metrics(config, [], [], [])
        if unmeasured_kind == "not_applicable"
        else unavailable_metrics(config, "partial", "Source unavailable.")
    )
    measured = normalize_metrics(config, [], [FunctionMetric(1, 9, 3, 2)], [])
    files = [measured, unmeasured] if measured_first else [unmeasured, measured]
    rows = {value["metric_id"]: value for value in summarize_metrics(config, files)}

    assert rows["complexity.cyclomatic.syntax"]["unit"] == "decisions"
    assert rows["complexity.function.physical_lines"]["unit"] == "lines"
    assert rows["complexity.nesting.syntax"]["unit"] == "levels"
    assert rows["complexity.functions.count"]["unit"] == "count"
    assert rows["complexity.function.physical_lines"]["value"] == 9


def test_declarative_coverage_is_na_and_never_one_measured_over_zero_applicable():
    config = manifest("sql")
    unavailable = unavailable_metrics(config, "partial", "dialect unavailable")
    values = {value["metric_id"]: value for value in summarize_metrics(config, [unavailable])}
    for metric_id in CALLABLE_METRICS:
        assert values[metric_id]["status"] == "not_applicable"
        assert values[metric_id]["value"] is None
        assert values[metric_id]["files_applicable"] == 0
        assert values[metric_id]["files_measured"] == 0
    assert values["sql.statements.count"]["status"] == "partial"
    assert values["sql.statements.count"]["value"] is None
