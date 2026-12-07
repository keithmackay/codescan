import json
import os
import shlex

import pytest

from codescan import setup_wizard as wizard
from codescan.project_preferences import (
    ProjectPreferences,
    load_project_preferences,
    save_project_preferences,
)
from codescan.run_contact import RunContact
from codescan.setup_preferences import (
    SetupPreferences,
    load_setup_preferences,
    save_setup_preferences,
)

CONTACT = ["Report Contact", "contact@example.com", ""]


@pytest.fixture
def session(tmp_path, monkeypatch):
    root = tmp_path / "客户 project"
    root.mkdir()
    (root / "main.py").write_text("print('example')\n")
    monkeypatch.setenv("CODESCAN_CONFIG_DIR", str(tmp_path / "settings"))
    monkeypatch.delenv("CODESCAN_REPORTS_DIR", raising=False)
    calls = []

    def scan(**kwargs):
        calls.append(kwargs)
        (kwargs["output"] / "report.html").write_text("report")

    monkeypatch.setattr(wizard, "write_scan", scan)
    monkeypatch.setattr(wizard, "_recommend", lambda root: [])
    monkeypatch.setattr(wizard, "_prepare", lambda ids, root: [])
    return root, calls


def _run(answers, *, initial=None, **kwargs):
    prompts, output, opened = [], [], []
    iterator = iter(answers)

    def ask(prompt):
        prompts.append(prompt)
        return next(iterator)

    def open_report(uri):
        opened.append(uri)
        return True

    status = wizard.run_setup_wizard(
        initial,
        input_fn=ask,
        output_fn=output.append,
        open_fn=kwargs.pop("open_fn", open_report),
        **kwargs,
    )
    return status, prompts, output, opened


def test_folder_choice_scans_with_plain_defaults_and_opens_report(session):
    root, calls = session
    before = sorted(path.name for path in root.iterdir())
    status, prompts, output, opened = _run([f'"{root}"', *CONTACT, "n"])
    assert status == 0
    assert len(calls) == 1
    options = calls[0]
    assert options["root"] == root
    assert options["run_contact"] == RunContact("Report Contact", "contact@example.com")
    assert options["developer_pseudonyms"] is True
    assert options["report_layout"] == "overall"
    assert options["activity_view"] == "aggregate"
    assert options["vulnerability_mode"] is None
    assert options["include_package_licenses"] is False
    assert options["external_tools"] == ()
    assert "identity_seed" not in options
    assert not options["output"].is_relative_to(root)
    assert opened == [(options["output"] / "report.html").as_uri()]
    assert any("Python: 1" in line for line in output)
    assert sorted(path.name for path in root.iterdir()) == before
    assert load_setup_preferences() == SetupPreferences(str(root), (), False)
    assert load_project_preferences(root) == ProjectPreferences("overall", "aggregate")
    assert len(prompts) == 5


def test_initial_folder_and_saved_folder_avoid_retyping(session):
    root, calls = session
    status, prompts, _, _ = _run([*CONTACT, "n"], initial=root)
    assert status == 0
    assert not any(prompt.startswith("Project folder") for prompt in prompts)
    assert _run(["", *CONTACT, ""])[0] == 0
    assert len(calls) == 2
    assert calls[0]["output"] != calls[1]["output"]


def test_contact_is_requested_again_and_not_saved_as_a_preference(session):
    root, calls = session
    assert _run([*CONTACT, "n"], initial=root)[0] == 0
    assert _run(["", "Second Contact", "second@example.com", "+44 20 1234 5678", ""])[0] == 0
    assert calls[0]["run_contact"] == RunContact("Report Contact", "contact@example.com")
    assert calls[1]["run_contact"] == RunContact(
        "Second Contact", "second@example.com", "+44 20 1234 5678"
    )
    for path in (root.parent / "settings").rglob("*.json"):
        if "reports" not in path.relative_to(root.parent / "settings").parts:
            text = path.read_text()
            assert "Contact" not in text
            assert "example.com" not in text


def test_contact_entry_and_retry_precede_project_discovery(session, monkeypatch):
    root, calls = session
    events = []
    discover = wizard.discover_files

    def record_discovery(folder):
        events.append("discovery")
        return discover(folder)

    monkeypatch.setattr(wizard, "discover_files", record_discovery)
    answers = iter(["", "Report Contact", "invalid", "contact@example.com", "", "n"])

    def ask(prompt):
        events.append("contact" if prompt.startswith("Contact") else "setup")
        return next(answers)

    assert (
        wizard.run_setup_wizard(
            root, input_fn=ask, output_fn=lambda line: None, open_fn=lambda uri: False
        )
        == 0
    )
    assert events[:6] == ["contact"] * 5 + ["discovery"]
    assert calls[0]["run_contact"] == RunContact("Report Contact", "contact@example.com")


@pytest.mark.parametrize("answer", ["q", "cancel", "quit"])
def test_contact_cancellation_precedes_discovery_and_settings_writes(session, monkeypatch, answer):
    root, calls = session

    def must_not_discover(*args, **kwargs):
        pytest.fail("Contact cancellation must happen before discovery")

    monkeypatch.setattr(wizard, "discover_files", must_not_discover)
    monkeypatch.setattr(wizard, "discover_subprojects", must_not_discover)
    status, _, output, opened = _run([answer], initial=root)
    assert status == 0 and calls == opened == []
    assert any("cancelled" in line for line in output)
    assert not (root.parent / "settings").exists()


def test_first_preview_recognizes_formats_without_reading_source(session, monkeypatch):
    root, _ = session
    (root / "config.json").write_text("{}")
    from codescan.discovery import discover_files

    files = discover_files(root)

    def no_source_read(self):
        raise AssertionError("Setup inventory must not read source contents")

    monkeypatch.setattr(type(root), "read_bytes", no_source_read)
    assert wizard._file_types(files) == {"Python": 1, "JSON": 1}


def test_drag_and_drop_quoted_path_is_not_executed(session):
    root, calls = session
    assert _run([f'"{root}"', *CONTACT, "n"])[0] == 0
    assert calls[0]["root"] == root
    # Shell syntax stays literal. A real directory containing it is accepted.
    special = root.parent / "$(touch should-not-exist)"
    special.mkdir()
    assert _run([str(special), *CONTACT, "n"])[0] == 0
    assert calls[1]["root"] == special
    assert not (root.parent / "should-not-exist").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX terminal escaping")
def test_drag_and_drop_backslash_escaped_spaces(session):
    root, calls = session
    escaped = str(root).replace(" ", "\\ ")
    assert _run([escaped, *CONTACT, "n"])[0] == 0
    assert calls[0]["root"] == root


@pytest.mark.skipif(os.name == "nt", reason="POSIX terminal escaping")
def test_drag_and_drop_shell_quoted_apostrophe_folder(session):
    root, calls = session
    folder = root.parent / "customer's project"
    folder.mkdir()
    assert _run([shlex.quote(str(folder)), *CONTACT, "n"])[0] == 0
    assert calls[0]["root"] == folder


def test_invalid_folder_and_unavailable_browse_have_path_fallback(session):
    root, calls = session

    def unavailable():
        raise ImportError("Tk not installed")

    status, _, output, _ = _run(
        [str(root / "missing"), "b", str(root), *CONTACT, "n"], browse_fn=unavailable
    )
    assert status == 0 and len(calls) == 1
    assert any("Browse is unavailable" in line for line in output)
    assert any("could not be opened" in line for line in output)


def test_native_browse_cancellation_returns_to_folder_choice(session):
    root, calls = session
    values = iter([None, str(root)])
    assert _run(["b", "b", *CONTACT, "n"], browse_fn=lambda: next(values))[0] == 0
    assert calls[0]["root"] == root


@pytest.mark.parametrize("answer", ["q", "cancel", "quit"])
def test_cancel_before_scan_has_no_target_or_settings_writes(session, answer):
    root, calls = session
    status, _, output, opened = _run([answer])
    assert status == 0 and calls == [] and opened == []
    assert any("cancelled" in line for line in output)
    assert not (root.parent / "settings").exists()


def test_eof_and_interrupt_are_clean_cancellations(session):
    _, calls = session
    for error in (EOFError, KeyboardInterrupt):

        def interrupted(prompt, error=error):
            raise error

        assert wizard.run_setup_wizard(input_fn=interrupted, output_fn=lambda text: None) == 0
    assert calls == []


def test_matching_tools_are_explicitly_prepared_and_failures_keep_selected_ids(
    session, monkeypatch
):
    root, calls = session
    selected = []
    monkeypatch.setattr(
        wizard,
        "_recommend",
        lambda root: [
            {
                "id": "ruff",
                "label": "Ruff",
                "reason": "1 Python file",
                "network": "Offline scan",
                "install_hint": "Downloads once",
            },
            {"id": "bandit", "label": "Bandit", "reason": "1 Python file"},
            {"id": "osv", "label": "OSV"},
        ],
    )

    def prepare(ids, root):
        selected.extend(ids)
        return [{"id": "ruff", "status": "failed", "reason": "Download unavailable"}]

    monkeypatch.setattr(wizard, "_prepare", prepare)
    status, _, output, _ = _run([*CONTACT, "invalid", "ruff", "n"], initial=root)
    assert status == 0
    assert selected == ["ruff"]
    assert calls[0]["external_tools"] == ("ruff",)
    assert calls[0]["external_tool_preparations"] == (
        {"id": "ruff", "status": "failed", "reason": "Download unavailable"},
    )
    assert any("Download unavailable" in line for line in output)
    assert any("Choose IDs" in line for line in output)
    assert load_setup_preferences().selected_tools == ("ruff",)


def test_osv_prepared_path_enables_existing_online_adapter(session, monkeypatch):
    root, calls = session
    executable = root.parent / "managed-tools" / "osv-scanner"
    prepared = []

    def prepare(ids, root):
        prepared.extend(ids)
        return [{"id": "osv", "status": "ready", "executable": str(executable)}]

    monkeypatch.setattr(wizard, "_prepare", prepare)
    status, _, _, _ = _run([*CONTACT, ""], initial=root)
    assert status == 0
    assert prepared == ["osv"]
    assert calls[0]["vulnerability_mode"] == "online"
    assert calls[0]["osv_scanner"] == str(executable)
    assert calls[0]["include_package_licenses"] is True
    assert calls[0]["external_tool_preparations"][0]["id"] == "osv"


@pytest.mark.parametrize("failure", [False, True])
def test_osv_failure_continues_with_visible_missing_checks(session, monkeypatch, failure):
    root, calls = session

    def prepare(ids, root):
        if failure:
            raise OSError("network unavailable")
        return [{"id": "osv", "status": "failed", "reason": "Download unavailable"}]

    monkeypatch.setattr(wizard, "_prepare", prepare)
    status, _, output, _ = _run([*CONTACT, "y"], initial=root)
    assert status == 0 and len(calls) == 1
    assert calls[0]["vulnerability_mode"] is None
    assert calls[0]["include_package_licenses"] is False
    assert any("will be shown as not assessed" in line for line in output)
    result = calls[0]["external_tool_preparations"]
    assert len(result) == 1 and result[0]["id"] == "osv" and result[0]["status"] == "failed"


def test_saved_tools_are_rechecked_and_inapplicable_choices_are_preserved(session, monkeypatch):
    root, calls = session
    save_setup_preferences(root, SetupPreferences(str(root), ("bandit", "gitleaks"), False))
    monkeypatch.setattr(wizard, "_recommend", lambda root: [{"id": "ruff"}, {"id": "gitleaks"}])
    assert _run([*CONTACT, "", ""], initial=root)[0] == 0
    assert calls[0]["external_tools"] == ("gitleaks",)
    assert load_setup_preferences().selected_tools == ("bandit", "gitleaks")


def test_nested_reporting_choices_reuse_separate_project_preferences(session):
    root, calls = session
    application = root / "apps" / "service"
    application.mkdir(parents=True)
    (application / "package.json").write_text("{}")
    save_project_preferences(root, ProjectPreferences("both", "separate"))
    status, _, _, _ = _run([*CONTACT, "", "", "n"], initial=root)
    assert status == 0
    assert calls[0]["report_layout"] == "both"
    assert calls[0]["activity_view"] == "separate"
    assert len(calls[0]["subproject_discovery"].projects) == 1


def test_sql_dialect_is_explicit_and_defaults_to_unassessed(session):
    root, calls = session
    (root / "query.sql").write_text("SELECT 1;")
    assert _run([*CONTACT, "n", "not-real", ""], initial=root)[0] == 0
    assert calls[0]["sql_dialect"] is None
    assert _run([*CONTACT, "n", "postgres"], initial=root)[0] == 0
    assert calls[1]["sql_dialect"] == "postgres"


def test_browser_open_failure_prints_complete_report_path(session):
    root, calls = session
    status, _, output, opened = _run([*CONTACT, "n"], initial=root, open_fn=lambda uri: False)
    assert status == 0 and opened == []
    assert f"Report: {calls[0]['output'] / 'report.html'}" in output
    assert "Open the report path above in your browser." in output


def test_optional_recommendation_failure_does_not_stop_builtin_scan(session, monkeypatch):
    root, calls = session

    def failed_recommendations(folder):
        raise OSError("catalog unavailable")

    monkeypatch.setattr(wizard, "_recommend", failed_recommendations)
    status, _, output, _ = _run([*CONTACT, "n"], initial=root)
    assert status == 0 and len(calls) == 1
    assert any("suggestions are unavailable" in line for line in output)


def test_scan_failure_is_reported_without_opening_report(session, monkeypatch):
    root, _ = session

    def fail(**kwargs):
        raise OSError("no disk space")

    monkeypatch.setattr(wizard, "write_scan", fail)
    status, _, output, opened = _run([*CONTACT, "n"], initial=root)
    assert status == 1 and opened == []
    assert any("could not finish" in line for line in output)


def test_invalid_storage_inside_target_fails_once_without_installing_or_writing(
    session, monkeypatch
):
    root, calls = session
    monkeypatch.setenv("CODESCAN_CONFIG_DIR", str(root / "settings"))
    status, prompts, output, opened = _run([], initial=root)
    assert status == 1 and not prompts and not calls and not opened
    assert not (root / "settings").exists()
    assert any("outside the scan folder" in line for line in output)


def test_actual_offline_wizard_browse_cancel_unicode_paths_and_native_evidence(
    tmp_path, monkeypatch
):
    root = tmp_path / "客户 project with spaces"
    root.mkdir()
    (root / "main.py").write_text("def greet(name):\n    return 'Hello ' + name\n")
    (root / "README.md").write_text("# Example\nA tiny test project.\n")
    (root / "settings.json").write_text('{"theme":"light"}\n')
    config = tmp_path / "用户 CodeScan settings"
    monkeypatch.setenv("CODESCAN_CONFIG_DIR", str(config))
    monkeypatch.delenv("CODESCAN_REPORTS_DIR", raising=False)

    def snapshot():
        return {
            path.relative_to(root).as_posix(): (
                path.stat().st_mode,
                path.stat().st_mtime_ns,
                path.read_bytes() if path.is_file() else None,
            )
            for path in root.rglob("*")
        }

    def no_preparation(ids, target):
        raise AssertionError("Declined tools must not be installed")

    monkeypatch.setattr(wizard, "_prepare", no_preparation)
    before = snapshot()
    status, prompts, output, opened = _run(
        ["b", f'"{root}"', *CONTACT, "skip", "n"], browse_fn=lambda: None
    )
    assert status == 0
    assert snapshot() == before
    reports = list((config / "reports").glob("*/report.html"))
    assert len(reports) == 1 and not reports[0].is_relative_to(root)
    assert opened == [reports[0].as_uri()]
    results = json.loads((reports[0].parent / "results.json").read_text())
    assert len(results["files"]) == 3
    assert results["run_contact"] == {
        "name": "Report Contact",
        "email": "contact@example.com",
        "phone": None,
    }
    analyzers = {item["name"]: item for item in results["analyzers"]}
    assert analyzers["inventory"]["status"] == "completed"
    assert analyzers["language.python"]["status"] == "completed"
    assert analyzers["vulnerability_lookup"]["status"] == "skipped"
    assert analyzers["package_license_lookup"]["status"] == "skipped"
    assert analyzers["developer_activity"]["status"] == "skipped"
    assert results["external_tool_runs"] == []
    html = reports[0].read_text()
    assert "Composition" in html and "Analysis" in html
    assert "Vulnerability scanning was not enabled." in html
    assert "Package-license lookup was omitted" in html
    assert len(prompts) == 7
    assert any("Online vulnerability and package-license checks are off" in line for line in output)


def test_tool_notes_are_shared_once_and_network_exceptions_keep_their_tool_ids():
    output = []
    tools = [
        {
            "id": "ruff",
            "label": "Ruff",
            "version": "1.0",
            "reason": "Python files",
            "install_hint": "Download once",
            "network": "Local checks",
        },
        {
            "id": "bandit",
            "label": "Bandit",
            "version": "2.0",
            "reason": "Python files",
            "install_hint": "Download once",
            "network": "Local checks",
        },
        {
            "id": "special",
            "label": "Special",
            "version": "3.0",
            "reason": "Matching files",
            "install_hint": "Download once",
            "network": "Requires a network request",
        },
    ]
    selected = wizard._choose_tools(tools, SetupPreferences(), lambda prompt: "skip", output.append)
    assert selected == ()
    assert sum("Download once" in line for line in output) == 1
    assert any("Network (ruff, bandit): Local checks" in line for line in output)
    assert any("Network (special): Requires a network request" in line for line in output)
    assert sum(line.startswith("  ruff:") for line in output) == 1


def test_any_native_browse_failure_falls_back_to_plain_path_input(session):
    root, calls = session

    def broken_gui():
        raise ValueError("platform GUI failed")

    status, _, output, _ = _run(["b", str(root), *CONTACT, "n"], browse_fn=broken_gui)
    assert status == 0 and len(calls) == 1
    assert any("Paste the folder path instead" in line for line in output)
