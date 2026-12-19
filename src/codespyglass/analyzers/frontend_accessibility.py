"""Discover frontend accessibility and usability evidence without asserting outcomes."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

from codespyglass.analyzers.dependencies import Dependency, team_dependencies
from codespyglass.discovery import discover_files
from codespyglass.file_classification import not_graded_suffix, team_code_entries
from codespyglass.models import AnalyzerState, Evidence, Finding

ACCESSIBILITY_PACKAGES = {
    "axe-core": "axe-core",
    "@axe-core/react": "axe-core React integration",
    "@axe-core/playwright": "axe-core Playwright integration",
    "axe-playwright": "axe Playwright integration",
    "jest-axe": "jest-axe",
    "vitest-axe": "vitest-axe",
    "cypress-axe": "cypress-axe",
    "eslint-plugin-jsx-a11y": "jsx-a11y lint rules",
    "pa11y": "Pa11y",
    "pa11y-ci": "Pa11y CI",
    "django-axe": "django-axe",
    "axe-selenium-python": "axe Selenium integration",
    "pytest-axe": "pytest axe integration",
}

ACCESSIBILITY_CONFIG_NAMES = {
    ".pa11yci",
    ".pa11yci.json",
    ".pa11yci.js",
    "pa11y.config.js",
    "pa11y.config.cjs",
    "pa11y.config.mjs",
    "pa11y.config.json",
    "axe.config.js",
    "axe.config.cjs",
    "axe.config.ts",
}

ACCESSIBILITY_MARKERS = {"a11y", "accessibility"}
TEST_PARTS = {"test", "tests", "spec", "specs", "__tests__"}
USABILITY_MARKERS = (
    "usability",
    "user-research",
    "user_research",
    "user-testing",
    "user_testing",
    "ux-research",
    "ux_research",
    "task-script",
    "task_script",
    "task-scenario",
    "task_scenario",
    "interview-guide",
    "interview_guide",
    "interview",
    "survey",
    "moderated-test",
    "moderated_test",
    "unmoderated-test",
    "unmoderated_test",
    "task-analysis",
    "task_analysis",
    "journey-map",
    "journey_map",
    "research-brief",
    "research_brief",
    "research-plan",
    "research_plan",
    "study-plan",
    "study_plan",
    "participant-screener",
    "participant_screener",
)
FRONTEND_SUFFIXES = {".html", ".jsx", ".tsx", ".vue", ".svelte", ".astro"}
STATIC_HTML_SUFFIXES = {".html", ".htm"}
ACCESSIBILITY_TEST_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".py"}
MAX_HTML_BYTES = 10 * 1024 * 1024
MAX_ACCESSIBILITY_TEST_BYTES = 512 * 1024
MAX_ACCESSIBILITY_TEST_FILES = 1000
MAX_ACCESSIBILITY_TEST_SCAN_BYTES = 25 * 1024 * 1024
MAX_UNAVAILABLE_TEST_PATHS = 100
MAX_CI_CONFIG_BYTES = 1024 * 1024
MAX_CI_CONFIG_FILES = 500
MAX_CI_CONFIG_SCAN_BYTES = 10 * 1024 * 1024
TEST_FILENAME_MARKER = re.compile(r"(?:^|[._-])(?:test|spec)(?:[._-]|$)", re.IGNORECASE)
CI_PATH_MARKERS = (
    ".github/workflows/",
    ".github/actions/",
    ".gitlab-ci",
    ".circleci/",
    ".azure/pipelines/",
    ".buildkite/",
    ".teamcity/",
)
CI_CONFIG_NAMES = {
    "jenkinsfile",
    ".gitlab-ci.yml",
    ".gitlab-ci.yaml",
    "azure-pipelines.yml",
    "azure-pipelines.yaml",
}
CI_CONFIG_SUFFIXES = {".yml", ".yaml", ".sh", ".bash", ".ps1", ".json", ".js", ".ts", ".kt"}
ACCESSIBILITY_TEST_CALLS = (
    (re.compile(r"\baxe\s*\.\s*run\s*\("), "axe.run"),
    (re.compile(r"\bcheckA11y\s*\("), "checkA11y"),
    (re.compile(r"\binjectAxe\s*\("), "injectAxe"),
    (re.compile(r"\btoHaveNoViolations\b"), "toHaveNoViolations"),
    (re.compile(r"\bnew\s+AxeBuilder\b"), "AxeBuilder"),
    (re.compile(r"\bconfigureAxe\s*\("), "configureAxe"),
    (re.compile(r"\bpa11y\s*\("), "pa11y"),
)
CI_ACCESSIBILITY_COMMANDS = (
    (
        re.compile(
            r"^\s*(?:-\s*)?(?:run:\s*)?(?:(?:corepack\s+)?"
            r"(?:npx(?:\s+--[^\s]+)*|npm\s+exec(?:\s+--[^\s]+)*|"
            r"pnpm\s+exec(?:\s+--[^\s]+)*|yarn\s+dlx(?:\s+--[^\s]+)*|"
            r"bunx(?:\s+--[^\s]+)*)\s+)?(?:pa11y(?:-ci)?|@axe-core/cli)(?:\s|$)",
            re.IGNORECASE,
        ),
        "axe/Pa11y CLI command",
    ),
    (
        re.compile(
            r"^\s*(?:-\s*)?(?:run:\s*)?(?:corepack\s+)?(?:npm|pnpm|yarn|bun)\s+"
            r"(?:(?:--filter\s+\S+\s+)?run\s+|workspace\s+\S+\s+(?:run\s+)?|run\s+)?"
            r"[^\s;&|]*(?:a11y|accessibility|pa11y|axe)[^\s;&|]*(?:\s|$)",
            re.IGNORECASE,
        ),
        "package script name indicates accessibility checks",
    ),
    (
        re.compile(
            r"^\s*(?:-\s*)?(?:run:\s*)?(?:make|just)\s+"
            r"[^\s;&|]*(?:a11y|accessibility|pa11y|axe)[^\s;&|]*(?:\s|$)",
            re.IGNORECASE,
        ),
        "build target name indicates accessibility checks",
    ),
    (
        re.compile(
            r"^\s*(?:-\s*)?(?:run:\s*)?(?:node|python3?|pwsh)\s+"
            r"(?:[^\s;&|]*/)*[^\s;&|]*(?:a11y|accessibility|pa11y|axe)[^\s;&|]*(?:\s|$)",
            re.IGNORECASE,
        ),
        "script filename indicates accessibility checks",
    ),
    (
        re.compile(
            r"^\s*(?:-\s*)?uses:\s*[^\s#]*(?:a11y|accessibility|pa11y|axe)[^\s#]*",
            re.IGNORECASE,
        ),
        "accessibility-named action or reusable workflow reference",
    ),
)


class _ImageAlternativeParser(HTMLParser):
    """Find static image and native form-control naming candidates."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.missing_alternatives: list[int] = []
        self.missing_control_names: list[tuple[int, str]] = []
        self.missing_image_link_names: list[int] = []
        self._label_depth = 0
        self._label_targets: set[str] = set()
        self._controls: list[tuple[int, str, str | None, bool, dict[str, str | None]]] = []
        self._anchors: list[dict[str, int | bool]] = []

    def _inspect(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.casefold()
        attributes = {name.casefold(): value for name, value in attrs}
        if tag == "a":
            self._anchors.append(
                {
                    "line": self.getpos()[0],
                    "named": any(
                        bool(attributes.get(name))
                        for name in ("aria-label", "aria-labelledby", "title")
                    ),
                    "text": False,
                    "image": False,
                    "image_named": False,
                }
            )
        if tag == "img":
            for anchor in self._anchors:
                anchor["image"] = True
                if any(
                    bool(attributes.get(name))
                    for name in ("alt", "aria-label", "aria-labelledby", "title")
                ):
                    anchor["image_named"] = True
            role = (attributes.get("role") or "").casefold()
            if (
                role not in {"presentation", "none"}
                and (attributes.get("aria-hidden") or "").casefold() != "true"
                and not {"alt", "aria-label", "aria-labelledby", "title"}.intersection(attributes)
            ):
                self.missing_alternatives.append(self.getpos()[0])
        if tag == "label":
            target = attributes.get("for")
            if target:
                self._label_targets.add(target)
            self._label_depth += 1
        control_type = (attributes.get("type") or "text").casefold() if tag == "input" else None
        if (tag in {"select", "textarea"} or tag == "input") and control_type not in {
            "hidden",
            "button",
            "submit",
            "reset",
        }:
            self._controls.append(
                (self.getpos()[0], tag, control_type, self._label_depth > 0, attributes)
            )

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._inspect(tag, attrs)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._inspect(tag, attrs)
        if tag.casefold() == "a":
            self._finish_anchor()
        if tag.casefold() == "label" and self._label_depth:
            self._label_depth -= 1

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() == "a":
            self._finish_anchor()
        if tag.casefold() == "label" and self._label_depth:
            self._label_depth -= 1

    def handle_data(self, data: str) -> None:
        if data.strip():
            for anchor in self._anchors:
                anchor["text"] = True

    def _finish_anchor(self) -> None:
        if not self._anchors:
            return
        anchor = self._anchors.pop()
        if (
            anchor["image"]
            and not anchor["text"]
            and not anchor["image_named"]
            and not anchor["named"]
        ):
            self.missing_image_link_names.append(int(anchor["line"]))

    def finish(self) -> None:
        """Resolve explicit label targets after all controls and labels are known."""
        for line, tag, control_type, wrapped, attributes in self._controls:
            has_name_attribute = bool(
                {"aria-label", "aria-labelledby", "title"}.intersection(attributes)
            )
            has_label = wrapped or bool(attributes.get("id") in self._label_targets)
            if tag == "input" and control_type == "image":
                has_name_attribute = has_name_attribute or bool(attributes.get("alt"))
            if not has_name_attribute and not has_label:
                control = f"input type={control_type}" if tag == "input" else tag
                self.missing_control_names.append((line, control))


def _is_test_file(relative_path: str) -> bool:
    parts = Path(relative_path.casefold()).parts
    return bool(
        TEST_PARTS.intersection(parts) or TEST_FILENAME_MARKER.search(Path(relative_path).stem)
    )


def _accessibility_test_calls(path: str, source: str) -> list[Evidence]:
    found: list[Evidence] = []
    for line_number, line in enumerate(source.splitlines(), start=1):
        for pattern, api_name in ACCESSIBILITY_TEST_CALLS:
            if pattern.search(line):
                found.append(
                    Evidence(
                        kind="accessibility_test_call_candidate",
                        path=path,
                        detail=f"line {line_number}: {api_name} pattern",
                    )
                )
    return found


def _is_ci_config(relative_path: str) -> bool:
    normalized = relative_path.casefold()
    filename = Path(normalized).name
    return (
        filename in CI_CONFIG_NAMES
        or any(marker in normalized for marker in CI_PATH_MARKERS)
        and Path(filename).suffix in CI_CONFIG_SUFFIXES
    )


def _ci_accessibility_commands(path: str, source: str) -> list[Evidence]:
    found: list[Evidence] = []
    for line_number, line in enumerate(source.splitlines(), start=1):
        for pattern, command_label in CI_ACCESSIBILITY_COMMANDS:
            if pattern.search(line):
                found.append(
                    Evidence(
                        kind="accessibility_ci_command_candidate",
                        path=path,
                        detail=f"line {line_number}: {command_label}",
                    )
                )
    return found


def analyze_frontend_accessibility(
    root: Path,
    dependencies: list[Dependency],
    excludes: tuple[str, ...] = (),
    exclude_paths: tuple[Path, ...] = (),
) -> tuple[list[Finding], AnalyzerState, str]:
    dependencies, dependencies_left_out = team_dependencies(dependencies)
    accessibility: list[Evidence] = []
    usability: list[Evidence] = []
    source_issues: list[Evidence] = []
    form_control_issues: list[Evidence] = []
    image_link_issues: list[Evidence] = []
    test_calls: list[Evidence] = []
    ci_commands: list[Evidence] = []
    unparsed_html: list[str] = []
    unavailable_test_paths: list[str] = []
    unavailable_test_count = 0
    unavailable_ci_paths: list[str] = []
    unavailable_ci_count = 0
    frontend_source_count = 0
    parsed_html_count = 0
    scanned_test_count = 0
    scanned_test_bytes = 0
    scanned_ci_count = 0
    scanned_ci_bytes = 0

    def mark_test_unavailable(path: str) -> None:
        nonlocal unavailable_test_count
        unavailable_test_count += 1
        if len(unavailable_test_paths) < MAX_UNAVAILABLE_TEST_PATHS:
            unavailable_test_paths.append(path)

    def mark_ci_unavailable(path: str) -> None:
        nonlocal unavailable_ci_count
        unavailable_ci_count += 1
        if len(unavailable_ci_paths) < MAX_UNAVAILABLE_TEST_PATHS:
            unavailable_ci_paths.append(path)

    for dependency in dependencies:
        package = dependency.name.casefold()
        tool = ACCESSIBILITY_PACKAGES.get(package)
        if tool:
            accessibility.append(
                Evidence(
                    kind="accessibility_tool_dependency",
                    path=dependency.source_path,
                    detail=f"declared package: {dependency.name}; related tool: {tool}",
                )
            )

    # Generated and vendored files are not the team's code; they are counted, not graded.
    team_files, files_left_out = team_code_entries(
        discover_files(root, excludes=excludes, include_hidden=True, exclude_paths=exclude_paths)
    )
    for entry in team_files:
        relative = entry.relative_path.casefold()
        parts = Path(relative).parts
        filename = Path(relative).name
        suffix = Path(filename).suffix
        if suffix in FRONTEND_SUFFIXES or suffix == ".htm":
            frontend_source_count += 1
        if suffix in STATIC_HTML_SUFFIXES:
            try:
                if entry.path.stat().st_size > MAX_HTML_BYTES:
                    raise OSError("HTML source exceeds analyzer size limit")
                html_source = entry.path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                unparsed_html.append(entry.relative_path)
            else:
                parser = _ImageAlternativeParser()
                try:
                    parser.feed(html_source)
                    parser.close()
                    parser.finish()
                except (ValueError, AssertionError):
                    unparsed_html.append(entry.relative_path)
                else:
                    parsed_html_count += 1
                    source_issues.extend(
                        Evidence(
                            kind="html_img_text_alternative_candidate",
                            path=entry.relative_path,
                            detail=(
                                f"line {line}: static img element has no alt, aria-label, "
                                "aria-labelledby, or title attribute; review WCAG 2.2 SC 1.1.1 "
                                "(failure technique F65)"
                            ),
                        )
                        for line in parser.missing_alternatives
                    )
                    form_control_issues.extend(
                        Evidence(
                            kind="html_form_control_name_candidate",
                            path=entry.relative_path,
                            detail=(
                                f"line {line}: static {control} has no recognized label/name "
                                "association; review WCAG 2.2 SC 4.1.2 (failure technique F68)"
                            ),
                        )
                        for line, control in parser.missing_control_names
                    )
                    image_link_issues.extend(
                        Evidence(
                            kind="html_image_only_link_name_candidate",
                            path=entry.relative_path,
                            detail=(
                                f"line {line}: static image-only link has no recognized name; "
                                "review WCAG 2.2 SC 2.4.4 / 4.1.2 (failure technique F89)"
                            ),
                        )
                        for line in parser.missing_image_link_names
                    )
        if suffix in ACCESSIBILITY_TEST_SUFFIXES and _is_test_file(entry.relative_path):
            try:
                source_bytes = entry.path.stat().st_size
            except OSError:
                mark_test_unavailable(entry.relative_path)
            else:
                if (
                    source_bytes > MAX_ACCESSIBILITY_TEST_BYTES
                    or scanned_test_count >= MAX_ACCESSIBILITY_TEST_FILES
                    or scanned_test_bytes + source_bytes > MAX_ACCESSIBILITY_TEST_SCAN_BYTES
                ):
                    mark_test_unavailable(entry.relative_path)
                else:
                    try:
                        test_source = entry.path.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        mark_test_unavailable(entry.relative_path)
                    else:
                        scanned_test_count += 1
                        scanned_test_bytes += source_bytes
                        test_calls.extend(
                            _accessibility_test_calls(entry.relative_path, test_source)
                        )
        if _is_ci_config(entry.relative_path):
            try:
                config_bytes = entry.path.stat().st_size
            except OSError:
                mark_ci_unavailable(entry.relative_path)
            else:
                if (
                    config_bytes > MAX_CI_CONFIG_BYTES
                    or scanned_ci_count >= MAX_CI_CONFIG_FILES
                    or scanned_ci_bytes + config_bytes > MAX_CI_CONFIG_SCAN_BYTES
                ):
                    mark_ci_unavailable(entry.relative_path)
                else:
                    try:
                        config_source = entry.path.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        mark_ci_unavailable(entry.relative_path)
                    else:
                        scanned_ci_count += 1
                        scanned_ci_bytes += config_bytes
                        ci_commands.extend(
                            _ci_accessibility_commands(entry.relative_path, config_source)
                        )
        if filename in ACCESSIBILITY_CONFIG_NAMES:
            accessibility.append(
                Evidence(
                    kind="accessibility_configuration_artifact",
                    path=entry.relative_path,
                    detail="known accessibility tool configuration filename",
                )
            )
        markers = ACCESSIBILITY_MARKERS.intersection(parts)
        if markers:
            kind = (
                "accessibility_test_artifact_candidate"
                if TEST_PARTS.intersection(parts)
                else "accessibility_named_artifact_candidate"
            )
            accessibility.append(
                Evidence(
                    kind=kind,
                    path=entry.relative_path,
                    detail=f"path component: {', '.join(sorted(markers))}",
                )
            )
        if any(marker in relative for marker in USABILITY_MARKERS):
            usability.append(
                Evidence(
                    kind="usability_research_artifact_candidate",
                    path=entry.relative_path,
                    detail="filename or path uses an explicit usability/research/interview/survey/task marker",
                )
            )

    findings: list[Finding] = []
    if accessibility:
        findings.append(
            Finding(
                id="FRONTEND-ACCESSIBILITY-EVIDENCE-001",
                category="frontend_accessibility",
                title="Frontend accessibility tooling or artifact evidence detected",
                summary=f"Detected {len(accessibility)} accessibility-related dependency, configuration, or named-path evidence item(s) across {frontend_source_count} inventoried frontend source file(s).",
                evidence=accessibility,
                limitations=[
                    "Dependencies and filenames do not establish that checks are configured, executed, passing, or representative of the product.",
                    "No rendered DOM, accessibility tree, contrast, keyboard flow, focus order, or assistive-technology behavior is evaluated by this repository analyzer.",
                    "Only narrow static HTML image and native form-control naming candidates are implemented; absence of a finding is unknown, not evidence of accessibility or WCAG conformance.",
                ],
            )
        )
    if source_issues:
        findings.append(
            Finding(
                id="FRONTEND-ACCESSIBILITY-HTML-IMG-ALT-001",
                category="frontend_accessibility",
                title="Static HTML image may lack a text alternative",
                summary=f"Detected {len(source_issues)} static img element(s) with no recognized text-alternative attribute in {parsed_html_count} parsed HTML file(s).",
                evidence=source_issues,
                limitations=[
                    "This is a source-level review candidate based on WCAG 2.2 Success Criterion 1.1.1 and W3C failure technique F65, not a conformance determination.",
                    "The check covers static .html/.htm files only; it does not evaluate JSX, templates, generated DOM, referenced aria-labelledby targets, or whether provided text is equivalent and useful.",
                    "Explicit presentational/hidden roles are skipped but their correctness is not evaluated; title and ARIA attribute presence are not validated for accessibility support or quality.",
                ],
            )
        )
    if form_control_issues:
        findings.append(
            Finding(
                id="FRONTEND-ACCESSIBILITY-HTML-FORM-NAME-001",
                category="frontend_accessibility",
                title="Static HTML form control may lack a programmatic name",
                summary=f"Detected {len(form_control_issues)} native form control(s) without a recognized label/name clue in {parsed_html_count} parsed HTML file(s).",
                evidence=form_control_issues,
                limitations=[
                    "This is a source-level review candidate against WCAG 2.2 Success Criterion 4.1.2 and W3C failure technique F68, not a conformance determination.",
                    "Static .html/.htm only. The check recognizes wrapping labels, label-for/id matches, aria-label, aria-labelledby, title, and image-input alt presence; it does not resolve ARIA references, assess text quality or visible-label requirements (WCAG 2.2 SC 3.3.2), or inspect rendered/dynamic markup.",
                    "Custom controls, button text, script-generated names, fieldset/group context, and other naming mechanisms are not evaluated. A placeholder alone is not treated as a persistent control name.",
                ],
            )
        )
    if image_link_issues:
        findings.append(
            Finding(
                id="FRONTEND-ACCESSIBILITY-HTML-IMAGE-LINK-NAME-001",
                category="frontend_accessibility",
                title="Static image-only link may lack an accessible name",
                summary=f"Detected {len(image_link_issues)} static image-only link(s) without a recognized name in {parsed_html_count} parsed HTML file(s).",
                evidence=image_link_issues,
                limitations=[
                    "This is a source-level candidate against WCAG 2.2 Success Criteria 2.4.4 and 4.1.2 and W3C failure technique F89, not a conformance determination.",
                    "Static .html/.htm only. The check recognizes non-empty image alt/name attributes and link aria-label, aria-labelledby, or title presence; it does not resolve ARIA references or determine the rendered accessible name.",
                    "SVG-only links, CSS-generated content, descendant naming mechanisms, and dynamic markup are not evaluated. A separate image alternative candidate may also be reported for the same markup.",
                ],
            )
        )
    if test_calls:
        findings.append(
            Finding(
                id="FRONTEND-ACCESSIBILITY-TEST-CALLS-001",
                category="frontend_accessibility",
                title="Accessibility test-call patterns detected",
                summary=f"Detected {len(test_calls)} axe/Pa11y call-pattern candidate(s) in {scanned_test_count} inspected test file(s).",
                evidence=test_calls,
                limitations=[
                    "Call patterns in test files do not establish that tests are invoked by CI, pass, cover relevant pages/components, or use representative states.",
                    "Matching is line-based and may match comments/strings or miss aliases, wrappers, multiline calls, other APIs, and unsupported test languages.",
                ],
            )
        )
    if ci_commands:
        findings.append(
            Finding(
                id="FRONTEND-ACCESSIBILITY-CI-COMMANDS-001",
                category="frontend_accessibility",
                title="Accessibility command candidates detected in CI configuration",
                summary=f"Detected {len(ci_commands)} explicit accessibility command/script-name candidate(s) in {scanned_ci_count} inspected CI configuration file(s).",
                evidence=ci_commands,
                limitations=[
                    "A command in a CI configuration does not prove that the workflow is enabled, triggered, successful, required, or comprehensive.",
                    "Detection is line-pattern based; aliases, reusable workflows, indirect scripts, and multiline command forms may be missed. Command arguments and configuration values are not included in evidence.",
                ],
            )
        )
    if usability:
        findings.append(
            Finding(
                id="FRONTEND-USABILITY-EVIDENCE-001",
                category="frontend_usability",
                title="Usability research artifact candidates detected",
                summary=f"Detected {len(usability)} file(s) or paths with explicit usability, research, interview, survey, moderated-test, task, or journey-map naming clues.",
                evidence=usability,
                limitations=[
                    "Naming clues do not establish that a study was conducted, used representative participants, or produced positive task outcomes.",
                    "This scan does not assess the product interface, user satisfaction, comprehension, or task success.",
                ],
            )
        )
    if unparsed_html:
        findings.append(
            Finding(
                id="FRONTEND-ACCESSIBILITY-HTML-PARTIAL-001",
                category="frontend_accessibility",
                title="Some HTML files could not be checked for accessibility source clues",
                summary=f"{len(unparsed_html)} HTML source file(s) were unreadable, oversized, or malformed for the static check.",
                evidence=[
                    Evidence(kind="unparsed_source_file", path=path) for path in unparsed_html
                ],
                limitations=["Static HTML accessibility evidence is partial for the listed paths."],
            )
        )
    if unavailable_test_count:
        unavailable_evidence = [
            Evidence(kind="uninspected_test_file", path=path) for path in unavailable_test_paths
        ]
        if unavailable_test_count > len(unavailable_test_paths):
            unavailable_evidence.append(
                Evidence(
                    kind="uninspected_test_file_paths_omitted",
                    detail=f"{unavailable_test_count - len(unavailable_test_paths)} additional path(s) omitted for report size",
                )
            )
        findings.append(
            Finding(
                id="FRONTEND-ACCESSIBILITY-TESTS-PARTIAL-001",
                category="frontend_accessibility",
                title="Some accessibility test files were not inspected",
                summary=f"{unavailable_test_count} test file(s) exceeded a resource limit or could not be read.",
                evidence=unavailable_evidence,
                limitations=[
                    f"Test-call evidence coverage is partial; each file is limited to 512 KiB and the scan to 1,000 files / 25 MiB. At most {MAX_UNAVAILABLE_TEST_PATHS} unavailable paths are listed."
                ],
            )
        )
    if unavailable_ci_count:
        unavailable_ci_evidence = [
            Evidence(kind="uninspected_ci_config", path=path) for path in unavailable_ci_paths
        ]
        if unavailable_ci_count > len(unavailable_ci_paths):
            unavailable_ci_evidence.append(
                Evidence(
                    kind="uninspected_ci_config_paths_omitted",
                    detail=f"{unavailable_ci_count - len(unavailable_ci_paths)} additional path(s) omitted for report size",
                )
            )
        findings.append(
            Finding(
                id="FRONTEND-ACCESSIBILITY-CI-PARTIAL-001",
                category="frontend_accessibility",
                title="Some CI configuration files were not inspected",
                summary=f"{unavailable_ci_count} CI configuration file(s) exceeded a resource limit or could not be read.",
                evidence=unavailable_ci_evidence,
                limitations=[
                    f"CI command evidence coverage is partial; each file is limited to 1 MiB and the scan to 500 files / 10 MiB. At most {MAX_UNAVAILABLE_TEST_PATHS} unavailable paths are listed."
                ],
            )
        )
    state: AnalyzerState = (
        "partial"
        if unparsed_html or unavailable_test_count or unavailable_ci_count
        else "completed"
    )
    return (
        findings,
        state,
        (
            f"Inspected {len(dependencies)} dependency record(s) and repository artifact names; "
            f"found {frontend_source_count} frontend source file(s), parsed {parsed_html_count} "
            f"static HTML file(s) for accessibility source clues, {len(accessibility)} "
            f"accessibility evidence item(s), {len(source_issues) + len(form_control_issues) + len(image_link_issues)} source issue candidate(s), "
            f"{len(test_calls)} accessibility test-call candidate(s) across {scanned_test_count} "
            f"inspected test file(s), {len(ci_commands)} accessibility CI command candidate(s) "
            f"across {scanned_ci_count} inspected CI file(s), {len(usability)} usability artifact candidate(s), "
            f"{len(unparsed_html)} unavailable HTML file(s), and {unavailable_test_count} "
            f"uninspected test file(s), plus {unavailable_ci_count} uninspected CI file(s)."
        )
        + not_graded_suffix(
            (files_left_out, "file(s)"), (dependencies_left_out, "dependency record(s)")
        ),
    )
