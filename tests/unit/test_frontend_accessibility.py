import json

from codespyglass.analyzers.dependencies import Dependency
from codespyglass.analyzers.frontend_accessibility import analyze_frontend_accessibility
from codespyglass.cli import main


def test_static_html_missing_image_alternative_is_a_wcag_review_candidate(tmp_path):
    (tmp_path / "index.html").write_text(
        "<main>\n  <img src='diagram.png'>\n</main>\n", encoding="utf-8"
    )

    findings, status, message = analyze_frontend_accessibility(tmp_path, [])

    finding = next(
        item for item in findings if item.id == "FRONTEND-ACCESSIBILITY-HTML-IMG-ALT-001"
    )
    assert status == "completed"
    assert finding.evidence[0].path == "index.html"
    assert "line 2" in finding.evidence[0].detail
    assert "WCAG 2.2 SC 1.1.1" in finding.evidence[0].detail
    assert "not a conformance determination" in " ".join(finding.limitations)
    assert "1 source issue candidate(s)" in message


def test_static_html_alternatives_and_explicit_decorative_images_are_not_flagged(tmp_path):
    (tmp_path / "index.htm").write_text(
        "<img src='a.png' alt='A'>\n"
        "<img src='b.png' alt=''>\n"
        "<img src='c.png' aria-label='C'>\n"
        "<img src='d.png' aria-labelledby='d-label'>\n"
        "<img src='e.png' title='E'>\n"
        "<img src='f.png' role='presentation'>\n"
        "<img src='g.png' role='none'>\n"
        "<img src='h.png' aria-hidden='true'>\n",
        encoding="utf-8",
    )

    findings, status, message = analyze_frontend_accessibility(tmp_path, [])

    assert status == "completed"
    assert not any(item.id == "FRONTEND-ACCESSIBILITY-HTML-IMG-ALT-001" for item in findings)
    assert "1 frontend source file(s)" in message
    assert "parsed 1 static HTML file(s)" in message


def test_static_html_unlabeled_form_controls_are_wcag_name_review_candidates(tmp_path):
    (tmp_path / "form.html").write_text(
        "<input id='search' type='search' placeholder='PRIVATE_PLACEHOLDER'>\n"
        "<select name='region'></select>\n"
        "<textarea name='comments'></textarea>\n",
        encoding="utf-8",
    )

    findings, status, message = analyze_frontend_accessibility(tmp_path, [])

    finding = next(
        item for item in findings if item.id == "FRONTEND-ACCESSIBILITY-HTML-FORM-NAME-001"
    )
    assert status == "completed"
    assert len(finding.evidence) == 3
    assert [item.detail.split(": ", 1)[0] for item in finding.evidence] == [
        "line 1",
        "line 2",
        "line 3",
    ]
    assert all("WCAG 2.2 SC 4.1.2" in item.detail for item in finding.evidence)
    assert "PRIVATE_PLACEHOLDER" not in str(findings)
    assert "3 source issue candidate(s)" in message


def test_static_html_form_control_name_clues_prevent_candidates(tmp_path):
    (tmp_path / "form.html").write_text(
        "<input id='email' type='email'><label for='email'>Email</label>\n"
        "<label><input type='checkbox'>Agree</label>\n"
        "<input aria-label='Search'>\n"
        "<input aria-labelledby='search-label'>\n"
        "<textarea title='Notes'></textarea>\n"
        "<input type='hidden'><input type='submit' value='Send'>\n"
        "<input type='image' alt='Continue'>\n",
        encoding="utf-8",
    )

    findings, status, _ = analyze_frontend_accessibility(tmp_path, [])

    assert status == "completed"
    assert not any(item.id == "FRONTEND-ACCESSIBILITY-HTML-FORM-NAME-001" for item in findings)


def test_static_html_image_only_link_without_name_is_a_wcag_review_candidate(tmp_path):
    (tmp_path / "links.html").write_text(
        "<a href='/next'><img src='icon.svg' alt=''></a>\n"
        "<a href='/home' aria-label='Home'><img src='home.svg' alt=''></a>\n"
        "<a href='/docs'><img src='docs.svg' alt='Documentation'></a>\n"
        "<a href='/more'>PRIVATE_LINK_TEXT</a>\n",
        encoding="utf-8",
    )

    findings, status, message = analyze_frontend_accessibility(tmp_path, [])

    finding = next(
        item for item in findings if item.id == "FRONTEND-ACCESSIBILITY-HTML-IMAGE-LINK-NAME-001"
    )
    assert status == "completed"
    assert len(finding.evidence) == 1
    assert finding.evidence[0].path == "links.html"
    assert "line 1" in finding.evidence[0].detail
    assert "WCAG 2.2 SC 2.4.4 / 4.1.2" in finding.evidence[0].detail
    assert "PRIVATE_LINK_TEXT" not in str(findings)
    assert "1 source issue candidate(s)" in message


def test_static_html_image_link_name_clues_prevent_candidates(tmp_path):
    (tmp_path / "links.html").write_text(
        "<a href='/home' aria-labelledby='home-name'><img src='home.svg' alt=''></a>\n"
        "<a href='/docs'><img src='docs.svg' title='Documentation'></a>\n"
        "<a href='/more'><span>More information</span><img src='more.svg' alt=''></a>\n",
        encoding="utf-8",
    )

    findings, status, _ = analyze_frontend_accessibility(tmp_path, [])

    assert status == "completed"
    assert not any(
        item.id == "FRONTEND-ACCESSIBILITY-HTML-IMAGE-LINK-NAME-001" for item in findings
    )


def test_frontend_accessibility_reports_tools_usability_and_honors_excludes(tmp_path):
    test_dir = tmp_path / "tests" / "accessibility"
    test_dir.mkdir(parents=True)
    (test_dir / "a11y.test.tsx").write_text("export {};\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "usability-task-script.md").write_text("Task\n", encoding="utf-8")
    dependencies = [
        Dependency("npm", "axe-core", "4.0.0", "package-lock.json"),
    ]

    findings, status, _ = analyze_frontend_accessibility(
        tmp_path, dependencies, excludes=("tests/**",)
    )

    by_id = {item.id: item for item in findings}
    assert status == "completed"
    assert "FRONTEND-ACCESSIBILITY-EVIDENCE-001" in by_id
    assert "FRONTEND-USABILITY-EVIDENCE-001" in by_id
    assert all(
        item.path != "tests/accessibility/a11y.test.tsx"
        for item in by_id["FRONTEND-ACCESSIBILITY-EVIDENCE-001"].evidence
    )
    assert "axe-core" in str(by_id["FRONTEND-ACCESSIBILITY-EVIDENCE-001"].evidence)


def test_accessibility_test_calls_are_separate_evidence_and_payload_is_omitted(tmp_path):
    test_dir = tmp_path / "tests" / "ui"
    test_dir.mkdir(parents=True)
    (test_dir / "accessibility.test.ts").write_text(
        "axe.run(document);\n"
        "cy.injectAxe();\n"
        "cy.checkA11y();\n"
        "expect(results).toHaveNoViolations();\n"
        "new AxeBuilder({ page });\n"
        "pa11y(url); // PRIVATE_USER_TEXT\n",
        encoding="utf-8",
    )

    findings, status, message = analyze_frontend_accessibility(tmp_path, [])

    finding = next(item for item in findings if item.id == "FRONTEND-ACCESSIBILITY-TEST-CALLS-001")
    assert status == "completed"
    assert len(finding.evidence) == 6
    assert {item.detail.split(": ", 1)[1] for item in finding.evidence} == {
        "axe.run pattern",
        "injectAxe pattern",
        "checkA11y pattern",
        "toHaveNoViolations pattern",
        "AxeBuilder pattern",
        "pa11y pattern",
    }
    assert all(item.path == "tests/ui/accessibility.test.ts" for item in finding.evidence)
    assert "PRIVATE_USER_TEXT" not in str(findings)
    assert "6 accessibility test-call candidate(s)" in message


def test_usability_research_artifact_markers_cover_common_document_names(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    names = (
        "research-plan.md",
        "interview_guide.md",
        "study-plan.md",
        "participant-screener.md",
        "interview-notes.md",
        "survey-script.md",
        "moderated-test-plan.md",
        "unmoderated_test.md",
        "task-analysis.md",
        "customer-journey-map.md",
    )
    for name in names:
        (docs / name).write_text("PRIVATE_RESEARCH_DETAIL\n", encoding="utf-8")

    findings, status, _ = analyze_frontend_accessibility(tmp_path, [])

    finding = next(item for item in findings if item.id == "FRONTEND-USABILITY-EVIDENCE-001")
    assert status == "completed"
    assert {item.path for item in finding.evidence} == {f"docs/{name}" for name in names}
    assert "do not establish that a study was conducted" in " ".join(finding.limitations)
    assert "PRIVATE_RESEARCH_DETAIL" not in str(findings)


def test_ci_accessibility_commands_are_reported_without_arguments_or_secret_values(tmp_path):
    workflow = tmp_path / ".github" / "workflows"
    workflow.mkdir(parents=True)
    (workflow / "checks.yml").write_text(
        "steps:\n"
        "  - run: npx pa11y-ci --auth PRIVATE_TOKEN\n"
        "  - run: npm run test:a11y\n"
        "  - run: npm install axe-core pa11y-ci\n"
        "  # npx pa11y-ci should not be treated as a command\n",
        encoding="utf-8",
    )

    findings, status, message = analyze_frontend_accessibility(tmp_path, [])

    finding = next(item for item in findings if item.id == "FRONTEND-ACCESSIBILITY-CI-COMMANDS-001")
    assert status == "completed"
    assert len(finding.evidence) == 2
    assert [item.detail for item in finding.evidence] == [
        "line 2: axe/Pa11y CLI command",
        "line 3: package script name indicates accessibility checks",
    ]
    assert all(item.path == ".github/workflows/checks.yml" for item in finding.evidence)
    assert "PRIVATE_TOKEN" not in str(findings)
    assert "2 accessibility CI command candidate(s)" in message


def test_ci_detects_package_manager_wrappers_scripts_and_reusable_actions(tmp_path):
    workflow = tmp_path / ".github" / "workflows"
    workflow.mkdir(parents=True)
    (workflow / "checks.yml").write_text(
        "steps:\n"
        "  - run: corepack pnpm --filter ui run test:accessibility\n"
        "  - run: bun run a11y:check\n"
        "  - run: npx --yes @axe-core/cli ./dist\n"
        "  - run: node scripts/check-accessibility.mjs\n"
        "  - uses: pa11y/action@v1\n"
        "  - uses: ./.github/workflows/accessibility.yml\n"
        "  - run: npm install pa11y-ci\n"
        "  - uses: actions/checkout@v4\n",
        encoding="utf-8",
    )

    findings, status, _ = analyze_frontend_accessibility(tmp_path, [])

    finding = next(item for item in findings if item.id == "FRONTEND-ACCESSIBILITY-CI-COMMANDS-001")
    assert status == "completed"
    assert len(finding.evidence) == 6
    assert [item.detail for item in finding.evidence] == [
        "line 2: package script name indicates accessibility checks",
        "line 3: package script name indicates accessibility checks",
        "line 4: axe/Pa11y CLI command",
        "line 5: script filename indicates accessibility checks",
        "line 6: accessibility-named action or reusable workflow reference",
        "line 7: accessibility-named action or reusable workflow reference",
    ]


def test_ci_accessibility_commands_honor_excludes(tmp_path):
    workflow = tmp_path / ".github" / "workflows"
    workflow.mkdir(parents=True)
    (workflow / "checks.yml").write_text("run: npx pa11y-ci\n", encoding="utf-8")

    findings, status, message = analyze_frontend_accessibility(
        tmp_path, [], excludes=(".github/workflows/**",)
    )

    assert findings == []
    assert status == "completed"
    assert "0 accessibility CI command candidate(s)" in message


def test_oversized_ci_configuration_marks_analyzer_partial(tmp_path, monkeypatch):
    import codespyglass.analyzers.frontend_accessibility as analyzer

    workflow = tmp_path / ".github" / "workflows"
    workflow.mkdir(parents=True)
    (workflow / "checks.yml").write_text("run: npx pa11y-ci\n", encoding="utf-8")
    monkeypatch.setattr(analyzer, "MAX_CI_CONFIG_BYTES", 1)

    findings, status, _ = analyze_frontend_accessibility(tmp_path, [])

    by_id = {item.id: item for item in findings}
    assert status == "partial"
    assert by_id["FRONTEND-ACCESSIBILITY-CI-PARTIAL-001"].evidence[0].path == (
        ".github/workflows/checks.yml"
    )
    assert not any(item.id == "FRONTEND-ACCESSIBILITY-CI-COMMANDS-001" for item in findings)


def test_accessibility_test_inspection_resource_limit_is_partial(tmp_path, monkeypatch):
    import codespyglass.analyzers.frontend_accessibility as analyzer

    test_dir = tmp_path / "tests"
    test_dir.mkdir()
    (test_dir / "a11y.test.ts").write_text("axe.run(document);\n", encoding="utf-8")
    monkeypatch.setattr(analyzer, "MAX_ACCESSIBILITY_TEST_BYTES", 1)

    findings, status, _ = analyze_frontend_accessibility(tmp_path, [])

    by_id = {item.id: item for item in findings}
    assert status == "partial"
    assert by_id["FRONTEND-ACCESSIBILITY-TESTS-PARTIAL-001"].evidence[0].path == (
        "tests/a11y.test.ts"
    )
    assert not any(item.id == "FRONTEND-ACCESSIBILITY-TEST-CALLS-001" for item in findings)


def test_oversized_static_html_marks_analyzer_partial(tmp_path, monkeypatch):
    import codespyglass.analyzers.frontend_accessibility as analyzer

    (tmp_path / "large.html").write_text("<img src='x'>\n", encoding="utf-8")
    monkeypatch.setattr(analyzer, "MAX_HTML_BYTES", 1)

    findings, status, _ = analyze_frontend_accessibility(tmp_path, [])

    by_id = {item.id: item for item in findings}
    assert status == "partial"
    assert by_id["FRONTEND-ACCESSIBILITY-HTML-PARTIAL-001"].evidence[0].path == "large.html"
    assert not any(item.id == "FRONTEND-ACCESSIBILITY-HTML-IMG-ALT-001" for item in findings)


def test_jsx_without_analyzer_support_is_not_reported_as_accessible_or_inaccessible(tmp_path):
    (tmp_path / "component.tsx").write_text(
        "export const View = () => <img src='diagram.png' />;\n", encoding="utf-8"
    )

    findings, status, message = analyze_frontend_accessibility(tmp_path, [])

    assert findings == []
    assert status == "completed"
    assert "1 frontend source file(s)" in message
    assert "parsed 0 static HTML file(s)" in message


def test_scan_outputs_accessibility_candidate_in_json_and_markdown(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "index.html").write_text("<img src='diagram.png'>\n", encoding="utf-8")
    output = tmp_path / "out"

    assert main(["scan", str(project), "--minimal", "--output", str(output)]) == 0

    payload = json.loads((output / "results.json").read_text(encoding="utf-8"))
    result = next(
        item
        for item in payload["findings"]
        if item["id"] == "FRONTEND-ACCESSIBILITY-HTML-IMG-ALT-001"
    )
    report = (output / "report.md").read_text(encoding="utf-8")
    assert result["evidence"][0]["path"] == "index.html"
    assert "Static HTML image may lack a text alternative" in report
    assert "WCAG 2.2 SC 1.1.1" in report
