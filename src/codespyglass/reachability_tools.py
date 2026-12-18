"""Reviewed catalog of tools that help decide whether vulnerable code is actually used.

CodeSpyglass never runs or evaluates these tools. The catalog is reference data shown to the
developer, with a structured caveat per entry, and it is validated strictly: any malformed
entry, missing provenance or unsafe URL rejects the whole file.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from fnmatch import fnmatchcase
from importlib import resources
from typing import Any

from codespyglass.remediation import _safe_url

_ERROR = "Invalid reachability tool catalog"
_ALIASES = {"gomod": "go", "golang": "go", "cargo": "crates.io", "packagist": "composer"}
_LANGUAGE_ALIASES = {"c#": "csharp", "c sharp": "csharp", "c++": "cpp", "c/c++": "cpp"}
_MAX_TEXT = 1200
# A language counts as part of the project when its project-origin source is at least this
# share of all scanned non-binary nonblank lines. This is the composition tables' threshold
# (composition_formats: "at least 1% of all system nonblank lines"); the tables' other rule
# ("has CodeSpyglass rules") is not used because it would admit stray helper scripts.
MIN_LANGUAGE_SHARE_PERCENT = 1.0
_COUNTED_CATEGORY = "source_code"
_DATE = re.compile(r"\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])")
_MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")

# Status flags and the plain label each renders as. `{value}` and the optional note are filled in.
FLAG_LABELS = {
    "reachability": "checks whether vulnerable code is used",
    "advisory-list-only": "advisory list only",
    "reachability-unverified": "reachability not verified",
    "experimental": "experimental",
    "research-tool": "research tool",
    "unmaintained-since": "unmaintained since {value}",
    "builds-or-executes-project": "builds or runs your project's tooling",
    "sends-data-to-service": "sends data to a service",
    "requires-account": "needs an account",
}
_KINDS = ("reachability", "advisory-list-only", "reachability-unverified")
GROUPS = {
    "reachability": "Open source: checks whether vulnerable code is used",
    "advisory-list": "Open source: advisory list only",
    "caution": "Open source, with caveats (experimental, research or unmaintained)",
    "commercial": "Commercial or hosted services",
}
DISPLAY_LANGUAGES = {
    "csharp": "C#",
    "cpp": "C/C++",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "php": "PHP",
}


@dataclass(frozen=True)
class ToolFlag:
    flag: str
    source_url: str
    checked_on: str
    value: str | None = None
    note: str | None = None

    @property
    def label(self) -> str:
        text = FLAG_LABELS[self.flag].format(value=self.value)
        return f"{text} ({self.note})" if self.note else text


@dataclass(frozen=True)
class ReachabilityTool:
    id: str
    name: str
    distribution: str
    ecosystems: tuple[str, ...]
    languages: tuple[str, ...]
    requires_manifests: tuple[str, ...]
    language_notes: tuple[tuple[str, tuple[str, ...]], ...]
    ecosystem_label: str
    maintainer: str
    homepage_url: str
    docs_url: str
    source_url: str | None
    license: str
    license_url: str | None
    privacy_url: str | None
    adds: tuple[str, ...]
    involves: tuple[str, ...]
    flags: tuple[ToolFlag, ...]
    commands: tuple[str, ...]
    checked_on: str

    @property
    def group(self) -> str:
        names = {item.flag for item in self.flags}
        if self.distribution == "commercial":
            return "commercial"
        if names & {"experimental", "research-tool", "unmaintained-since"}:
            return "caution"
        return "reachability" if "reachability" in names else "advisory-list"


@dataclass(frozen=True)
class RelevantTool:
    tool: ReachabilityTool
    covers: tuple[str, ...]
    language_ids: tuple[str, ...] = ()


def normalize_ecosystem(value: object) -> str:
    """Map dependency-inventory and OSV ecosystem spellings to one lowercase identifier."""
    text = str(value or "").strip().casefold()
    return _ALIASES.get(text, text)


def normalize_language(value: object) -> str:
    """Map a scanned-file language name to a lowercase identifier ("C#" becomes "csharp")."""
    text = str(value or "").strip().casefold()
    return _LANGUAGE_ALIASES.get(text, text)


def display_language(identifier: str) -> str:
    return DISPLAY_LANGUAGES.get(identifier, identifier.capitalize())


def _text(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > _MAX_TEXT
        or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in value)
    ):
        raise ValueError(_ERROR)
    return value


def _manifest_name(value: str) -> str:
    if "/" in value or "\\" in value or value != value.strip():
        raise ValueError(_ERROR)
    return value.casefold()


def _language_notes(value: object) -> tuple[tuple[str, tuple[str, ...]], ...]:
    if not isinstance(value, dict):
        raise ValueError(_ERROR)  # noqa: TRY004 - data-file schema error
    return tuple((normalize_language(_text(key)), _strings(notes)) for key, notes in value.items())


def _strings(value: object, *, minimum: int = 1) -> tuple[str, ...]:
    if not isinstance(value, list) or len(value) < minimum or len(value) > 20:
        raise ValueError(_ERROR)
    return tuple(_text(item) for item in value)


def _url(value: object, *, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    safe = _safe_url(value)
    if safe is None:
        raise ValueError(_ERROR)
    return safe


def _date(value: object) -> str:
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        raise ValueError(_ERROR)
    return value


def _flag(row: object) -> ToolFlag:
    if not isinstance(row, dict) or row.get("flag") not in FLAG_LABELS:
        raise ValueError(_ERROR)
    name = row["flag"]
    value = row.get("value")
    if name == "unmaintained-since":
        if not isinstance(value, str) or not _MONTH.fullmatch(value):
            raise ValueError(_ERROR)
    elif value is not None:
        raise ValueError(_ERROR)
    note = row.get("note")
    return ToolFlag(
        flag=name,
        source_url=_url(row.get("source_url")) or "",
        checked_on=_date(row.get("checked_on")),
        value=value,
        note=None if note is None else _text(note),
    )


def _tool(row: object) -> ReachabilityTool:
    if not isinstance(row, dict):
        raise ValueError(_ERROR)  # noqa: TRY004 - data-file schema error
    distribution = row.get("distribution")
    flags_raw = row.get("flags")
    if distribution not in {"open-source", "commercial"} or not isinstance(flags_raw, list):
        raise ValueError(_ERROR)
    flags = tuple(_flag(item) for item in flags_raw)
    names = [item.flag for item in flags]
    if len(set(names)) != len(names) or sum(name in _KINDS for name in names) != 1:
        raise ValueError(_ERROR)
    commands = row.get("commands")
    if not isinstance(commands, list):
        raise ValueError(_ERROR)  # noqa: TRY004 - data-file schema error
    return ReachabilityTool(
        id=_text(row.get("id")),
        name=_text(row.get("name")),
        distribution=distribution,
        ecosystems=tuple(normalize_ecosystem(item) for item in _strings(row.get("ecosystems"))),
        languages=tuple(normalize_language(item) for item in _strings(row.get("languages"))),
        requires_manifests=tuple(
            _manifest_name(item) for item in _strings(row.get("requires_manifests", []), minimum=0)
        ),
        language_notes=_language_notes(row.get("language_notes", {})),
        ecosystem_label=_text(row.get("ecosystem_label")),
        maintainer=_text(row.get("maintainer")),
        homepage_url=_url(row.get("homepage_url")) or "",
        docs_url=_url(row.get("docs_url")) or "",
        source_url=_url(row.get("source_url"), optional=True),
        license=_text(row.get("license")),
        license_url=_url(row.get("license_url"), optional=True),
        privacy_url=_url(row.get("privacy_url"), optional=True),
        adds=_strings(row.get("adds")),
        involves=_strings(row.get("involves")),
        flags=flags,
        commands=_strings(commands, minimum=0),
        checked_on=_date(row.get("checked_on")),
    )


def parse_reachability_catalog(raw: object) -> tuple[ReachabilityTool, ...]:
    """Validate a decoded catalog; raise ValueError (fail closed) on any deviation."""
    if (
        not isinstance(raw, dict)
        or raw.get("schema_version") != "2.0"
        or not isinstance(raw.get("tools"), list)
        or not raw["tools"]
    ):
        raise ValueError(_ERROR)
    _date(raw.get("verified_on"))
    tools = tuple(_tool(row) for row in raw["tools"])
    if len({tool.id for tool in tools}) != len(tools):
        raise ValueError(_ERROR)
    return tools


def _catalog_text() -> str:
    return resources.files("codespyglass").joinpath("data/reachability-tools-v1.json").read_text()


def load_reachability_catalog() -> tuple[ReachabilityTool, ...]:
    try:
        return parse_reachability_catalog(json.loads(_catalog_text()))
    except (OSError, ValueError, TypeError):
        raise ValueError(_ERROR) from None


def catalog_verified_on() -> str | None:
    """The date the catalog was last checked against the tools' own documentation."""
    try:
        value = json.loads(_catalog_text()).get("verified_on")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) and _DATE.fullmatch(value) else None


@dataclass(frozen=True)
class ScanSignals:
    ecosystems: frozenset[str]
    languages: frozenset[str]
    manifests: frozenset[str]


def _source_paths(row: Mapping[str, Any]) -> list[str]:
    values = [row.get("source_path")]
    extra = row.get("source_paths")
    if isinstance(extra, list):
        values.extend(extra)
    return [value for value in values if isinstance(value, str) and value]


def _project_languages(files: object) -> frozenset[str]:
    """Languages whose project-origin source reaches MIN_LANGUAGE_SHARE_PERCENT of all lines.

    Binary files and files the inventory classifies as anything but source code (generated,
    third-party, minified, configuration, documentation) never count towards a language, but
    their lines stay in the denominator. Rows without line counts weigh one line each.
    """
    if not isinstance(files, list):
        return frozenset()
    total = 0
    by_language: dict[str, int] = {}
    for row in files:
        if not isinstance(row, dict) or row.get("is_binary") is True:
            continue
        loc = row.get("loc")
        weight = loc if type(loc) is int and loc >= 0 else 1
        total += weight
        language = row.get("language")
        category = row.get("file_category", _COUNTED_CATEGORY)
        origin = row.get("source_origin", "project")
        if (
            isinstance(language, str)
            and category == _COUNTED_CATEGORY
            and origin in {"project", None}
        ):
            key = normalize_language(language)
            by_language[key] = by_language.get(key, 0) + weight
    return frozenset(
        name
        for name, lines in by_language.items()
        if total and lines * 100 >= total * MIN_LANGUAGE_SHARE_PERCENT
    )


def scan_signals(results: Mapping[str, Any]) -> ScanSignals:
    """Ecosystems, project languages and manifest file names a results payload contains.

    Ecosystems and manifest names (the file names of every recorded source path, lowercased)
    come from the dependency inventory and advisory records; languages come from the scanned
    files, see `_project_languages`.
    """
    ecosystems: set[str] = set()
    manifests: set[str] = set()
    for key in ("dependencies", "vulnerabilities"):
        rows = results.get(key)
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            if isinstance(row.get("ecosystem"), str):
                ecosystems.add(normalize_ecosystem(row["ecosystem"]))
            manifests.update(path.rsplit("/", 1)[-1].casefold() for path in _source_paths(row))
    return ScanSignals(
        frozenset(ecosystems), _project_languages(results.get("files")), frozenset(manifests)
    )


def relevant_reachability_tools(
    results: Mapping[str, Any], tools: tuple[ReachabilityTool, ...] | None = None
) -> tuple[RelevantTool, ...]:
    """Catalog entries that apply to the scan, grouped and in catalog order within each group.

    An entry that names `requires_manifests` applies only when one of those manifest or lockfile
    names (a `*` pattern is allowed) is in the dependency inventory or advisories. Otherwise it
    applies when the scan has a dependency or advisory in one of its ecosystems, or project
    source in one of its languages (see `MIN_LANGUAGE_SHARE_PERCENT`). Entries that do not apply are never shown; `covers`
    names only the scanned languages (or matched ecosystems) the entry applies to. An invalid
    catalog yields no entries.
    """
    if tools is None:
        try:
            tools = load_reachability_catalog()
        except ValueError:
            return ()
    signals = scan_signals(results)
    ecosystems, languages = signals.ecosystems, signals.languages
    found: list[RelevantTool] = []
    for tool in tools:
        if tool.requires_manifests and not any(
            fnmatchcase(name, pattern)
            for name in signals.manifests
            for pattern in tool.requires_manifests
        ):
            continue
        matched_languages = [name for name in tool.languages if name in languages]
        matched_ecosystems = [name for name in tool.ecosystems if name in ecosystems]
        if not matched_languages and not matched_ecosystems:
            continue
        covers = (
            tuple(sorted(display_language(name) for name in matched_languages))
            if matched_languages
            else tuple(sorted(matched_ecosystems))
        )
        found.append(RelevantTool(tool, covers, tuple(sorted(matched_languages))))
    order = {name: index for index, name in enumerate(GROUPS)}
    return tuple(sorted(found, key=lambda item: order[item.tool.group]))
