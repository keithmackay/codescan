"""Map external import specifiers to inventoried package names, per ecosystem.

An import shows that a file uses a package; it does not show that the file calls a
vulnerable function. Matching is deliberately conservative: exact registry names
first, then a small curated Python table, then (for namespace languages) a labelled
"likely" namespace-prefix match. Anything else is reported as not matched rather
than guessed.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from pathlib import PurePosixPath
from typing import Any

from codespyglass.analyzers.lock_graph import name_key
from codespyglass.insights.module_graph import ExternalImport

PYTHON_NAMES_FILE = "data/python-import-names-v1.json"
FAMILY_ECOSYSTEM = {
    "rust": "crates.io",
    "python": "pypi",
    "javascript": "npm",
    "go": "go",
    "csharp": "nuget",
    "jvm": "maven",
    "php": "composer",
}
EXACT, MAPPED, NAMESPACE = "exact", "mapped", "namespace-prefix"
CONFIDENCE_LABELS = {
    EXACT: "exact name",
    MAPPED: "known import-name mapping",
    NAMESPACE: "likely (namespace prefix)",
}
MAX_UNMATCHED_EXAMPLES = 10

BUILTIN = "standard library, runtime or platform namespace"
LOCAL = "relative, alias or virtual import not resolved in the project"
NOT_INVENTORIED = "not in the inventoried dependencies"
NO_INVENTORY = "no inventoried dependencies for this ecosystem"
AMBIGUOUS = "namespace matches several inventoried artifacts"
URL_IMPORT = "URL import"

NODE_BUILTINS = frozenset(
    [
        "assert",
        "async_hooks",
        "buffer",
        "child_process",
        "cluster",
        "console",
        "constants",
        "crypto",
        "dgram",
        "diagnostics_channel",
        "dns",
        "domain",
        "events",
        "fs",
        "http",
        "http2",
        "https",
        "inspector",
        "module",
        "net",
        "os",
        "path",
        "perf_hooks",
        "process",
        "punycode",
        "querystring",
        "readline",
        "repl",
        "stream",
        "string_decoder",
        "sys",
        "timers",
        "tls",
        "trace_events",
        "tty",
        "url",
        "util",
        "v8",
        "vm",
        "wasi",
        "worker_threads",
        "zlib",
        "test",
        "sqlite",
    ]
)
_RUST_BUILTIN = frozenset({"std", "core", "alloc", "proc_macro", "test"})
_CS_PLATFORM = frozenset({"system", "microsoft", "windows"})
_JVM_PLATFORM = ("java.", "javax.", "jdk.", "kotlin.", "scala.", "sun.", "android.", "dalvik.")


@dataclass(frozen=True)
class PackageImport:
    """One file importing one inventoried package (no source text)."""

    path: str
    ecosystem: str
    package: str  # registry-normalized name key
    line: int
    confidence: str
    type_only: bool = False


@dataclass
class PackageIndex:
    """What the scan inventoried, in the forms each ecosystem's matcher needs."""

    names: dict[str, dict[str, str]] = field(default_factory=dict)  # eco -> key -> display
    php_namespaces: dict[str, str] = field(default_factory=dict)  # prefix -> composer key
    rust_renames: dict[str, dict[str, str]] = field(default_factory=dict)  # crate dir -> map
    rust_local: frozenset[str] = frozenset()  # names of the project's own Rust modules

    @classmethod
    def from_inventory(
        cls,
        dependencies: Iterable[Mapping[str, Any]],
        *,
        php_namespaces: Mapping[str, str] | None = None,
        rust_renames: Mapping[str, Mapping[str, str]] | None = None,
        rust_local: Iterable[str] = (),
    ) -> PackageIndex:
        index = cls(
            php_namespaces=dict(php_namespaces or {}),
            rust_renames={key: dict(value) for key, value in (rust_renames or {}).items()},
            rust_local=frozenset(rust_local),
        )
        for row in dependencies:
            ecosystem, name = str(row.get("ecosystem") or ""), str(row.get("name") or "")
            if ecosystem and name:
                system = ecosystem.casefold()
                index.names.setdefault(system, {}).setdefault(name_key(system, name), name)
        return index


@cache
def python_import_names() -> dict[str, tuple[str, ...]]:
    raw = json.loads(resources.files("codespyglass").joinpath(PYTHON_NAMES_FILE).read_text("utf-8"))
    return {
        str(name): tuple(str(item) for item in targets)
        for name, targets in raw["mappings"].items()
        if isinstance(targets, list)
    }


_STDLIB = frozenset(sys.stdlib_module_names) | {"__future__", "__main__"}


@dataclass
class _Outcome:
    keys: list[str] = field(default_factory=list)
    confidence: str = EXACT
    reason: str | None = None  # an ignored or unmatched reason when keys is empty
    ignored: bool = False
    silent: bool = False  # a Rust qualified path that matched nothing: not an import claim


class ImportMatcher:
    def __init__(self, index: PackageIndex) -> None:
        self.index = index
        self.maven_groups: dict[str, list[str]] = {}
        for key in index.names.get("maven", {}):
            group, _, _ = key.partition(":")
            self.maven_groups.setdefault(group, []).append(key)
        self.composer_vendors: dict[str, list[str]] = {}
        for key in index.names.get("composer", {}):
            vendor = key.partition("/")[0].replace("-", "")
            self.composer_vendors.setdefault(vendor, []).append(key)

    def _names(self, ecosystem: str) -> dict[str, str]:
        return self.index.names.get(ecosystem, {})

    def _missing(self, ecosystem: str) -> _Outcome:
        return _Outcome(reason=NOT_INVENTORIED if self._names(ecosystem) else NO_INVENTORY)

    def match(self, item: ExternalImport) -> _Outcome:
        family = item.family
        if family == "python":
            return self._python(item.spec)
        if family == "javascript":
            return self._javascript(item.spec)
        if family == "rust":
            return self._rust(item)
        if family == "go":
            return self._go(item.spec)
        if family == "csharp":
            return self._csharp(item.spec)
        if family == "jvm":
            return self._jvm(item.spec)
        return self._php(item.spec)

    def _python(self, spec: str) -> _Outcome:
        if spec.startswith(".") or not spec:
            return _Outcome(reason=LOCAL, ignored=True)
        parts = spec.split(".")
        if parts[0] in _STDLIB:
            return _Outcome(reason=BUILTIN, ignored=True)
        names = self._names("pypi")
        for size in range(len(parts), 0, -1):
            key = name_key("pypi", ".".join(parts[:size]))
            if key in names:
                return _Outcome([key])
        table = python_import_names()
        for size in range(len(parts), 0, -1):
            targets = table.get(".".join(parts[:size]))
            if targets:
                keys = [
                    name_key("pypi", item) for item in targets if name_key("pypi", item) in names
                ]
                if keys:
                    return _Outcome(list(dict.fromkeys(keys)), MAPPED)
        return self._missing("pypi")

    def _javascript(self, spec: str) -> _Outcome:
        if spec.startswith((".", "/", "@/", "~", "#")) or spec in {"@", ""}:
            return _Outcome(reason=LOCAL, ignored=True)
        if "://" in spec or spec.startswith(("data:", "http:", "https:")):
            return _Outcome(reason=URL_IMPORT)
        if spec.startswith("node:") or spec.split("/")[0] in NODE_BUILTINS:
            return _Outcome(reason=BUILTIN, ignored=True)
        if ":" in spec:  # bundler or runtime virtual modules such as `virtual:` or `bun:`
            return _Outcome(reason=LOCAL, ignored=True)
        segments = spec.split("/")
        name = "/".join(segments[:2]) if spec.startswith("@") else segments[0]
        key = name_key("npm", name)
        return _Outcome([key]) if key in self._names("npm") else self._missing("npm")

    def _rust(self, item: ExternalImport) -> _Outcome:
        head = item.spec.split("::", 1)[0].lstrip(":")
        if head in _RUST_BUILTIN:
            return _Outcome(reason=BUILTIN, ignored=True, silent=item.inline)
        if head in {"", "crate", "self", "super", "Self"}:
            return _Outcome(reason=LOCAL, ignored=True, silent=item.inline)
        renames: Mapping[str, str] = {}
        for parent in PurePosixPath(item.path).parents:
            if str(parent) in self.index.rust_renames:
                renames = self.index.rust_renames[str(parent)]
                break
        key = name_key("crates.io", renames.get(head, head))
        if key in self._names("crates.io"):
            return _Outcome([key], MAPPED if head in renames else EXACT)
        if head in self.index.rust_local:
            return _Outcome(reason=LOCAL, ignored=True, silent=item.inline)
        outcome = self._missing("crates.io")
        outcome.silent = item.inline
        return outcome

    def _go(self, spec: str) -> _Outcome:
        if "." not in spec.split("/", 1)[0]:
            return _Outcome(reason=BUILTIN, ignored=True)
        best = max(
            (key for key in self._names("go") if spec == key or spec.startswith(key + "/")),
            key=len,
            default=None,
        )
        return _Outcome([best]) if best else self._missing("go")

    def _csharp(self, spec: str) -> _Outcome:
        parts = spec.split(".")
        names = self._names("nuget")
        for size in range(len(parts), 0, -1):
            key = ".".join(parts[:size]).casefold()
            if key in names:
                return _Outcome([key], NAMESPACE)
        if parts[0].casefold() in _CS_PLATFORM:
            return _Outcome(reason=BUILTIN, ignored=True)
        return self._missing("nuget")

    def _jvm(self, spec: str) -> _Outcome:
        parts = spec.split(".")
        for size in range(len(parts), 0, -1):
            group = ".".join(parts[:size])
            artifacts = self.maven_groups.get(group)
            if not artifacts:
                continue
            if len(artifacts) == 1:
                return _Outcome(list(artifacts), NAMESPACE)
            rest = {part.casefold() for part in parts[size:]}
            group_tokens = {part.casefold() for part in parts[:size]}
            chosen = [
                key
                for key in artifacts
                if any(
                    token in rest
                    for token in key.partition(":")[2].casefold().split("-")
                    if len(token) > 2 and token not in group_tokens
                )
            ]
            if len(chosen) == 1:
                return _Outcome(chosen, NAMESPACE)
            return _Outcome(reason=AMBIGUOUS)
        if spec.startswith(_JVM_PLATFORM):
            return _Outcome(reason=BUILTIN, ignored=True)
        return self._missing("maven")

    def _php(self, spec: str) -> _Outcome:
        parts = [part for part in spec.split(".") if part]
        if len(parts) < 2:
            return _Outcome(reason=BUILTIN, ignored=True)  # global classes such as Exception
        for size in range(len(parts), 0, -1):
            key = self.index.php_namespaces.get(".".join(parts[:size]))
            if key and key in self._names("composer"):
                return _Outcome([key], NAMESPACE)
        candidates = self.composer_vendors.get(parts[0].casefold().replace("-", ""), [])
        if len(candidates) > 1:
            later = {part.casefold() for part in parts[1:]}
            candidates = [
                key for key in candidates if key.partition("/")[2].replace("-", "") in later
            ]
        if len(candidates) == 1:
            return _Outcome(candidates, NAMESPACE)
        return _Outcome(reason=AMBIGUOUS) if candidates else self._missing("composer")


def map_imports(
    externals: Sequence[ExternalImport], index: PackageIndex
) -> tuple[list[PackageImport], dict[str, dict[str, Any]]]:
    """Return matched (file, package) usages and per-ecosystem coverage counts."""
    matcher = ImportMatcher(index)
    found: list[PackageImport] = []
    coverage: dict[str, dict[str, Any]] = {}
    unmatched_names: dict[str, Counter[str]] = {}
    for item in externals:
        ecosystem = FAMILY_ECOSYSTEM.get(item.family)
        if ecosystem is None:
            continue
        outcome = matcher.match(item)
        if outcome.silent:
            continue
        row = coverage.setdefault(
            ecosystem,
            {
                "imports_seen": 0,
                "matched": {EXACT: 0, MAPPED: 0, NAMESPACE: 0},
                "ignored": {},
                "unmatched": 0,
                "unmatched_reasons": {},
            },
        )
        row["imports_seen"] += 1
        if outcome.keys:
            row["matched"][outcome.confidence] += 1
            found.extend(
                PackageImport(
                    item.path, ecosystem, key, item.line, outcome.confidence, item.type_only
                )
                for key in outcome.keys
            )
        elif outcome.ignored:
            reason = outcome.reason or BUILTIN
            row["ignored"][reason] = row["ignored"].get(reason, 0) + 1
        else:
            reason = outcome.reason or NOT_INVENTORIED
            row["unmatched"] += 1
            row["unmatched_reasons"][reason] = row["unmatched_reasons"].get(reason, 0) + 1
            unmatched_names.setdefault(ecosystem, Counter())[_top_name(item)] += 1
    for ecosystem, names in unmatched_names.items():
        coverage[ecosystem]["top_unmatched"] = [
            [name, count] for name, count in names.most_common(MAX_UNMATCHED_EXAMPLES)
        ]
    return found, coverage


def _top_name(item: ExternalImport) -> str:
    """A package-level label for an unmatched import (never a full statement)."""
    spec = item.spec[:120]
    if item.family == "javascript":
        segments = spec.split("/")
        return "/".join(segments[:2]) if spec.startswith("@") else segments[0]
    if item.family == "rust":
        return spec.split("::", 1)[0]
    if item.family == "go":
        return "/".join(spec.split("/")[:3])
    return ".".join(spec.split(".")[:2] if item.family != "python" else spec.split(".")[:1])
