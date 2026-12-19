"""The configuration behind open alerts: pure reductions (issue #31). No network calls."""

from codespyglass.insights.alert_context import (
    admin_block,
    age_block,
    context_sentences,
    coverage_block,
    is_covered,
    parse_config,
    read_config,
    required_check_block,
    ruleset_block,
    security_updates_block,
    setup_block,
)


def _dep(path, ecosystem="npm", days=1.0, severity="high"):
    return {"source": "dependabot", "path": path, "ecosystem": ecosystem, "age_days": days,
            "severity": severity}  # fmt: skip


def test_update_entries_cover_their_directories_globs_and_ecosystems():
    config = parse_config({"version": 2, "updates": [
        {"package-ecosystem": "npm", "directory": "/web/"},
        {"package-ecosystem": "pip", "directories": ["/services/*", "/tools/**"]},
        {"package-ecosystem": "bundler", "directory": "/"}]})  # fmt: skip
    updates = config["updates"]
    assert config["directories"] == ["/", "/services/*", "/tools/**", "/web"]
    assert is_covered(_dep("web/package-lock.json"), updates)
    assert not is_covered(_dep("web/app/package-lock.json"), updates)  # entries do not recurse
    assert is_covered(_dep("services/api/requirements.txt", "pip"), updates)
    assert is_covered(_dep("tools/a/b/poetry.lock", "pip"), updates)
    assert not is_covered(_dep("services/api/package.json"), updates)  # ecosystem differs
    assert is_covered(_dep("Gemfile.lock", "rubygems"), updates)
    assert not is_covered(_dep(None), updates)


def test_coverage_counts_uncovered_alerts_by_directory():
    config = parse_config({"updates": [{"package-ecosystem": "npm", "directory": "/"}]})
    records = [_dep("package-lock.json"), *[_dep("apps/a/package-lock.json")] * 3,
               _dep("apps/b/package-lock.json")]  # fmt: skip
    block = coverage_block(config, records)
    assert (block["covered"], block["uncovered"]) == (1, 4)
    assert block["uncovered_by_directory"] == {"/apps/a": 3, "/apps/b": 1}
    assert coverage_block(config, None)["status"] == "unavailable"
    unreadable = parse_config({"version": 2})
    assert unreadable["status"] == "unavailable"
    assert coverage_block(unreadable, records)["status"] == "unavailable"


def test_configuration_is_read_from_the_checkout_as_data(tmp_path):
    assert read_config(None)["status"] == "unavailable"
    assert read_config(tmp_path)["configured"] is False
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "dependabot.yaml").write_text("updates: [unclosed\n")
    assert "could not be parsed" in read_config(tmp_path)["reason"]
    (tmp_path / ".github" / "dependabot.yaml").write_text(
        "version: 2\nupdates:\n  - package-ecosystem: gomod\n    directory: /\n"
    )
    assert read_config(tmp_path)["ecosystems"] == ["gomod"]


def test_age_is_oldest_and_median_per_source_and_severity():
    records = [_dep("a", days=d) for d in (2.0, 10.0, 40.0)] + [
        {"source": "code_scanning", "tool": "CodeQL", "severity": "critical", "age_days": 5.0},
        {"source": "secret_scanning", "severity": "secret", "age_days": None},
    ]
    block = age_block(records, complete=False)
    assert block["status"] == "partial"
    rows = {row["source"]: row for row in block["by_source"]}
    assert rows["dependabot"]["by_severity"]["high"] == {
        "open": 3,
        "oldest_days": 40.0,
        "median_days": 10.0,
    }
    assert rows["code_scanning"]["label"] == "code scanning (CodeQL)"
    assert "secret_scanning" not in rows  # no readable age, no row


def test_enforcement_blocks_never_guess():
    assert required_check_block(None, None, "refused")["status"] == "unavailable"
    unprotected = required_check_block({"protected": False}, None, None)
    assert unprotected["required"] is False and unprotected["required_checks"] == 0
    assert ruleset_block(None, "refused") == {"status": "unavailable", "reason": "refused"}
    checks = ruleset_block([{"type": "required_status_checks", "parameters": {
        "required_status_checks": [{"context": "codeql / analyze"}]}}], None)  # fmt: skip
    assert checks["required"] is True and checks["code_scanning_rule"] is False
    assert admin_block(False, None, None)["status"] == "not_applicable"
    assert admin_block(True, None, "refused")["status"] == "unavailable"
    assert (
        admin_block(True, {"enforce_admins": {"enabled": True}}, None)["admins_can_bypass"] is False
    )
    advanced = setup_block({"state": "not-configured"}, None, "enabled")
    assert advanced["type"] == "advanced" and advanced["query_suite"] is None


def test_security_updates_prefer_the_api_then_settings_then_unavailable():
    assert security_updates_block({"enabled": True, "paused": True}, None, "unknown")["paused"]
    assert security_updates_block(None, "x", "enabled")["source"] == "settings"
    assert security_updates_block(None, "refused", "unknown") == {
        "status": "unavailable",
        "reason": "refused",
    }


def test_wording_names_only_what_was_read():
    features = {"code_scanning": "enabled", "dependabot_alerts": "enabled"}
    context = {
        "code_scanning_enforcement": {"required": False, "setup": {"type": "advanced"}},
        "dependabot_automation": {
            "security_updates": {"status": "completed", "enabled": True, "paused": False},
            "version_updates": {"status": "unavailable", "reason": "x"},
            "coverage": {"status": "completed", "open": 10, "uncovered": 2},
        },
    }
    assert context_sentences(context, features) == [
        "Code scanning runs, but no branch rule requires its results",
        (
            "Dependabot security updates are enabled; 2 of 10 open Dependabot alerts are in "
            "manifests no update configuration covers"
        ),
    ]
    assert context_sentences(context, {}) == []
    assert context_sentences(None, features) == []
