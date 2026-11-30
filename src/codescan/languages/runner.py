"""Parse each in-scope file once and isolate pack failures with explicit coverage."""

from __future__ import annotations

import ast
import os
import stat
import sys
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import import_module, metadata
from pathlib import Path
from typing import cast

from codescan.analyzers.inventory import FileInventory
from codescan.languages.base import FunctionMetric, SecurityRule, SecuritySignal
from codescan.languages.registry import PACK_IDS, language_for_suffix, manifest
from codescan.languages.treesitter import parse_source
from codescan.models import AnalyzerState, AnalyzerStatus, Evidence, Finding

MAX_SOURCE_BYTES = 2 * 1024 * 1024
LIMITATIONS = (
    "Syntax-decision profile v1 counts branches, loops, handlers, conditional expressions, "
    "nondefault cases and short-circuit AND/OR; it is not a control-flow-graph metric. "
    "Nested callables are measured separately; comprehensions, guards, pattern alternatives, "
    "null coalescing and implicit/generated control flow are excluded. "
    "Security rule sets differ by language and candidate totals are not comparable risk scores."
)


@dataclass(frozen=True)
class SourceAnalysis:
    path: str
    language: str
    status: AnalyzerState
    parser: str
    parser_version: str
    functions: list[FunctionMetric] | None
    security: list[SecuritySignal] | None
    reason: str | None = None


def rules(language_id: str) -> tuple[SecurityRule, ...]:
    module = import_module(f"codescan.languages.{language_id}.security")
    return cast(tuple[SecurityRule, ...], module.RULES)


def analyze_source(
    language_id: str, source: bytes, suffix: str = "", path: str = ""
) -> SourceAnalysis:
    config = manifest(language_id)
    parser_name = config["parser"]["name"]
    parser_version = "unavailable"
    try:
        parser_version = (
            sys.version.split()[0]
            if language_id == "python"
            else metadata.version(config["parser"]["distribution"])
        )
        try:
            if len(source) > MAX_SOURCE_BYTES:
                raise ValueError("source exceeds file-size limit")
            source.decode("utf-8-sig")  # Never silently replace invalid bytes in syntax metrics.
            if b"\x00" in source:
                raise ValueError("binary source is unsupported")
            tree = (
                ast.parse(source.decode("utf-8-sig"))
                if language_id == "python"
                else parse_source(language_id, source, suffix)
            )
        except (SyntaxError, ValueError, UnicodeError, RecursionError):
            return SourceAnalysis(
                path,
                language_id,
                "partial",
                parser_name,
                parser_version,
                None,
                None,
                "Source is malformed, unsupported, binary, oversized, or exceeded parser limits.",
            )
        complexity = import_module(f"codescan.languages.{language_id}.complexity")
        security = import_module(f"codescan.languages.{language_id}.security")
        functions = cast(list[FunctionMetric], complexity.measure_functions(tree, source))
        signals = cast(list[SecuritySignal], security.find_signals(tree, source))
        return SourceAnalysis(
            path,
            language_id,
            "completed",
            parser_name,
            parser_version,
            functions,
            sorted(signals, key=lambda item: (item.line, item.rule_id)),
        )
    except Exception as exc:  # noqa: BLE001 - isolate reviewed pack failures without leaking source
        return SourceAnalysis(
            path,
            language_id,
            "failed",
            parser_name,
            parser_version,
            None,
            None,
            f"Language pack failed ({type(exc).__name__}).",
        )


def _read_source(root: Path, relative_path: str) -> bytes:
    relative = Path(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise OSError("source outside scan scope")
    base = root.resolve(strict=True)
    source_path = base / relative
    if not source_path.resolve(strict=True).is_relative_to(base):
        raise OSError("source outside scan scope")
    current = base
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise OSError("symlink source is excluded")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(source_path, flags)
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError("source is not a regular file")
        return stream.read(MAX_SOURCE_BYTES + 1)


def analyze_languages(root: Path, items: Sequence[FileInventory]) -> list[SourceAnalysis]:
    results = []
    for item in items:
        suffix = Path(item.path).suffix.lower()
        language_id = language_for_suffix(suffix)
        if language_id is None:
            continue
        try:
            source = _read_source(root, item.path)
        except OSError:
            config = manifest(language_id)
            results.append(
                SourceAnalysis(
                    item.path,
                    language_id,
                    "partial",
                    config["parser"]["name"],
                    "unavailable",
                    None,
                    None,
                    "Source could not be read.",
                )
            )
            continue
        results.append(analyze_source(language_id, source, suffix, item.path))
    return results


def analyze_language_bundle(
    root: Path, items: Sequence[FileInventory]
) -> tuple[list[SourceAnalysis], list[Finding]]:
    results = analyze_languages(root, items)
    return results, pack_findings(results)


def summaries(results: Sequence[SourceAnalysis]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for language_id in PACK_IDS:
        files = [item for item in results if item.language == language_id]
        complete = [item for item in files if item.status == "completed"]
        values = [value for item in complete for value in (item.functions or [])]
        status: AnalyzerState = (
            "skipped"
            if not files
            else "failed"
            if all(item.status == "failed" for item in files)
            else "partial"
            if len(complete) != len(files)
            else "completed"
        )
        rows.append(
            {
                "language": language_id,
                "name": manifest(language_id)["name"],
                "status": status,
                "files_total": len(files),
                "files_analyzed": len(complete),
                "functions": len(values) if complete else None,
                "hotspots": sum(
                    v.cyclomatic > 10 or v.physical_lines > 50 or v.nesting > 4 for v in values
                )
                if complete
                else None,
                "security_candidates": sum(len(item.security or []) for item in complete)
                if complete
                else None,
            }
        )
    return rows


def analyzer_statuses(results: Sequence[SourceAnalysis]) -> list[AnalyzerStatus]:
    return [
        AnalyzerStatus(
            f"language.{row['language']}",
            cast(AnalyzerState, row["status"]),
            f"Parsed {row['files_analyzed']}/{row['files_total']} file(s); "
            "shared syntax profile v1; selected security rules only.",
        )
        for row in summaries(results)
    ]


def pack_findings(results: Sequence[SourceAnalysis]) -> list[Finding]:
    findings = []
    for language_id in PACK_IDS:
        files = [item for item in results if item.language == language_id]
        skipped = [item for item in files if item.status != "completed"]
        if skipped:
            findings.append(
                Finding(
                    f"LANG-{language_id.upper()}-INCOMPLETE-001",
                    "code_quality",
                    f"{manifest(language_id)['name']} pack coverage is incomplete",
                    f"{len(skipped)}/{len(files)} source file(s) could not be measured.",
                    evidence=[
                        Evidence("unparsed_source_file", item.path, item.reason) for item in skipped
                    ],
                    limitations=[LIMITATIONS],
                )
            )
        # Preserve legacy Python finding IDs; structured shared metrics still include Python.
        if language_id == "python" or not any(item.status == "completed" for item in files):
            continue
        hotspots = [
            Evidence(
                "function_syntax_metrics",
                item.path,
                f"line {value.line}: cyclomatic={value.cyclomatic}, "
                f"lines={value.physical_lines}, nesting={value.nesting}",
            )
            for item in files
            for value in (item.functions or [])
            if value.cyclomatic > 10 or value.physical_lines > 50 or value.nesting > 4
        ]
        if hotspots:
            findings.append(
                Finding(
                    f"COMPLEXITY-{language_id.upper()}-HOTSPOT-001",
                    "code_quality",
                    f"{manifest(language_id)['name']} function review thresholds exceeded",
                    f"{len(hotspots)} function(s) exceed cyclomatic >10, lines >50 or nesting >4.",
                    evidence=hotspots,
                    limitations=[LIMITATIONS],
                )
            )
        by_rule: dict[str, list[Evidence]] = defaultdict(list)
        for item in files:
            for signal in item.security or []:
                by_rule[signal.rule_id].append(
                    Evidence(
                        "source_security_rule",
                        item.path,
                        f"line {signal.line}; rule {signal.rule_id}",
                    )
                )
        for rule in rules(language_id):
            if by_rule[rule.id]:
                findings.append(
                    Finding(
                        rule.id,
                        "security",
                        rule.title,
                        f"{rule.summary} {len(by_rule[rule.id])} candidate(s).",
                        severity=rule.severity,
                        confidence=rule.confidence,
                        evidence=by_rule[rule.id],
                        limitations=[
                            rule.limitation,
                            "Syntax-only review prompt, not proof of vulnerability or exploitability.",
                            f"Rule reference: {rule.reference}",
                            LIMITATIONS,
                        ],
                    )
                )
    return findings
