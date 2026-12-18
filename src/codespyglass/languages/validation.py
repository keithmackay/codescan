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

from codespyglass.languages.base import FunctionMetric, MetricValue, SecurityRule, SecuritySignal
from codespyglass.languages.profiles import CALLABLE_METRICS, PROFILE_METRICS
from codespyglass.languages.registry import METRIC_IDS, PACK_IDS, manifest
from codespyglass.languages.runner import MAX_SOURCE_BYTES, analyze_source, rules

MAX_CONFORMANCE_BYTES = 256 * 1024
MAX_CASES = 100
MAX_FIXTURE_BYTES = 16 * 1024 * 1024
CASE_KINDS = frozenset({"positive", "negative", "malformed", "ambiguity", "portable"})
DEFAULT_FIXTURES_ROOT = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "languages"
_RESERVED_EXTENSIONS = frozenset({".h"})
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
_OPTIONAL_MANIFEST_FIELDS = frozenset({"dialects", "filenames", "path_patterns"})
_CASE_FIELDS = frozenset(
    {"name", "kind", "path", "suffix", "status", "functions", "security", "metrics", "dialect"}
)
_REQUIRED_CASE_FIELDS = frozenset({"name", "kind", "path", "status", "functions", "security"})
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


def _selector_values(value: object) -> bool:
    return (
        isinstance(value, list)
        and len(value) == len({item for item in value if isinstance(item, str)})
        and all(
            isinstance(item, str)
            and bool(item)
            and len(item) <= 240
            and "\\" not in item
            and ":" not in item
            and not item.startswith("/")
            and ".." not in PurePosixPath(item).parts
            and all(ord(char) >= 32 and ord(char) != 127 for char in item)
            for item in value
        )
    )


def _manifest_errors(language_id: str, config: object) -> list[str]:
    errors: list[str] = []
    if not isinstance(config, dict):
        return ["Manifest fields do not match a supported contract."]
    version = config.get("bundle_version")
    v2 = version == "2.0"
    allowed = _MANIFEST_FIELDS | (_OPTIONAL_MANIFEST_FIELDS if v2 else frozenset())
    if not _MANIFEST_FIELDS <= set(config) or not set(config) <= allowed:
        return ["Manifest fields do not match the declared contract."]
    if not isinstance(version, str) or version not in {"1.0", "2.0"} or config["id"] != language_id:
        errors.append("Manifest version or language ID is invalid.")
    if not all(
        _nonempty(config[key]) for key in ("name", "ambiguity", "runtime_scope", "provenance")
    ):
        errors.append("Manifest name, scope, ambiguity, and provenance must be documented.")
    profile = config["metric_profile"]
    expected_ids: tuple[str, ...]
    if (
        not isinstance(profile, str)
        or profile not in PROFILE_METRICS
        or (not v2 and profile != "syntax-decisions-v1")
    ):
        errors.append("Detection or metric profile is unsupported.")
        expected_ids = METRIC_IDS
    else:
        expected_ids = PROFILE_METRICS[profile]
    detection = config["detection"]
    if not isinstance(detection, str) or detection not in (
        {"filename_extension", "path_context", "structured_content"}
        if v2
        else {"filename_extension"}
    ):
        errors.append("Detection or metric profile is unsupported.")
    extensions = config["extensions"]
    if (
        not isinstance(extensions, list)
        or (not extensions and detection == "filename_extension")
        or not all(
            isinstance(value, str) and re.fullmatch(r"\.[a-z][a-z0-9]*", value)
            for value in extensions
        )
        or len(extensions) != len({value for value in extensions if isinstance(value, str)})
    ):
        errors.append("Extensions must be unique, lowercase filename suffixes.")
    elif any(value in _RESERVED_EXTENSIONS for value in extensions):
        errors.append("Extension conflicts with an inventory-only language or ambiguous header.")
    for selector in ("filenames", "path_patterns"):
        if selector in config and not _selector_values(config[selector]):
            errors.append(
                "Conditional detection selectors must be bounded, safe, unique relative names/patterns."
            )
    if detection == "path_context" and not (config.get("filenames") or config.get("path_patterns")):
        errors.append("Conditional path detection requires filename or path selectors.")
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
        if parser["license"] not in (
            {"MIT", "Apache-2.0", "PSF-2.0", "MIT OR Apache-2.0"} if v2 else {"MIT"}
        ):
            errors.append("The reviewed parser license must be declared explicitly.")
    metrics = config["metrics"]
    metric_ids: list[str] = []
    if not isinstance(metrics, list):
        errors.append("Metric declarations must be a list.")
    else:
        for metric in metrics:
            if not isinstance(metric, dict):
                errors.append("Metric declaration fields are invalid.")
                continue
            metric_id = metric.get("id")
            status = metric.get("status")
            if not isinstance(metric_id, str):
                errors.append("Metric ID is invalid.")
                continue
            metric_ids.append(metric_id)
            valid_status = isinstance(status, str) and status in (
                {"supported", "unsupported", "not_applicable"} if v2 else {"supported"}
            )
            if metric_id not in expected_ids or not valid_status:
                errors.append("Metric ID, capability, or implementation module is invalid.")
                continue
            if status == "supported":
                family = (
                    "security"
                    if metric_id == "security.code.candidates"
                    else "complexity"
                    if metric_id in CALLABLE_METRICS
                    else "metrics"
                )
                if (
                    set(metric) != {"id", "status", "implementation"}
                    or metric["implementation"] != f"codespyglass.languages.{language_id}.{family}"
                ):
                    errors.append("Metric ID, capability, or implementation module is invalid.")
            elif set(metric) != {"id", "status", "reason"} or not _nonempty(metric.get("reason")):
                errors.append(
                    "Unavailable metric capability requires a reason and no implementation."
                )
            if (
                isinstance(profile, str)
                and profile in {"sql-static-v1", "infrastructure-static-v1"}
                and metric_id in CALLABLE_METRICS
                and status != "not_applicable"
            ):
                errors.append("Declarative profiles require not_applicable callable metrics.")
        if set(metric_ids) != set(expected_ids) or len(metric_ids) != len(expected_ids):
            errors.append("Each shared profile metric must be declared exactly once.")
    unsupported = config["unsupported_metrics"]
    if (
        not isinstance(unsupported, list)
        or not all(
            isinstance(value, str) and _METRIC_PATTERN.fullmatch(value) for value in unsupported
        )
        or len(unsupported) != len({value for value in unsupported if isinstance(value, str)})
        or any(value in expected_ids for value in unsupported)
    ):
        errors.append("Unsupported metric declarations are invalid or overlap the profile.")
    limits = config["resource_limits"]
    distribution = parser.get("distribution", "") if isinstance(parser, dict) else ""
    deadline = (
        2
        if not v2
        and language_id != "python"
        or isinstance(distribution, str)
        and distribution.startswith("tree-sitter-")
        else None
    )
    if (
        not isinstance(limits, dict)
        or set(limits) != {"max_file_bytes", "parser_timeout_seconds"}
        or type(limits["max_file_bytes"]) is not int
        or limits["max_file_bytes"] != MAX_SOURCE_BYTES
        or limits["parser_timeout_seconds"] != deadline
        or deadline is not None
        and type(limits["parser_timeout_seconds"]) is not int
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
    if "dialects" in config:
        dialects = config["dialects"]
        if language_id != "sql" or not isinstance(dialects, dict) or not dialects:
            errors.append("Dialect capabilities are only valid for a nonempty SQL dialect map.")
        else:
            for key, dialect in dialects.items():
                if (
                    not isinstance(key, str)
                    or re.fullmatch(r"[a-z][a-z0-9_]*", key) is None
                    or not isinstance(dialect, dict)
                    or not _nonempty(dialect.get("name"))
                ):
                    errors.append("SQL dialect metadata is invalid.")
                    continue
                if dialect.get("status") == "supported":
                    if set(dialect) != {"name", "status", "scope", "procedural_scope"} or not all(
                        _nonempty(dialect.get(field)) for field in ("scope", "procedural_scope")
                    ):
                        errors.append(
                            "Supported SQL dialect requires explicit grammar and procedural scope."
                        )
                elif (
                    dialect.get("status") != "unsupported"
                    or set(dialect) != {"name", "status", "reason"}
                    or not _nonempty(dialect.get("reason"))
                ):
                    errors.append(
                        "Unsupported SQL dialect requires a reason without a fallback claim."
                    )
    elif profile == "sql-static-v1":
        errors.append("SQL profile requires explicit dialect capabilities.")
    return errors


def _rule_errors(pack_rules: object, *, allow_empty: bool = False) -> list[str]:
    if not isinstance(pack_rules, tuple) or (not pack_rules and not allow_empty):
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


def _metric_records(
    value: object,
    config: dict[str, Any],
    line_count: int,
    *,
    allow_runtime_unsupported: bool = False,
) -> bool:
    if not isinstance(value, list):
        return False
    declarations = {item["id"]: item for item in config["metrics"]}
    seen: set[str] = set()
    for record in value:
        if (
            not isinstance(record, dict)
            or not {"metric_id", "status", "value"} <= set(record)
            or not set(record) <= {"metric_id", "status", "value", "unit", "reason", "line"}
        ):
            return False
        metric_id, status = record["metric_id"], record["status"]
        if (
            not isinstance(metric_id, str)
            or metric_id not in declarations
            or not isinstance(status, str)
            or status not in {"completed", "partial", "failed", "unsupported", "not_applicable"}
        ):
            return False
        seen.add(metric_id)
        declaration = declarations[metric_id]
        if declaration["status"] != "supported" and status != declaration["status"]:
            return False
        if (
            declaration["status"] == "supported"
            and status == "unsupported"
            and not allow_runtime_unsupported
        ):
            return False
        metric_value = record["value"]
        if metric_value is not None and (type(metric_value) is not int or metric_value < 0):
            return False
        if status == "completed" and metric_value is None:
            return False
        if status in {"failed", "unsupported", "not_applicable"} and metric_value is not None:
            return False
        reason = record.get("reason", declaration.get("reason"))
        if status != "completed" and not _nonempty(reason):
            return False
        unit = record.get("unit", "count")
        if not isinstance(unit, str) or unit not in {"count", "decisions", "lines", "levels"}:
            return False
        line = record.get("line")
        if line is not None and (type(line) is not int or not 1 <= line <= line_count):
            return False
    return seen == set(declarations)


def _matches_expected_metrics(actual: list[dict[str, Any]], expected: list[dict[str, Any]]) -> bool:
    if len(actual) != len(expected):
        return False
    return all(
        all(observed.get(field) == wanted for field, wanted in reference.items())
        and observed.get("unit") == reference.get("unit", "count")
        and observed.get("line") == reference.get("line")
        for observed, reference in zip(actual, expected, strict=True)
    )


def _case_scope(config: dict[str, Any], case: dict[str, Any], suffix: str) -> bool:
    if config["detection"] == "filename_extension":
        return suffix in config["extensions"]
    # Context-sensitive artifacts can deliberately use a neutral filename to test
    # ambiguity. The parser receives the authored relative path and never discovers
    # or executes configuration beside the fixture.
    return (
        not suffix
        or suffix in config["extensions"]
        or config["detection"] in {"path_context", "structured_content"}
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
    dialect_cases: set[str] = set()
    names: set[str] = set()
    bytes_read, checked = 0, 0
    v2 = config["bundle_version"] == "2.0"
    syntax = config["metric_profile"] == "syntax-decisions-v1"
    security_supported = (
        next(item for item in config["metrics"] if item["id"] == "security.code.candidates")[
            "status"
        ]
        == "supported"
    )
    all_callable_supported = all(
        item["status"] == "supported"
        for item in config["metrics"]
        if item["id"] in CALLABLE_METRICS
    )
    for index, case in enumerate(conformance["cases"], start=1):
        prefix = f"Case {index}: "
        if (
            not isinstance(case, dict)
            or not set(case) <= _CASE_FIELDS
            or not _REQUIRED_CASE_FIELDS <= set(case)
            or not _nonempty(case["name"])
            or case["name"] in names
            or not isinstance(case["kind"], str)
            or case["kind"] not in CASE_KINDS
            or not isinstance(case["status"], str)
            or case["status"] not in {"completed", "partial"}
            or not isinstance(case["path"], str)
            or ("suffix" in case and not isinstance(case["suffix"], str))
            or ("dialect" in case and not isinstance(case["dialect"], str))
            or not v2
            and ("metrics" in case or "dialect" in case)
        ):
            errors.append(prefix + "metadata fields, kind, status, or unique name are invalid.")
            continue
        names.add(case["name"])
        seen_kinds.add(case["kind"])
        if "dialect" in case:
            dialect_cases.add(case["dialect"])
            if language_id != "sql" or case["dialect"] not in config.get("dialects", {}):
                errors.append(prefix + "SQL dialect expectation must name a declared dialect.")
                continue
        try:
            path = _safe_path(fixture_root, f"{language_id}/{case['path']}")
            source = _read_bounded(path, MAX_SOURCE_BYTES)
            bytes_read += len(source)
            if bytes_read > MAX_FIXTURE_BYTES:
                errors.append("Fixture corpus exceeds the total byte limit.")
                break
            suffix = case.get("suffix", Path(case["path"]).suffix.lower())
            if not _case_scope(config, case, suffix):
                raise ValueError("fixture suffix is outside pack scope")
        except (OSError, ValueError, TypeError):
            errors.append(prefix + "source path, suffix, or size is invalid or unsafe.")
            continue
        try:
            line_count = max(1, len(source.decode("utf-8-sig").splitlines()))
        except UnicodeError:
            line_count = max(1, len(source.splitlines()))
        if not _function_records(case["functions"], line_count) or not _signal_records(
            case["security"], line_count, rule_ids
        ):
            errors.append(prefix + "expected metric records or evidence locations are invalid.")
            continue
        dialect_unavailable = (
            config.get("dialects", {}).get(case.get("dialect"), {}).get("status") == "unsupported"
        )
        if (
            v2
            and ("metrics" in case or not syntax or not all_callable_supported)
            and not _metric_records(
                case.get("metrics"),
                config,
                line_count,
                allow_runtime_unsupported=dialect_unavailable,
            )
        ):
            errors.append(
                prefix + "expected profile metrics, applicability, reasons, or values are invalid."
            )
            continue
        if case["kind"] == "malformed" and (
            case["status"] != "partial" or case["functions"] or case["security"]
        ):
            errors.append(prefix + "malformed inputs must expect partial coverage and no values.")
            continue
        if case["status"] == "partial" and (case["functions"] or case["security"]):
            errors.append(prefix + "unavailable measurements must not contain fabricated values.")
            continue
        if case["kind"] == "portable":
            if (
                syntax
                and all_callable_supported
                and (
                    case["status"] != "completed"
                    or len(case["functions"]) != 1
                    or case["functions"][0]["cyclomatic"] != 5
                    or case["functions"][0]["nesting"] != 3
                    or case["security"]
                )
            ):
                errors.append(
                    prefix
                    + "portable profile requires one function, complexity 5, nesting 3, and no security candidates."
                )
                continue
            if syntax and not all_callable_supported:
                expected_values = {item["metric_id"]: item for item in case["metrics"]}
                portable_values = {
                    "complexity.functions.count": 1,
                    "complexity.cyclomatic.syntax": 5,
                    "complexity.nesting.syntax": 3,
                }
                if (
                    case["status"] != "completed"
                    or case["functions"]
                    or case["security"]
                    or any(
                        item["status"] == "supported"
                        and item["id"] in portable_values
                        and expected_values[item["id"]]["value"] != portable_values[item["id"]]
                        for item in config["metrics"]
                    )
                ):
                    errors.append(
                        prefix
                        + "portable syntax profile must assert supported baseline values and leave unavailable raw callables empty."
                    )
                    continue
            if not syntax and (
                case["status"] != "completed"
                or case["functions"]
                or case["security"]
                or not any(
                    value["status"] == "completed" and value["value"] > 0
                    for value in case["metrics"]
                )
            ):
                errors.append(
                    prefix
                    + "portable declarative profile requires independent positive numeric expectations and no callables/security candidates."
                )
                continue
        if case["kind"] == "negative" and (case["status"] != "completed" or case["security"]):
            errors.append(prefix + "negative cases must be measured with zero security candidates.")
            continue
        if case["kind"] == "positive" and (
            case["status"] != "completed" or security_supported and not case["security"]
        ):
            errors.append(
                prefix + "positive cases must exercise security rules or supported profile metrics."
            )
            continue
        try:
            kwargs = {"dialect": case["dialect"]} if "dialect" in case else {}
            first = analyze_source(language_id, source, suffix, case["path"], **kwargs)
            second = analyze_source(language_id, source, suffix, case["path"], **kwargs)
            checked += 1
            if first != second:
                errors.append(prefix + "analysis is nondeterministic.")
            if first.status != case["status"]:
                errors.append(prefix + "analysis status does not match its expectation.")
            actual_functions = [asdict(value) for value in first.functions or []]
            actual_security = [asdict(value) for value in first.security or []]
            if (
                first.functions is not None
                and (
                    not isinstance(first.functions, list)
                    or not all(isinstance(value, FunctionMetric) for value in first.functions)
                )
                or first.security is not None
                and (
                    not isinstance(first.security, list)
                    or not all(isinstance(value, SecuritySignal) for value in first.security)
                )
            ):
                errors.append(prefix + "implementation did not return shared metric record types.")
                continue
            if first.status == "completed" and syntax:
                if (
                    all_callable_supported
                    and first.functions is None
                    or security_supported
                    and first.security is None
                ):
                    errors.append(
                        prefix + "implementation did not return shared metric record types."
                    )
                if not all_callable_supported and first.functions is not None:
                    errors.append(
                        prefix + "unavailable callable fields must not leak through legacy records."
                    )
            if not _function_records(actual_functions, line_count) or not _signal_records(
                actual_security, line_count, rule_ids
            ):
                errors.append(
                    prefix + "implementation returned invalid metric values or evidence locations."
                )
            if not syntax and first.functions is not None:
                errors.append(prefix + "declarative profiles must not fabricate callable values.")
            if (
                first.status != "completed"
                and not getattr(first, "parsed", False)
                and (first.functions is not None or first.security is not None)
            ):
                errors.append(prefix + "unavailable analysis must use null metric values.")
            if actual_functions != case["functions"] or actual_security != case["security"]:
                errors.append(prefix + "measurements do not match the declared golden values.")
            actual_metrics = [asdict(value) for value in first.metrics]
            if not all(
                isinstance(value, MetricValue) for value in first.metrics
            ) or not _metric_records(
                actual_metrics, config, line_count, allow_runtime_unsupported=dialect_unavailable
            ):
                errors.append(
                    prefix
                    + "implementation returned invalid profile metrics, applicability, or values."
                )
            if (
                not getattr(first, "parsed", False)
                and first.status != "completed"
                and any(
                    value["status"] == "completed" or value["value"] is not None
                    for value in actual_metrics
                )
            ):
                errors.append(
                    prefix
                    + "unparsed input must not report completed zero or partial numeric values."
                )
            if "metrics" in case and not _matches_expected_metrics(actual_metrics, case["metrics"]):
                errors.append(
                    prefix + "profile measurements do not match the declared golden values."
                )
            serialized = json.dumps(
                {
                    "functions": actual_functions,
                    "security": actual_security,
                    "metrics": actual_metrics,
                }
            )
            if "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE" in serialized:
                errors.append(prefix + "private fixture marker leaked into metric output.")
            if case["kind"] == "positive":
                positive_rules.update(value.rule_id for value in first.security or [])
        except Exception:  # noqa: BLE001 - contributor diagnostics must not echo source or exception text
            errors.append(prefix + "implementation raised an exception during conformance checks.")
    if seen_kinds != CASE_KINDS:
        errors.append(
            "Conformance requires positive, negative, malformed, ambiguity, and portable cases."
        )
    if positive_rules != rule_ids:
        errors.append("Every declared security rule requires a matching positive fixture.")
    if language_id == "sql" and set(config.get("dialects", {})) - dialect_cases:
        errors.append("Every declared SQL dialect requires a supported or unavailable fixture.")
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
            if isinstance(config, dict):
                for other_id, other in configs.items():
                    if other_id == language_id or not isinstance(other, dict):
                        continue
                    if config.get("detection") == other.get("detection") == "filename_extension":
                        if (
                            isinstance(config.get("extensions"), list)
                            and isinstance(other.get("extensions"), list)
                            and {ext for ext in config["extensions"] if isinstance(ext, str)}
                            & {ext for ext in other["extensions"] if isinstance(ext, str)}
                        ):
                            errors.append("Extension conflicts with another language pack.")
                    elif (
                        config.get("detection") != "filename_extension"
                        and other.get("detection") != "filename_extension"
                    ):
                        for selector in ("filenames", "path_patterns"):
                            current = config.get(selector, [])
                            theirs = other.get(selector, [])
                            if (
                                isinstance(current, list)
                                and isinstance(theirs, list)
                                and {item for item in current if isinstance(item, str)}
                                & {item for item in theirs if isinstance(item, str)}
                            ):
                                errors.append(
                                    "Conditional detection conflicts with another pack's explicit selectors."
                                )
        try:
            security_supported = (
                isinstance(config, dict)
                and isinstance(config.get("metrics"), list)
                and any(
                    isinstance(item, dict)
                    and item.get("id") == "security.code.candidates"
                    and item.get("status") == "supported"
                    for item in config["metrics"]
                )
            )
            pack_rules = rules(language_id) if security_supported else ()
            errors.extend(_rule_errors(pack_rules, allow_empty=not security_supported))
        except Exception:  # noqa: BLE001 - sanitized contributor module diagnostics
            pack_rules = ()
            errors.append("Security rule metadata could not be loaded.")
        if not errors and isinstance(config, dict):
            case_errors, checked = _check_cases(language_id, root, config, pack_rules)
            errors.extend(case_errors)
        pack_results.append(
            {"id": language_id, "passed": not errors, "errors": errors, "cases_checked": checked}
        )
    return {
        "contract_version": "2.0",
        "passed": all(row["passed"] for row in pack_results),
        "packs": pack_results,
    }
