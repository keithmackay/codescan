"""Whole-system format eligibility and lossless presentation aggregation."""

from copy import deepcopy

import pytest

import codespyglass.renderers.composition_formats as grouping
from codespyglass.languages.registry import PACK_IDS, manifest
from codespyglass.renderers.composition_formats import group_composition_formats


def row(name, loc, files=1, **extra):
    return {
        "language": name,
        "file_format": name,
        "loc": loc,
        "files": files,
        "percentage": -1,
        "percentage_of_system": -1,
        **extra,
    }


def names(rows):
    return [item["file_format"] for item in rows]


@pytest.mark.parametrize("pack_id", PACK_IDS)
def test_registered_packs_with_implemented_rules_stay_visible_below_one_percent(pack_id):
    display_name = manifest(pack_id)["name"]
    result = group_composition_formats([row(display_name, 1)], system_loc=100_000)
    assert names(result.primary) == [display_name]
    assert not result.other and result.aggregate is None


def test_html_static_accessibility_rules_are_available_outside_pack_registry(monkeypatch):
    monkeypatch.setattr(grouping, "PACK_IDS", ())
    result = group_composition_formats([row("HTML", 1), row("CSS", 1)], system_loc=100_000)
    assert names(result.primary) == ["HTML"]
    assert names(result.other) == ["CSS"]


@pytest.mark.parametrize(
    "name",
    [
        "JSON",
        "YAML",
        "XML",
        "CSS",
        "RTF",
        "Containerfile",
        "Bicep parameters",
        "Terraform variables",
    ],
)
def test_format_recognition_and_partial_schema_parsers_do_not_imply_available_rules(name):
    result = group_composition_formats([row(name, 1)], system_loc=100_000)
    assert result.primary == []
    assert names(result.other) == [name]
    assert result.aggregate["loc"] == 1


def test_declared_pack_extensions_do_not_grant_generic_yaml_json_rule_support(monkeypatch):
    monkeypatch.setattr(grouping, "PACK_IDS", ("schema_deployment",))
    monkeypatch.setattr(
        grouping,
        "manifest",
        lambda _: {
            "name": "Schema-scoped deployment",
            "extensions": [".yaml", ".json"],
            "metrics": [{"status": "supported", "implementation": "example.metrics"}],
        },
    )
    result = group_composition_formats(
        [row("YAML", 1), row("JSON", 1), row("Schema-scoped deployment", 1)], system_loc=100_000
    )
    assert names(result.primary) == ["Schema-scoped deployment"]
    assert set(names(result.other)) == {"YAML", "JSON"}


def test_a_declared_pack_without_implemented_supported_metrics_does_not_keep_a_format(monkeypatch):
    monkeypatch.setattr(grouping, "PACK_IDS", ("newlang",))
    monkeypatch.setattr(
        grouping,
        "manifest",
        lambda _: {
            "name": "New language",
            "metrics": [
                {"status": "unsupported", "implementation": "example.metrics"},
                {"status": "supported"},
            ],
        },
    )
    result = group_composition_formats([row("New language", 1)], system_loc=100_000)
    assert result.primary == []


def test_exact_one_percent_is_inclusive_and_rounded_one_percent_is_not_enough():
    exact = group_composition_formats([row("JSON", 100)], system_loc=10_000)
    assert names(exact.primary) == ["JSON"]
    below = group_composition_formats(
        [row("JSON", 100, percentage_of_system=1.0)], system_loc=10_005
    )
    assert below.primary == []
    assert below.other[0]["percentage_of_system"] == 1.0
    assert below.aggregate["loc"] == 100


def test_threshold_uses_exact_integers_above_float_precision():
    system_loc = 10**18 + 1
    result = group_composition_formats(
        [row("JSON", system_loc // 100), row("YAML", system_loc // 100 + 1)], system_loc=system_loc
    )
    assert names(result.primary) == ["YAML"]
    assert names(result.other) == ["JSON"]


def test_global_format_choices_apply_consistently_to_project_rows():
    system = [row("JSON", 5_000), row("RTF", 500), row("Python", 94_500)]
    project = [row("RTF", 315, 3), row("JSON", 1), row("HTML", 1)]
    result = group_composition_formats(
        project, system_loc=100_000, scope_loc=1_000, system_rows=system
    )
    assert set(names(result.primary)) == {"JSON", "HTML"}
    assert names(result.other) == ["RTF"]
    assert result.aggregate == {
        "language": "Other",
        "file_format": "Other",
        "files": 3,
        "loc": 315,
        "percentage": 31.5,
        "percentage_of_system": 0.32,
    }
    assert (
        next(item for item in result.primary if item["file_format"] == "JSON")["percentage"] == 0.1
    )


def test_project_without_system_rows_still_uses_whole_system_denominator():
    result = group_composition_formats([row("RTF", 500)], system_loc=100_000, scope_loc=1_000)
    assert result.primary == []
    assert result.aggregate["percentage"] == 50
    assert result.aggregate["percentage_of_system"] == 0.5


def test_other_retains_all_zero_line_formats_with_file_counts():
    result = group_composition_formats(
        [row("PNG image", 0, 4), row("PDF", 0, 1)], system_loc=100_000, scope_loc=0
    )
    assert set(names(result.other)) == {"PNG image", "PDF"}
    assert result.aggregate["files"] == 5
    assert (
        result.aggregate["loc"]
        == result.aggregate["percentage"]
        == result.aggregate["percentage_of_system"]
        == 0
    )


def test_zero_system_total_keeps_only_rule_backed_formats_and_no_division_by_zero():
    result = group_composition_formats(
        [row("Python", 0), row("HTML", 0), row("JSON", 0), row("PNG image", 0)], system_loc=0
    )
    assert set(names(result.primary)) == {"Python", "HTML"}
    assert set(names(result.other)) == {"JSON", "PNG image"}
    assert all(item["percentage_of_system"] == 0 for item in result.primary + result.other)
    empty = group_composition_formats([], system_loc=0)
    assert empty.primary == empty.other == []
    assert empty.aggregate is None


def test_presentation_groups_reconcile_counts_and_percentages_without_losing_details():
    original = [
        row("Python", 970, 9),
        row("JSON", 10, 2),
        row("CSS", 8, 3),
        row("RTF", 7, 4),
        row("PNG image", 0, 5),
    ]
    result = group_composition_formats(original, system_loc=1_000, scope_loc=995)
    assert names(result.primary) == ["Python", "JSON"]
    assert names(result.other) == ["CSS", "RTF", "PNG image"]
    assert sum(item["loc"] for item in result.primary) + result.aggregate["loc"] == sum(
        item["loc"] for item in original
    )
    assert sum(item["files"] for item in result.primary) + result.aggregate["files"] == sum(
        item["files"] for item in original
    )
    assert result.aggregate["percentage"] == round(15 / 995 * 100, 2)
    assert result.aggregate["percentage_of_system"] == 1.5
    assert len(result.primary) + len(result.other) == len(original)


def test_order_is_repeatable_and_input_including_nested_metadata_is_not_mutated():
    original = [
        row("RTF", 7, detail={"values": [1]}),
        row("CSS", 8),
        row("Python", 970),
        row("JSON", 10),
    ]
    before = deepcopy(original)
    result = group_composition_formats(original, system_loc=1_000)
    reversed_result = group_composition_formats(list(reversed(original)), system_loc=1_000)
    assert result == reversed_result
    assert original == before
    result.other[1]["detail"]["values"].append(2)
    assert original == before


def test_header_and_shell_aliases_are_conservative(monkeypatch):
    rows = [row("C/C++", 1), row("Shell script", 1), row("Terraform", 1), row("HCL", 1)]
    assert len(group_composition_formats(rows, system_loc=100_000).primary) == 4
    monkeypatch.setattr(grouping, "PACK_IDS", ("c",))
    assert group_composition_formats([row("C/C++", 1)], system_loc=100_000).primary == []


@pytest.mark.parametrize(
    "kwargs",
    [
        {"system_loc": -1},
        {"system_loc": True},
        {"system_loc": 1.0},
        {"system_loc": 10, "scope_loc": -1},
    ],
)
def test_invalid_denominators_are_rejected_instead_of_inventing_thresholds(kwargs):
    with pytest.raises(ValueError, match="nonnegative integer"):
        group_composition_formats([], **kwargs)
