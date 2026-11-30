"""Offline contributor checks for reviewed language-pack code and synthetic fixtures.

This validates contracts, not the trustworthiness of Python implementation modules.
Like pytest, it imports contributor code and must run in an appropriate checkout/CI.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import asdict
from importlib import metadata
from pathlib import Path, PurePosixPath
from typing import Any

from codescan.languages.base import FunctionMetric, SecurityRule, SecuritySignal
from codescan.languages.registry import METRIC_IDS, PACK_IDS, manifest
from codescan.languages.runner import MAX_SOURCE_BYTES, analyze_source, rules

MAX_CONFORMANCE_BYTES = 256 * 1024
MAX_CASES = 100
MAX_FIXTURE_BYTES = 16 * 1024 * 1024
CASE_KINDS = frozenset({"positive", "negative", "malformed", "ambiguity", "portable"})
DEFAULT_FIXTURES_ROOT = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "languages"
_RESERVED_EXTENSIONS = frozenset(
    {".c", ".h", ".cc", ".hh", ".cpp", ".hpp", ".cxx", ".hxx", ".go", ".rb", ".sql"}
)
_MANIFEST_FIELDS = frozenset(
    {
        "bundle_version",
        "id",
        "name",
        "extensions",
        "detection",
        "ambiguity",
        "runtime_scope",
        "parser",
        "metric_profile",
        "metrics",
        "unsupported_metrics",
        "resource_limits",
        "privacy",
        "fixtures",
        "references",
        "provenance",
    }
)
_CASE_FIELDS = frozenset({"name", "kind", "path", "suffix", "status", "functions", "security"})
_METRIC_PATTERN = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+\Z")
_RULE_PATTERN = re.compile(r"SEC-[A-Z0-9]+(?:-[A-Z0-9]+)+\Z")


def _nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _safe_path(base: Path, value: object) -> Path:
    """Confine all fixture paths and reject symlink components under the chosen root."""
    if not isinstance(value, str) or not value or len(value) > 240:
        raise ValueError("invalid fixture path")
    relative = PurePosixPath(value)
    if (
        relative.is_absolute()
        or "\\" in value
        or ":" in value
        or any(part in {".", ".."} for part in relative.parts)
        or relative.as_posix() != value
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
        or base.is_symlink()
    ):
        raise ValueError("invalid fixture path")
    resolved_base = base.resolve(strict=True)
    current = resolved_base
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("symlink fixture path")
    resolved = current.resolve(strict=True)
    resolved.relative_to(resolved_base)
    if not resolved.is_file():
        raise ValueError("fixture is not a file")
    return resolved


def _read_bounded(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("fixture exceeds size limit")
    return data


def _manifest_errors(language_id: str, config: object) -> list[str]:
    errors: list[str] = []
    if not isinstance(config, dict) or set(config) != _MANIFEST_FIELDS:
        return ["Manifest fields do not match the v1 contract."]
    if config["bundle_version"] != "1.0" or config["id"] != language_id:
        errors.append("Manifest version or language ID is invalid.")
    if not all(
        _nonempty(config[key]) for key in ("name", "ambiguity", "runtime_scope", "provenance")
    ):
        errors.append("Manifest name, scope, ambiguity, and provenance must be documented.")
    if (
        config["detection"] != "filename_extension"
        or config["metric_profile"] != "syntax-decisions-v1"
    ):
        errors.append("Detection or metric profile is unsupported.")
    extensions = config["extensions"]
    if (
        not isinstance(extensions, list)
        or not extensions
        or not all(
            isinstance(value, str) and re.fullmatch(r"\.[a-z][a-z0-9]*", value)
            for value in extensions
        )
        or len(extensions) != len({value for value in extensions if isinstance(value, str)})
    ):
        errors.append("Extensions must be unique, lowercase filename suffixes.")
    elif any(value in _RESERVED_EXTENSIONS for value in extensions):
        errors.append("Extension conflicts with an inventory-only language.")
    parser = config["parser"]
    if (
        not isinstance(parser, dict)
        or set(parser) != {"name", "distribution", "version", "license"}
        or not all(_nonempty(value) for value in parser.values())
    ):
        errors.append("Parser provenance is incomplete.")
    elif language_id == "python":
        if (
            parser["distribution"] != "stdlib"
            or parser["version"] != "runtime"
            or parser["license"] != "PSF-2.0"
        ):
            errors.append("Python must declare its standard-library parser and runtime version.")
    else:
        try:
            installed = metadata.version(parser["distribution"])
        except (metadata.PackageNotFoundError, TypeError, ValueError):
            errors.append("Declared parser distribution is not installed.")
        else:
            if parser["version"] != installed:
                errors.append("Installed parser version does not match the manifest pin.")
        if parser["license"] != "MIT":
            errors.append("The reviewed grammar license must be declared as MIT.")
    metrics = config["metrics"]
    metric_ids: list[str] = []
    if not isinstance(metrics, list):
        errors.append("Metric declarations must be a list.")
    else:
        for metric in metrics:
            if not isinstance(metric, dict) or set(metric) != {"id", "status", "implementation"}:
                errors.append("Metric declaration fields are invalid.")
                continue
            metric_id = metric["id"]
            if not isinstance(metric_id, str):
                errors.append("Metric ID is invalid.")
                continue
            metric_ids.append(metric_id)
            family = "security" if metric_id == "security.code.candidates" else "complexity"
            if (
                metric_id not in METRIC_IDS
                or metric["status"] != "supported"
                or metric["implementation"] != f"codescan.languages.{language_id}.{family}"
            ):
                errors.append("Metric ID, capability, or implementation module is invalid.")
        if set(metric_ids) != set(METRIC_IDS) or len(metric_ids) != len(METRIC_IDS):
            errors.append("Each shared baseline metric must be declared exactly once.")
    unsupported = config["unsupported_metrics"]
    if (
        not isinstance(unsupported, list)
        or not all(
            isinstance(value, str) and _METRIC_PATTERN.fullmatch(value) for value in unsupported
        )
        or len(unsupported) != len({value for value in unsupported if isinstance(value, str)})
        or any(value in METRIC_IDS for value in unsupported)
    ):
        errors.append("Unsupported metric declarations are invalid or overlap the baseline.")
    limits = config["resource_limits"]
    if (
        not isinstance(limits, dict)
        or set(limits) != {"max_file_bytes", "parser_timeout_seconds"}
        or type(limits["max_file_bytes"]) is not int
        or limits["max_file_bytes"] != MAX_SOURCE_BYTES
        or limits["parser_timeout_seconds"] != (None if language_id == "python" else 2)
        or (language_id != "python" and type(limits["parser_timeout_seconds"]) is not int)
    ):
        errors.append("Resource limits must match the enforced file cap and parser deadline.")
    if (
        config["privacy"]
        != {"reads_source": True, "emits_source": False, "executes_target": False, "network": False}
        or not isinstance(config["privacy"], dict)
        or any(type(value) is not bool for value in config["privacy"].values())
    ):
        errors.append(
            "Privacy flags must forbid source emission, target execution, and networking."
        )
    if config["fixtures"] != f"tests/fixtures/languages/{language_id}/conformance.json":
        errors.append("Fixture declaration must point to the pack's conformance manifest.")
    references = config["references"]
    if (
        not isinstance(references, list)
        or not references
        or not all(
            isinstance(value, str) and value.startswith("https://") and len(value) > 8
            for value in references
        )
    ):
        errors.append("At least one HTTPS provenance reference is required.")
    return errors


def _rule_errors(pack_rules: object) -> list[str]:
    if not isinstance(pack_rules, tuple) or not pack_rules:
        return ["Security rules must be a nonempty tuple of SecurityRule records."]
    errors = []
    seen: set[str] = set()
    for rule in pack_rules:
        if not isinstance(rule, SecurityRule):
            errors.append("Security rule does not use the shared record type.")
            continue
        if not _RULE_PATTERN.fullmatch(rule.id) or rule.id in seen:
            errors.append("Security rule IDs must be unique, stable SEC identifiers.")
        seen.add(rule.id)
        if (
            not all(_nonempty(value) for value in (rule.title, rule.summary, rule.limitation))
            or not rule.reference.startswith("https://")
            or rule.severity not in {"low", "medium", "high", "critical"}
            or rule.confidence not in {"low", "medium", "high"}
        ):
            errors.append("Security rule provenance, limits, severity, or confidence is invalid.")
    return errors


def _function_records(value: object, line_count: int) -> bool:
    if not isinstance(value, list):
        return False
    for record in value:
        if (
            not isinstance(record, dict)
            or set(record) != {"line", "end_line", "cyclomatic", "nesting"}
            or any(type(field) is not int for field in record.values())
            or not 1 <= record["line"] <= record["end_line"] <= line_count
            or record["cyclomatic"] < 1
            or record["nesting"] < 0
        ):
            return False
    return True


def _signal_records(value: object, line_count: int, rule_ids: set[str]) -> bool:
    return isinstance(value, list) and all(
        isinstance(record, dict)
        and set(record) == {"rule_id", "line"}
        and isinstance(record["rule_id"], str)
        and record["rule_id"] in rule_ids
        and type(record["line"]) is int
        and 1 <= record["line"] <= line_count
        for record in value
    )


def _check_cases(
    language_id: str,
    fixture_root: Path,
    config: dict[str, Any],
    pack_rules: tuple[SecurityRule, ...],
) -> tuple[list[str], int]:
    errors: list[str] = []
    try:
        location = _safe_path(fixture_root, f"{language_id}/conformance.json")
        conformance = json.loads(_read_bounded(location, MAX_CONFORMANCE_BYTES).decode("utf-8"))
    except (OSError, ValueError, UnicodeError, RecursionError):
        return ["Conformance metadata is missing, unsafe, oversized, or invalid JSON."], 0
    if (
        not isinstance(conformance, dict)
        or set(conformance) != {"cases"}
        or not isinstance(conformance["cases"], list)
        or not 1 <= len(conformance["cases"]) <= MAX_CASES
    ):
        return ["Conformance metadata requires a bounded nonempty cases list."], 0
    rule_ids = {rule.id for rule in pack_rules}
    positive_rules: set[str] = set()
    seen_kinds: set[str] = set()
    names: set[str] = set()
    bytes_read, checked = 0, 0
    for index, case in enumerate(conformance["cases"], start=1):
        prefix = f"Case {index}: "
        if (
            not isinstance(case, dict)
            or not set(case) <= _CASE_FIELDS
            or not _CASE_FIELDS.difference({"suffix"}) <= set(case)
            or not _nonempty(case["name"])
            or case["name"] in names
            or not isinstance(case["kind"], str)
            or case["kind"] not in CASE_KINDS
            or not isinstance(case["status"], str)
            or case["status"] not in {"completed", "partial"}
            or not isinstance(case["path"], str)
            or ("suffix" in case and not isinstance(case["suffix"], str))
        ):
            errors.append(prefix + "metadata fields, kind, status, or unique name are invalid.")
            continue
        names.add(case["name"])
        seen_kinds.add(case["kind"])
        try:
            path = _safe_path(fixture_root, f"{language_id}/{case['path']}")
            source = _read_bounded(path, MAX_SOURCE_BYTES)
            bytes_read += len(source)
            if bytes_read > MAX_FIXTURE_BYTES:
                errors.append("Fixture corpus exceeds the total byte limit.")
                break
            suffix = case.get("suffix", Path(case["path"]).suffix.lower())
            if suffix not in config["extensions"]:
                raise ValueError("fixture suffix is outside pack scope")
        except (OSError, ValueError, TypeError):
            errors.append(prefix + "source path, suffix, or size is invalid or unsafe.")
            continue
        # Bytes can be deliberately invalid, but only an unavailable expectation is valid.
        try:
            line_count = max(1, len(source.decode("utf-8-sig").splitlines()))
        except UnicodeError:
            line_count = max(1, len(source.splitlines()))
        if not _function_records(case["functions"], line_count) or not _signal_records(
            case["security"], line_count, rule_ids
        ):
            errors.append(prefix + "expected metric records or evidence locations are invalid.")
            continue
        if case["kind"] == "malformed" and (
            case["status"] != "partial" or case["functions"] or case["security"]
        ):
            errors.append(prefix + "malformed inputs must expect partial coverage and no values.")
            continue
        if case["status"] == "partial" and (case["functions"] or case["security"]):
            errors.append(prefix + "unavailable measurements must not contain fabricated values.")
            continue
        if case["kind"] == "portable" and (
            case["status"] != "completed"
            or len(case["functions"]) != 1
            or case["functions"][0]["cyclomatic"] != 5
            or case["functions"][0]["nesting"] != 3
            or case["security"]
        ):
            errors.append(
                prefix
                + "portable profile requires one function, complexity 5, nesting 3, and no security candidates."
            )
            continue
        if case["kind"] == "negative" and (case["status"] != "completed" or case["security"]):
            errors.append(prefix + "negative cases must be measured with zero security candidates.")
            continue
        if case["kind"] == "positive" and (case["status"] != "completed" or not case["security"]):
            errors.append(prefix + "positive cases must exercise security rules.")
            continue
        try:
            first = analyze_source(language_id, source, suffix, case["path"])
            second = analyze_source(language_id, source, suffix, case["path"])
            checked += 1
            if first != second:
                errors.append(prefix + "analysis is nondeterministic.")
            if first.status != case["status"]:
                errors.append(prefix + "analysis status does not match its expectation.")
            if first.status != "completed":
                if first.functions is not None or first.security is not None:
                    errors.append(prefix + "unavailable analysis must use null metric values.")
                continue
            if (
                not isinstance(first.functions, list)
                or not all(isinstance(value, FunctionMetric) for value in first.functions)
                or not isinstance(first.security, list)
                or not all(isinstance(value, SecuritySignal) for value in first.security)
            ):
                errors.append(prefix + "implementation did not return shared metric record types.")
                continue
            actual_functions = [asdict(value) for value in first.functions]
            actual_security = [asdict(value) for value in first.security]
            if not _function_records(actual_functions, line_count) or not _signal_records(
                actual_security, line_count, rule_ids
            ):
                errors.append(
                    prefix + "implementation returned invalid metric values or evidence locations."
                )
            if actual_functions != case["functions"] or actual_security != case["security"]:
                errors.append(prefix + "measurements do not match the declared golden values.")
            serialized = json.dumps({"functions": actual_functions, "security": actual_security})
            if "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE" in serialized:
                errors.append(prefix + "private fixture marker leaked into metric output.")
            if case["kind"] == "positive":
                positive_rules.update(value.rule_id for value in first.security)
        except Exception:  # noqa: BLE001 - failure diagnostics must not echo contributor exceptions/source
            errors.append(prefix + "implementation raised an exception during conformance checks.")
    if seen_kinds != CASE_KINDS:
        errors.append(
            "Conformance requires positive, negative, malformed, ambiguity, and portable cases."
        )
    if positive_rules != rule_ids:
        errors.append("Every declared security rule requires a matching positive fixture.")
    return errors, checked


def validate_packs(
    language_ids: Sequence[str] = PACK_IDS, fixtures_root: Path | None = None
) -> dict[str, object]:
    """Validate selected packs offline; only stable codes/counts enter diagnostics."""
    if not language_ids or any(language_id not in PACK_IDS for language_id in language_ids):
        raise ValueError("select one or more known language packs")
    selected = tuple(dict.fromkeys(language_ids))
    configs: dict[str, Any] = {}
    load_errors: set[str] = set()
    for language_id in PACK_IDS:
        try:
            configs[language_id] = manifest(language_id)
        except Exception:  # noqa: BLE001 - sanitized metadata diagnostics
            load_errors.add(language_id)
    extension_owners: dict[str, set[str]] = {}
    for language_id, config in configs.items():
        extensions = config.get("extensions") if isinstance(config, dict) else None
        if isinstance(extensions, list):
            for extension in extensions:
                if isinstance(extension, str):
                    extension_owners.setdefault(extension.lower(), set()).add(language_id)
    root = fixtures_root if fixtures_root is not None else DEFAULT_FIXTURES_ROOT
    pack_results: list[dict[str, object]] = []
    for language_id in selected:
        errors: list[str] = []
        checked = 0
        config = configs.get(language_id)
        if language_id in load_errors:
            errors.append("Pack manifest could not be loaded.")
        else:
            errors.extend(_manifest_errors(language_id, config))
            if (
                isinstance(config, dict)
                and isinstance(config.get("extensions"), list)
                and any(
                    isinstance(ext, str) and len(extension_owners.get(ext.lower(), set())) > 1
                    for ext in config["extensions"]
                )
            ):
                errors.append("Extension conflicts with another language pack.")
        try:
            pack_rules = rules(language_id)
            errors.extend(_rule_errors(pack_rules))
        except Exception:  # noqa: BLE001 - sanitized contributor module diagnostics
            pack_rules = ()
            errors.append("Security rule metadata could not be loaded.")
        if not errors:
            case_errors, checked = _check_cases(language_id, root, config, pack_rules)
            errors.extend(case_errors)
        pack_results.append(
            {"id": language_id, "passed": not errors, "errors": errors, "cases_checked": checked}
        )
    return {
        "contract_version": "1.0",
        "passed": all(row["passed"] for row in pack_results),
        "packs": pack_results,
    }
