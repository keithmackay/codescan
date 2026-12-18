import json

from codespyglass.cli import main
from codespyglass.languages.profiles import PROFILE_METRICS
from codespyglass.languages.registry import PACK_IDS


def test_language_list_and_offline_contributor_gate(capsys):
    assert main(["languages", "list", "--format", "json"]) == 0
    catalog = json.loads(capsys.readouterr().out)
    assert {pack["id"] for pack in catalog["packs"]} == set(PACK_IDS)
    assert all(
        {metric["id"] for metric in pack["metrics"]} == set(PROFILE_METRICS[pack["metric_profile"]])
        for pack in catalog["packs"]
    )
    assert main(["languages", "validate", "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["passed"] is True
    assert len(report["packs"]) == len(PACK_IDS)
    assert all(pack["passed"] and pack["cases_checked"] >= 5 for pack in report["packs"])


def test_language_gate_missing_fixtures_fails_without_leaking_path(tmp_path, capsys):
    assert (
        main(["languages", "validate", "php", "--fixtures-root", str(tmp_path), "--format", "json"])
        == 1
    )
    output = capsys.readouterr().out
    assert str(tmp_path) not in output
    report = json.loads(output)
    assert report["passed"] is False
    assert report["packs"][0]["errors"]


def test_unknown_pack_is_a_cli_usage_error(capsys):
    assert main(["languages", "validate", "unreviewed-pack"]) == 2
    assert "invalid choice" in capsys.readouterr().err
