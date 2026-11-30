"""Local scan orchestration and artifact writing."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar, cast

from codescan.analyzers.application_layers import LayerClassification, classify_application_layers
from codescan.analyzers.complexity import analyze_python_complexity
from codescan.analyzers.data_layer import analyze_data_layer
from codescan.analyzers.dependencies import (
    Dependency,
    discover_dependencies,
    is_supported_manifest,
)
from codescan.analyzers.developer_activity import analyze_developer_activity
from codescan.analyzers.frontend_accessibility import analyze_frontend_accessibility
from codescan.analyzers.git_history import analyze_git_history
from codescan.analyzers.inventory import FileInventory, inventory_file
from codescan.analyzers.license_files import analyze_license_files
from codescan.analyzers.observability import analyze_observability_standards
from codescan.analyzers.osv_scanner import Mode, OsvScanResult, run_osv_scanner
from codescan.analyzers.package_licenses import (
    DeclaredPackageLicense,
    discover_declared_package_licenses,
)
from codescan.analyzers.process_artifacts import analyze_process_artifacts
from codescan.analyzers.repository import analyze_repository
from codescan.analyzers.security import analyze_python_security
from codescan.analyzers.tests_docs import analyze_tests_docs
from codescan.assessments import build_metric_assessments
from codescan.discovery import IGNORED_DIRECTORIES, discover_files
from codescan.identity_crypto import encrypt_identity_map
from codescan.identity_mapping import IdentityMapping
from codescan.languages.runner import (
    SourceAnalysis,
    analyze_language_bundle,
    analyzer_statuses,
)
from codescan.models import AnalyzerState, AnalyzerStatus, Evidence, Finding, ScanScope
from codescan.priorities import build_priority_assessments
from codescan.renderers.csv import render_inventory_csv
from codescan.renderers.html import render_html_report
from codescan.renderers.json import render_results
from codescan.renderers.markdown import render_report
from codescan.report_context import build_report_context
from codescan.repository_activity import ActivityMode, collect_repository_activity
from codescan.subprojects import SubprojectDiscovery, discover_subprojects

OUTPUT_FILES = (
    "report.html",
    "report.md",
    "files.csv",
    "results.json",
    "developer-identities.enc.json",
)
T = TypeVar("T")


def _run_isolated(
    name: str, analyzer: Callable[[], T], fallback: T
) -> tuple[T, AnalyzerStatus | None, Finding | None]:
    try:
        return analyzer(), None, None
    except Exception as exc:  # noqa: BLE001 - isolate unexpected analyzer failures by design
        message = f"Analyzer failed ({type(exc).__name__}); remaining analyzers continued."
        safe_name = "".join(character if character.isalnum() else "_" for character in name.upper())
        status = AnalyzerStatus(name=name, status="failed", message=message)
        finding = Finding(
            id=f"ANALYZER-FAILED-{safe_name}",
            category="analyzer_status",
            title=f"{name.replace('_', ' ').title()} analyzer failed",
            summary=message,
            evidence=[Evidence(kind="analyzer_error", detail=type(exc).__name__)],
            limitations=["Other analyzer results may still be available in this scan."],
        )
        return fallback, status, finding


def _stage_text(destination: Path, content: str, sensitive: bool = False) -> Path:
    mode = 0o600 if sensitive else 0o666
    temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
    descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
    open_descriptor: int | None = descriptor
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            open_descriptor = None
            stream.write(content)
        return temporary
    except BaseException:
        if open_descriptor is not None:
            os.close(open_descriptor)
        temporary.unlink(missing_ok=True)
        raise


def _atomic_write_artifacts(artifacts: dict[Path, tuple[str, bool]]) -> None:
    staged: list[tuple[Path, Path]] = []
    try:
        for destination, (content, sensitive) in artifacts.items():
            staged.append((destination, _stage_text(destination, content, sensitive)))
        for destination, temporary in staged:
            os.replace(temporary, destination)
    finally:
        for _, temporary in staged:
            temporary.unlink(missing_ok=True)


def collect_inventory(
    root: Path,
    excludes: tuple[str, ...] = (),
    include_hidden: bool = False,
    exclude_paths: tuple[Path, ...] = (),
) -> tuple[list[FileInventory], list[str]]:
    files = discover_files(
        root,
        excludes=excludes,
        include_hidden=include_hidden,
        exclude_paths=exclude_paths,
    )
    inventory: list[FileInventory] = []
    unreadable: list[str] = []
    resolved_root = root.resolve()
    for discovered in files:
        try:
            inventory.append(inventory_file(discovered.path, resolved_root))
        except OSError:
            unreadable.append(discovered.relative_path)
    return inventory, unreadable


def write_scan(
    root: Path,
    output: Path,
    excludes: tuple[str, ...] = (),
    include_hidden: bool = False,
    force: bool = False,
    identity_seed: str | None = None,
    vulnerability_mode: Mode | None = "online",
    osv_scanner: str = "osv-scanner",
    include_package_licenses: bool = True,
    git_since: str | None = None,
    git_until: str | None = None,
    identity_mapping: IdentityMapping | None = None,
    identity_mapping_path: Path | None = None,
    analysis_profile: str = "full",
    sql_dialect: str | None = None,
    sql_dialect_overrides: tuple[tuple[str, str], ...] = (),
    c_header_language: str | None = None,
    report_layout: str = "overall",
    activity_view: str = "separate",
    subproject_discovery: SubprojectDiscovery | None = None,
    _report_label: str | None = None,
    _collection_dispatch: bool = True,
    _collection_exclude_paths: tuple[Path, ...] = (),
    _subproject_reports: tuple[dict[str, Any], ...] = (),
) -> None:
    root = root.resolve(strict=True)
    if report_layout not in {"overall", "subprojects", "both"}:
        raise ValueError("report_layout must be overall, subprojects, or both")
    if activity_view not in {"separate", "aggregate"}:
        raise ValueError("activity_view must be separate or aggregate")
    if report_layout != "overall" and _collection_dispatch:
        from codescan.scan_collection import write_scan_collection

        discovery = subproject_discovery or discover_subprojects(
            root,
            excludes=excludes,
            include_hidden=include_hidden,
            exclude_paths=(output.resolve(), *_collection_exclude_paths),
        )
        write_scan_collection(
            root,
            output,
            discovery=discovery,
            report_layout=report_layout,
            activity_view=activity_view,
            scan=write_scan,
            scan_kwargs={
                "excludes": excludes,
                "include_hidden": include_hidden,
                "force": force,
                "identity_seed": identity_seed,
                "vulnerability_mode": vulnerability_mode,
                "osv_scanner": osv_scanner,
                "include_package_licenses": include_package_licenses,
                "git_since": git_since,
                "git_until": git_until,
                "identity_mapping": identity_mapping,
                "identity_mapping_path": identity_mapping_path,
                "analysis_profile": analysis_profile,
                "sql_dialect": sql_dialect,
                "sql_dialect_overrides": sql_dialect_overrides,
                "c_header_language": c_header_language,
            },
        )
        return
    started_at = datetime.now(UTC)
    output.mkdir(parents=True, exist_ok=True)
    output = output.resolve(strict=True)
    existing = [name for name in OUTPUT_FILES if (output / name).exists()]
    if existing and not force:
        raise FileExistsError(
            f"output already contains CodeScan artifacts: {', '.join(existing)} (use --force)"
        )
    excluded_output_paths: tuple[Path, ...] = ()
    output_scope_paths: tuple[str, ...] = ()
    identity_mapping_file_excluded = False
    try:
        output.relative_to(root)
    except ValueError:
        pass
    else:
        excluded_output_paths = (
            tuple(output / name for name in OUTPUT_FILES) if output == root else (output,)
        )
        output_scope_paths = (
            OUTPUT_FILES if output == root else (output.relative_to(root).as_posix(),)
        )
    excluded_scan_paths = [*excluded_output_paths, *_collection_exclude_paths]
    if identity_mapping_path is not None:
        resolved_mapping_path = identity_mapping_path.resolve(strict=True)
        try:
            resolved_mapping_path.relative_to(root)
        except ValueError:
            pass
        else:
            excluded_scan_paths.append(resolved_mapping_path)
            identity_mapping_file_excluded = True
    analyzer_excluded_paths = tuple(excluded_scan_paths)
    discovered_projects = subproject_discovery or discover_subprojects(
        root,
        excludes=excludes,
        include_hidden=include_hidden,
        exclude_paths=analyzer_excluded_paths,
    )
    repo_paths = [
        project.path for project in discovered_projects.projects if project.is_git_repository
    ]
    if discovered_projects.root_is_git:
        repo_paths.insert(0, ".")
    nested_activity = collect_repository_activity(
        root,
        repo_paths,
        since=git_since,
        until=git_until,
        mode=cast(ActivityMode, activity_view),
    )
    repository_activity = asdict(nested_activity)
    inventory_result, inventory_error, inventory_failure = _run_isolated(
        "inventory",
        lambda: collect_inventory(
            root,
            excludes=excludes,
            include_hidden=include_hidden,
            exclude_paths=analyzer_excluded_paths,
        ),
        cast(tuple[list[FileInventory], list[str]], ([], [])),
    )
    items, unreadable_files = inventory_result
    language_bundle, language_error, language_failure = _run_isolated(
        "language_packs",
        lambda: analyze_language_bundle(
            root,
            items,
            sql_dialect=sql_dialect,
            sql_dialect_overrides=sql_dialect_overrides,
            c_header_language=c_header_language,
        ),
        cast(tuple[list[SourceAnalysis], list[Finding]], ([], [])),
    )
    language_results, language_findings = language_bundle
    application_layers, layer_error, layer_failure = _run_isolated(
        "application_layer_context",
        lambda: classify_application_layers(items),
        cast(
            tuple[list[LayerClassification], AnalyzerState, str],
            ([], "failed", "Analyzer failed."),
        ),
    )
    layer_classifications, layer_status, layer_message = application_layers
    inventory_findings: list[Finding] = []
    if unreadable_files:
        inventory_findings.append(
            Finding(
                id="INVENTORY-UNREADABLE-001",
                category="inventory",
                title="Some discovered files could not be inventoried",
                summary=f"{len(unreadable_files)} file(s) could not be read and are omitted from the inventory.",
                evidence=[
                    Evidence(kind="unreadable_file", path=path, detail="file bytes unavailable")
                    for path in unreadable_files
                ],
                limitations=["File totals and LOC exclude the unreadable paths listed above."],
            )
        )
    root_label = _report_label or root.name or root.anchor
    repository_findings, repository_error, repository_failure = _run_isolated(
        "repository_hygiene",
        lambda: analyze_repository(root, excludes=excludes, exclude_paths=analyzer_excluded_paths),
        cast(list[Finding], []),
    )
    complexity_result, complexity_error, complexity_failure = _run_isolated(
        "complexity",
        lambda: analyze_python_complexity(
            root,
            excludes=excludes,
            exclude_paths=analyzer_excluded_paths,
            include_hidden=include_hidden,
        ),
        cast(tuple[list[Finding], AnalyzerState, str], ([], "failed", "Analyzer failed.")),
    )
    complexity_findings, complexity_status, complexity_message = complexity_result
    security_result, security_error, security_failure = _run_isolated(
        "source_security",
        lambda: analyze_python_security(
            root,
            excludes=excludes,
            exclude_paths=analyzer_excluded_paths,
            include_hidden=include_hidden,
        ),
        cast(tuple[list[Finding], AnalyzerState, str], ([], "failed", "Analyzer failed.")),
    )
    security_findings, security_status, security_message = security_result
    license_findings, license_error, license_failure = _run_isolated(
        "project_license_files",
        lambda: analyze_license_files(
            root, excludes=excludes, exclude_paths=analyzer_excluded_paths
        ),
        cast(list[Finding], []),
    )
    tests_docs_result, tests_docs_error, tests_docs_failure = _run_isolated(
        "tests_docs_discovery",
        lambda: analyze_tests_docs(root, excludes=excludes, exclude_paths=analyzer_excluded_paths),
        cast(tuple[list[Finding], AnalyzerState], ([], "failed")),
    )
    tests_docs_findings, tests_docs_status = tests_docs_result
    git_result, git_error, git_failure = _run_isolated(
        "git_history",
        lambda: (
            analyze_git_history(root, since=git_since, until=git_until)
            if discovered_projects.root_is_git
            else ([], "skipped")
        ),
        cast(tuple[list[Finding], AnalyzerState], ([], "partial")),
    )
    git_findings, git_status = git_result
    process_findings, process_error, process_failure = _run_isolated(
        "process_artifacts",
        lambda: analyze_process_artifacts(
            root, excludes=excludes, exclude_paths=analyzer_excluded_paths
        ),
        cast(list[Finding], []),
    )
    dependency_result, dependency_failure_status, dependency_failure = _run_isolated(
        "dependency_inventory",
        lambda: (
            cast(
                tuple[list[Dependency], list[str]],
                discover_dependencies(
                    root,
                    include_errors=True,
                    excludes=excludes,
                    exclude_paths=analyzer_excluded_paths,
                ),
            ),
            sum(
                is_supported_manifest(entry.path)
                for entry in discover_files(
                    root,
                    excludes=excludes,
                    include_hidden=True,
                    exclude_paths=analyzer_excluded_paths,
                )
            ),
        ),
        cast(tuple[tuple[list[Dependency], list[str]], int], (([], []), 0)),
    )
    (dependencies, dependency_errors), manifest_count = dependency_result
    if dependency_errors:
        process_findings.append(
            Finding(
                id="DEPENDENCY-PARSE-001",
                category="dependencies",
                title="Some dependency manifests could not be parsed",
                summary=f"{len(dependency_errors)} supported manifest(s) could not be parsed; review the analyzer status.",
                evidence=[
                    Evidence(kind="manifest_parse_error", detail=error.split(":", 1)[0])
                    for error in dependency_errors
                ],
                limitations=[
                    "No package manager was run; only static manifest parsing is performed."
                ],
            )
        )
    declared_license_result, declared_license_error, declared_license_failure = _run_isolated(
        "declared_package_licenses",
        lambda: discover_declared_package_licenses(
            root,
            excludes=excludes,
            exclude_paths=analyzer_excluded_paths,
        ),
        cast(tuple[list[DeclaredPackageLicense], list[str]], ([], [])),
    )
    declared_package_licenses, declared_license_errors = declared_license_result
    if declared_license_errors:
        process_findings.append(
            Finding(
                id="PACKAGE-LICENSE-PARSE-001",
                category="licensing",
                title="Some package license declarations could not be parsed",
                summary=f"{len(declared_license_errors)} supported manifest(s) could not be parsed for license declarations.",
                evidence=[
                    Evidence(kind="manifest_license_parse_error", path=error.split(":", 1)[0])
                    for error in declared_license_errors
                ],
                limitations=[
                    "Dependency and license parsing are independent; package inventory may still contain usable records."
                ],
            )
        )
    observability_result, observability_error, observability_failure = _run_isolated(
        "observability_standards",
        lambda: analyze_observability_standards(
            root,
            dependencies,
            excludes=excludes,
            exclude_paths=analyzer_excluded_paths,
        ),
        cast(tuple[list[Finding], AnalyzerState, str], ([], "failed", "Analyzer failed.")),
    )
    observability_findings, observability_status, observability_message = observability_result
    data_layer_result, data_layer_error, data_layer_failure = _run_isolated(
        "data_layer",
        lambda: analyze_data_layer(
            root,
            dependencies,
            excludes=excludes,
            exclude_paths=analyzer_excluded_paths,
        ),
        cast(tuple[list[Finding], AnalyzerState, str], ([], "failed", "Analyzer failed.")),
    )
    data_layer_findings, data_layer_status, data_layer_message = data_layer_result
    accessibility_result, accessibility_error, accessibility_failure = _run_isolated(
        "frontend_accessibility",
        lambda: analyze_frontend_accessibility(
            root,
            dependencies,
            excludes=excludes,
            exclude_paths=analyzer_excluded_paths,
        ),
        cast(tuple[list[Finding], AnalyzerState, str], ([], "failed", "Analyzer failed.")),
    )
    accessibility_findings, accessibility_status, accessibility_message = accessibility_result
    developer_findings: list[Finding] = []
    identity_map: dict[str, dict[str, str | int]] = {}
    if identity_seed is not None and discovered_projects.root_is_git:
        developer_result, developer_error, developer_failure = _run_isolated(
            "developer_activity",
            lambda: analyze_developer_activity(
                root,
                identity_seed,
                since=git_since,
                until=git_until,
                identity_mapping=identity_mapping,
            ),
            cast(
                tuple[list[Finding], dict[str, dict[str, str | int]], AnalyzerState],
                ([], {}, "partial"),
            ),
        )
        developer_findings, identity_map, developer_status = developer_result
    else:
        developer_status = "skipped"
        developer_error = developer_failure = None
    vulnerability_run = (
        _run_isolated(
            "vulnerability_lookup",
            lambda: run_osv_scanner(
                root,
                executable=osv_scanner,
                mode=vulnerability_mode,
                include_licenses=include_package_licenses,
                dependencies=dependencies,
            ),
            OsvScanResult("partial", vulnerability_mode, message="OSV analyzer failed."),
        )
        if vulnerability_mode is not None
        else (
            OsvScanResult("skipped", "offline", message="Vulnerability scanning was not enabled."),
            None,
            None,
        )
    )
    vulnerability_result, vulnerability_error, vulnerability_failure = vulnerability_run
    analyzer_failures = [
        failure
        for failure in (
            inventory_failure,
            language_failure,
            repository_failure,
            complexity_failure,
            license_failure,
            tests_docs_failure,
            git_failure,
            process_failure,
            developer_failure,
            dependency_failure,
            declared_license_failure,
            vulnerability_failure,
            security_failure,
            layer_failure,
            observability_failure,
            data_layer_failure,
            accessibility_failure,
        )
        if failure is not None
    ]
    findings = [
        *analyzer_failures,
        *inventory_findings,
        *language_findings,
        *repository_findings,
        *complexity_findings,
        *security_findings,
        *observability_findings,
        *data_layer_findings,
        *accessibility_findings,
        *license_findings,
        *tests_docs_findings,
        *git_findings,
        *process_findings,
        *developer_findings,
    ]
    if vulnerability_mode is None:
        vulnerability_message = "Vulnerability scanning was not enabled."
    elif vulnerability_result.message:
        vulnerability_message = vulnerability_result.message
    else:
        freshness_detail = (
            "cached database age is not exposed by OSV-Scanner; advisory freshness is unknown."
            if vulnerability_result.mode == "offline"
            else "advisory modified timestamps are included when supplied."
        )
        vulnerability_message = (
            f"OSV-Scanner {vulnerability_result.scanner_version or 'unknown'}; "
            f"mode={vulnerability_result.mode}; "
            f"{len(vulnerability_result.vulnerabilities)} vulnerability finding(s); "
            f"{freshness_detail}"
        )
    analyzers = [
        inventory_error
        or AnalyzerStatus(name="inventory", status="partial" if unreadable_files else "completed"),
        repository_error or AnalyzerStatus(name="repository_hygiene", status="completed"),
        license_error or AnalyzerStatus(name="project_license_files", status="completed"),
        tests_docs_error or AnalyzerStatus(name="tests_docs_discovery", status=tests_docs_status),
        git_error
        or AnalyzerStatus(
            name="git_history",
            status=git_status,
            message=(
                "The scan root is a collection; child repository activity is reported in repository_activity."
                if not discovered_projects.root_is_git and nested_activity.repositories
                else None
            ),
        ),
        process_error or AnalyzerStatus(name="process_artifacts", status="completed"),
        (
            AnalyzerStatus(
                name="developer_activity",
                status=developer_status,
                message=(
                    (
                        None
                        if discovered_projects.root_is_git
                        else "This scope has no Git root; parent repository identities were not inherited. Use repository-level reports for identity tracking."
                    )
                    if identity_seed is not None
                    else "Requires --encrypt-developer-identities."
                ),
            )
            if developer_error is None
            else developer_error
        ),
        complexity_error
        or AnalyzerStatus(
            name="complexity",
            status=complexity_status,
            message=complexity_message,
        ),
        layer_error
        or AnalyzerStatus(
            name="application_layer_context",
            status=layer_status,
            message=layer_message,
        ),
        security_error
        or AnalyzerStatus(
            name="source_security",
            status=security_status,
            message=security_message,
        ),
        observability_error
        or AnalyzerStatus(
            name="observability_standards",
            status=observability_status,
            message=observability_message,
        ),
        data_layer_error
        or AnalyzerStatus(
            name="data_layer",
            status=data_layer_status,
            message=data_layer_message,
        ),
        accessibility_error
        or AnalyzerStatus(
            name="frontend_accessibility",
            status=accessibility_status,
            message=accessibility_message,
        ),
        declared_license_error
        or AnalyzerStatus(
            name="declared_package_licenses",
            status="partial" if declared_license_errors else "completed",
            message=(
                f"{len(declared_package_licenses)} declaration(s); "
                f"{len(declared_license_errors)} parse error(s)."
                if declared_license_errors
                else f"{len(declared_package_licenses)} declaration(s) from supported manifests."
            ),
        ),
        dependency_failure_status
        or AnalyzerStatus(
            name="dependency_inventory",
            status=(
                "partial" if dependency_errors else ("completed" if manifest_count else "skipped")
            ),
            message=(
                f"{len(dependency_errors)} manifest parse error(s)."
                if dependency_errors
                else (None if manifest_count else "No supported dependency manifest detected.")
            ),
        ),
        vulnerability_error
        or AnalyzerStatus(
            name="vulnerability_lookup",
            status=(
                "partial"
                if vulnerability_mode == "offline" and vulnerability_result.status == "completed"
                else vulnerability_result.status
            ),
            message=vulnerability_message,
        ),
        AnalyzerStatus(
            name="package_license_lookup",
            status=(
                vulnerability_result.license_status
                or (
                    "partial"
                    if vulnerability_result.license_message
                    else vulnerability_result.status
                )
            )
            if include_package_licenses
            else "skipped",
            message=(
                vulnerability_result.license_message
                or vulnerability_result.message
                or f"{len(vulnerability_result.licenses)} record(s) from deps.dev via OSV-Scanner."
                if include_package_licenses
                else "Package-license lookup was omitted by the selected scan profile or flag."
            ),
        ),
    ]
    analyzers.extend(
        [
            AnalyzerStatus(
                "subproject_discovery",
                discovered_projects.status,
                f"{len(discovered_projects.projects)} nested project boundary/boundaries; "
                + "; ".join(discovered_projects.limitations),
            ),
            AnalyzerStatus(
                "repository_activity",
                nested_activity.status,
                f"{len(nested_activity.repositories)} repository record(s); presentation={activity_view}.",
            ),
        ]
    )
    scan_scope = ScanScope(
        analysis_profile=analysis_profile,
        include_hidden=include_hidden,
        exclude_patterns=excludes,
        default_ignored_directories=tuple(sorted(IGNORED_DIRECTORIES)),
        follow_symlinks=False,
        history_since=git_since,
        history_until=git_until,
        excluded_output_paths=output_scope_paths,
        identity_mapping_file_excluded=identity_mapping_file_excluded,
        sql_dialect=sql_dialect,
        sql_dialect_overrides=sql_dialect_overrides,
        c_header_language=c_header_language,
        report_layout=report_layout,
        activity_view=activity_view,
        subproject_boundaries=tuple(project.path for project in discovered_projects.projects),
    )
    finished_at = datetime.now(UTC)
    analyzers.extend(analyzer_statuses(language_results))
    if language_error is not None:
        analyzers.append(language_error)
    metric_assessments = build_metric_assessments(
        findings,
        analyzers,
        [item.advisory_id for item in vulnerability_result.vulnerabilities],
    )
    priority_assessments = build_priority_assessments(
        items=items,
        findings=findings,
        analyzers=analyzers,
        dependencies=dependencies,
        vulnerabilities=vulnerability_result.vulnerabilities,
        package_licenses=vulnerability_result.licenses,
        declared_package_licenses=declared_package_licenses,
        language_analysis=language_results,
    )
    project_structure = build_report_context(
        items,
        language_results,
        findings,
        analyzers,
        discovery=discovered_projects,
        root_label=root_label,
        repository_activity=repository_activity,
    )
    project_structure["report_layout"] = report_layout
    project_structure["subproject_reports"] = list(_subproject_reports)
    serialized_results = render_results(
        root_label,
        items,
        str(uuid.uuid4()),
        findings=findings,
        analyzers=analyzers,
        dependencies=dependencies,
        vulnerabilities=vulnerability_result.vulnerabilities,
        package_licenses=vulnerability_result.licenses,
        declared_package_licenses=declared_package_licenses,
        scope=scan_scope,
        started_at=started_at,
        finished_at=finished_at,
        application_layers=layer_classifications,
        metric_assessments=metric_assessments,
        language_analysis=language_results,
        priority_assessments=priority_assessments,
        project_structure=project_structure,
        repository_activity=repository_activity,
    )
    artifacts: dict[Path, tuple[str, bool]] = {
        output / "report.html": (
            render_html_report(
                root_label,
                items,
                findings=findings,
                dependencies=dependencies,
                vulnerabilities=vulnerability_result.vulnerabilities,
                analyzers=analyzers,
                package_licenses=vulnerability_result.licenses,
                declared_package_licenses=declared_package_licenses,
                scope=scan_scope,
                application_layers=layer_classifications,
                started_at=started_at,
                finished_at=finished_at,
                metric_assessments=metric_assessments,
                language_analysis=language_results,
                priority_assessments=priority_assessments,
                results_json=serialized_results,
                project_structure=project_structure,
                repository_activity=repository_activity,
            ),
            False,
        ),
        output / "report.md": (
            render_report(
                root_label,
                items,
                findings=findings,
                dependencies=dependencies,
                vulnerabilities=vulnerability_result.vulnerabilities,
                analyzers=analyzers,
                package_licenses=vulnerability_result.licenses,
                declared_package_licenses=declared_package_licenses,
                scope=scan_scope,
                application_layers=layer_classifications,
                language_analysis=language_results,
                priority_assessments=priority_assessments,
                project_structure=project_structure,
                repository_activity=repository_activity,
            ),
            False,
        ),
        output / "files.csv": (render_inventory_csv(items), False),
        output / "results.json": (serialized_results, False),
    }
    identity_path = output / "developer-identities.enc.json"
    if identity_seed is not None and identity_map:
        artifacts[identity_path] = (
            encrypt_identity_map(identity_map, identity_seed),
            True,
        )
    _atomic_write_artifacts(artifacts)
    if (identity_seed is None or not identity_map) and force and identity_path.exists():
        identity_path.unlink()
