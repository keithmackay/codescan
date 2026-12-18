"""Direct and transitive dependency edges from lockfiles and manifests, read inertly.

Each supported file is read through the bounded no-follow source reader and parsed
with the standard library (pnpm through the existing bounded YAML event reader). No
package manager is run and nothing is fetched. Where a format does not record
dependency edges or which dependencies are direct, the graph says so instead of
inferring them.
"""

from __future__ import annotations

import json
import re
import tomllib
import xml.etree.ElementTree as ET
from collections import deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath
from typing import Any

from codespyglass.analyzers import pnpm
from codespyglass.analyzers.dependencies import MAX_LOCK_RECORDS, MAX_MANIFEST_BYTES, _yarn_split
from codespyglass.composition_graph import _read_source

MAX_EDGES = 2_000_000
MAX_PATH_LENGTH = 16
MAX_MEMBER_MANIFESTS = 500
KINDS = ("production", "development", "optional", "peer", "build", "project", "unspecified")
_NPM_GROUPS = {
    "dependencies": "production",
    "devDependencies": "development",
    "optionalDependencies": "optional",
    "peerDependencies": "peer",
}
_PY_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9_.-]*)")
_GEM_SPEC = re.compile(r"^ {4}([A-Za-z0-9_.-]+) \(([^)]+)\)$")
_GEM_DEP = re.compile(r"^ {6}([A-Za-z0-9_.-]+)(?: \(.*\))?$")
_GEM_ROOT = re.compile(r"^ {2}([A-Za-z0-9_.-]+)!?(?: \(.*\))?$")
_YARN_FIELD = re.compile(r"^  ([A-Za-z]+):? (.+?)\s*$")
_YARN_DEP = re.compile(r'^ {4}("[^"]+"|[^\s"]+?):?\s+"?([^"]*?)"?\s*$')
_GO_REQUIRE = re.compile(r"^\s*([^\s]+)\s+(v[^\s]+)")


def ecosystem_key(ecosystem: str) -> str:
    """One spelling per ecosystem for inventory and OSV records (``PyPI`` -> ``pypi``)."""
    value = ecosystem.strip().casefold()
    return {"packagist": "composer", "crates": "crates.io"}.get(value, value)


def name_key(ecosystem: str, name: str) -> str:
    """Registry-equivalent package names compare equal (PEP 503, crates `-`/`_`, NuGet case)."""
    system = ecosystem_key(ecosystem)
    if system == "pypi":
        return re.sub(r"[-_.]+", "-", name).lower()
    if system == "crates.io":
        return name.replace("-", "_").lower()
    if system in {"nuget", "composer", "npm"}:
        return name.casefold()
    return name


@dataclass
class LockGraph:
    """Packages, edges and direct roots for one lockfile or manifest."""

    lockfile: str
    ecosystem: str
    format: str
    edges_available: bool = True
    direct_known: bool = True
    nodes: dict[str, tuple[str, str, str]] = field(default_factory=dict)  # id -> key, name, ver
    edges: dict[str, set[str]] = field(default_factory=dict)
    roots: dict[str, set[str]] = field(default_factory=dict)  # direct node id -> kinds
    root_owners: dict[str, set[str]] = field(default_factory=dict)  # id -> manifest dirs
    indirect: set[str] = field(default_factory=set)  # transitive, but no path is recorded
    namespaces: dict[str, str] = field(default_factory=dict)  # PHP autoload prefix -> key
    note: str = ""
    error: str | None = None
    _reverse: dict[str, set[str]] | None = None
    _edge_count: int = 0

    @property
    def directory(self) -> str:
        return str(PurePosixPath(self.lockfile).parent)

    def node(self, name: str, version: str) -> str:
        key = name_key(self.ecosystem, name)
        identity = f"{key}@{version}"
        if identity not in self.nodes:
            if len(self.nodes) >= MAX_LOCK_RECORDS:
                raise ValueError("dependency graph exceeds the package record limit")
            self.nodes[identity] = (key, name, version)
        return identity

    def edge(self, source: str, target: str | None) -> None:
        if target is None or target == source:
            return
        children = self.edges.setdefault(source, set())
        if target not in children:
            self._edge_count += 1
            if self._edge_count > MAX_EDGES:
                raise ValueError("dependency graph exceeds the edge limit")
            children.add(target)

    def root(self, node: str | None, kind: str, owner: str) -> None:
        if node is None:
            return
        self.roots.setdefault(node, set()).add(kind if kind in KINDS else "unspecified")
        self.root_owners.setdefault(node, set()).add(owner)

    def find(self, ecosystem: str, name: str, version: str) -> set[str]:
        """Node ids for a package version; declared manifests fall back to the name."""
        if ecosystem_key(ecosystem) != self.ecosystem:
            return set()
        key = name_key(self.ecosystem, name)
        exact = f"{key}@{version}"
        if exact in self.nodes:
            return {exact}
        if self.format in _DECLARED_FORMATS:
            return {identity for identity, row in self.nodes.items() if row[0] == key}
        return set()

    def trace(self, targets: Iterable[str]) -> list[tuple[str, list[str]]]:
        """Every direct root that reaches a target, with one shortest path each.

        A reverse breadth-first search from the targets is cycle-safe and gives each
        root its shortest route; a root that is itself a target has a one-node path.
        """
        if self._reverse is None:
            self._reverse = {}
            for source, children in self.edges.items():
                for child in children:
                    self._reverse.setdefault(child, set()).add(source)
        successor: dict[str, str | None] = dict.fromkeys(targets)
        queue = deque(successor)
        while queue:
            current = queue.popleft()
            for parent in sorted(self._reverse.get(current, ())):
                if parent not in successor:
                    successor[parent] = current
                    queue.append(parent)
        found: list[tuple[str, list[str]]] = []
        for root in self.roots:
            if root not in successor:
                continue
            path = [root]
            while (step := successor[path[-1]]) is not None and len(path) < MAX_PATH_LENGTH:
                path.append(step)
            found.append((root, path))
        found.sort(key=lambda item: (len(item[1]), self.nodes[item[0]][1].casefold(), item[0]))
        return found


_DECLARED_FORMATS = frozenset({"requirements", "pyproject", "pom", "csproj", "go.mod"})


@dataclass(frozen=True)
class _Context:
    root: Path
    relative: str
    inventory: tuple[str, ...]

    @property
    def directory(self) -> str:
        return str(PurePosixPath(self.relative).parent)

    def sibling(self, name: str) -> str:
        return _join(self.directory, name)

    def read(self, relative: str) -> bytes:
        data = _read_source(self.root, relative, MAX_MANIFEST_BYTES)
        if len(data) > MAX_MANIFEST_BYTES or b"\x00" in data:
            raise ValueError("dependency file is binary or oversized")
        return data

    def text(self, relative: str) -> str:
        return self.read(relative).decode("utf-8-sig", errors="replace")

    def readable(self, relative: str) -> bool:
        """Inventoried files, or a manifest beside the lockfile (inventoried hidden folders)."""
        return relative in self.inventory or str(PurePosixPath(relative).parent) == self.directory

    def optional_json(self, relative: str) -> dict[str, Any] | None:
        """A sibling manifest that may legitimately be absent or unreadable."""
        if not self.readable(relative):
            return None
        try:
            data = json.loads(self.text(relative))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def optional_toml(self, relative: str) -> dict[str, Any] | None:
        if not self.readable(relative):
            return None
        try:
            return tomllib.loads(self.text(relative))
        except (OSError, ValueError):
            return None


def _join(*parts: str) -> str:
    return str(PurePosixPath(*[part for part in parts if part not in {"", "."}] or ["."]))


def _mapping(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


# npm ---------------------------------------------------------------------------------


def _package_lock(context: _Context) -> LockGraph:
    graph = LockGraph(context.relative, "npm", "package-lock")
    data = json.loads(context.text(context.relative))
    if not isinstance(data, dict):
        raise TypeError("package-lock must be an object")
    packages = data.get("packages")
    if not isinstance(packages, dict):
        graph.edges_available = graph.direct_known = False
        graph.note = "package-lock v1 has no packages tree; direct/transitive is unknown."
        return graph
    ids: dict[str, str] = {}
    for key, entry in packages.items():
        if not isinstance(entry, dict) or "node_modules/" not in key or entry.get("link"):
            continue
        version = entry.get("version")
        name = entry.get("name") if isinstance(entry.get("name"), str) else None
        if isinstance(version, str):
            ids[key] = graph.node(name or key.rsplit("node_modules/", 1)[-1], version)

    def resolve(base: str, name: str) -> str | None:
        # Node resolution: the nearest node_modules folder walking up from the dependent.
        while True:
            candidate = f"{base}/node_modules/{name}" if base else f"node_modules/{name}"
            if candidate in packages:
                return ids.get(candidate)
            if not base:
                return None
            index = base.rfind("/node_modules/")
            if index >= 0:
                base = base[:index]
            elif base.startswith("node_modules/"):
                base = ""
            else:
                base = base.rsplit("/", 1)[0] if "/" in base else ""

    for key, entry in packages.items():
        if not isinstance(entry, dict) or entry.get("link"):
            continue
        if key in ids:
            for group in ("dependencies", "optionalDependencies", "peerDependencies"):
                for name in _mapping(entry.get(group)):
                    graph.edge(ids[key], resolve(key, name))
        elif "node_modules/" not in key:  # the root project or a workspace member
            owner = _join(context.directory, key)
            for group, kind in _NPM_GROUPS.items():
                for name in _mapping(entry.get(group)):
                    graph.root(resolve(key, name), kind, owner)
    return graph


def _pnpm_lock(context: _Context) -> LockGraph:
    graph = LockGraph(context.relative, "npm", "pnpm-lock")
    for document in pnpm._documents(context.read(context.relative)):
        version = document.get("lockfileVersion")
        if not isinstance(version, str) or version not in pnpm.SUPPORTED_LOCKFILE_VERSIONS:
            raise ValueError("pnpm lockfile version is unavailable or unsupported")
        major = int(version.split(".", 1)[0])

        def reference(name: str, ref: object, major: int = major) -> str | None:
            if not isinstance(ref, str) or not ref:
                return None
            if kind := pnpm._non_registry_kind(ref):
                if kind in {"link", "workspace", "file", "directory"}:
                    return None  # first-party workspace or local folder
                return graph.node(name, kind + ":non-registry")
            alias = ref.startswith("npm:")
            ref = ref.removeprefix("npm:")
            plain = pnpm._without_context(ref, major)
            if pnpm._version(plain) and not alias:
                return graph.node(name, plain)
            target, resolved, _ = pnpm._key_coordinate(ref, 6 if alias else major)
            return graph.node(target, resolved)

        for section in ("packages", "snapshots"):
            for key, details in _mapping(document.get(section)).items():
                name, resolved, _ = pnpm._key_coordinate(key, major)
                source = graph.node(name, resolved)
                for group in ("dependencies", "optionalDependencies"):
                    for child, ref in _mapping(_mapping(details).get(group)).items():
                        graph.edge(source, reference(child, ref))
        importers = document.get("importers")
        projects = _mapping(importers) if isinstance(importers, dict) else {".": document}
        for importer, details in projects.items():
            owner = _join(context.directory, str(importer))
            for group, kind in _NPM_GROUPS.items():
                if group == "peerDependencies":
                    continue
                for name, value in _mapping(_mapping(details).get(group)).items():
                    ref = value.get("version") if isinstance(value, dict) else value
                    graph.root(reference(name, ref), kind, owner)
    return graph


def _yarn_blocks(text: str) -> list[tuple[list[str], dict[str, str], dict[str, str]]]:
    entries: list[tuple[list[str], dict[str, str], dict[str, str]]] = []
    in_dependencies = False
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            in_dependencies = False
            if line.rstrip().endswith(":"):
                headers = [
                    item.strip().strip("\"'")
                    for item in line.rstrip()[:-1].split(",")
                    if item.strip()
                ]
                entries.append((headers, {}, {}))
                if len(entries) > MAX_LOCK_RECORDS:
                    raise ValueError("yarn.lock exceeds the package record limit")
            continue
        if not entries:
            continue
        if indent == 2:
            label = line.strip().rstrip(":")
            in_dependencies = line.rstrip().endswith(":") and label in {
                "dependencies",
                "optionalDependencies",
            }
            if match := _YARN_FIELD.match(line):
                entries[-1][1].setdefault(match.group(1), match.group(2).strip().strip("\"'"))
        elif indent == 4 and in_dependencies and (match := _YARN_DEP.match(line)):
            entries[-1][2][match.group(1).strip('"')] = match.group(2)
    return entries


def _npm_manifest_roots(
    graph: LockGraph,
    manifest: Mapping[str, Any],
    owner: str,
    resolve: Callable[[str, str], list[str]],
) -> None:
    for group, kind in _NPM_GROUPS.items():
        for name, spec in _mapping(manifest.get(group)).items():
            for node in resolve(name, spec if isinstance(spec, str) else ""):
                graph.root(node, kind, owner)


def _workspace_members(context: _Context, manifest: Mapping[str, Any]) -> list[str]:
    patterns = manifest.get("workspaces")
    if isinstance(patterns, dict):
        patterns = patterns.get("packages")
    if not isinstance(patterns, list):
        return []
    members = []
    for path in context.inventory:
        if PurePosixPath(path).name != "package.json" or path == context.sibling("package.json"):
            continue
        directory = str(PurePosixPath(path).parent)
        relative = (
            directory
            if context.directory == "."
            else directory.removeprefix(context.directory + "/")
            if directory.startswith(context.directory + "/")
            else None
        )
        if relative and any(
            isinstance(pattern, str) and fnmatch(relative, pattern.rstrip("/"))
            for pattern in patterns
        ):
            members.append(path)
    return sorted(members)[:MAX_MEMBER_MANIFESTS]


def _yarn_lock(context: _Context) -> LockGraph:
    graph = LockGraph(context.relative, "npm", "yarn-lock")
    text = context.text(context.relative)
    berry = any(line.startswith("__metadata:") for line in text.splitlines())
    descriptors: dict[str, str] = {}
    by_name: dict[str, set[str]] = {}
    pending: list[tuple[str | None, dict[str, str], str | None]] = []
    for headers, fields, dependencies in _yarn_blocks(text):
        version = fields.get("version")
        if not headers or headers[0] == "__metadata" or version is None:
            continue
        workspace: str | None = None
        if berry:
            resolution = _yarn_split(fields.get("resolution", ""))
            if resolution is None:
                continue
            name, spec = resolution
            if spec.startswith("workspace:"):
                workspace = spec.removeprefix("workspace:")
        else:
            split = _yarn_split(headers[0])
            if split is None:
                continue
            name = split[0]
        node = None if workspace is not None else graph.node(name, version)
        if node is not None:
            by_name.setdefault(name, set()).add(node)
            for header in headers:
                descriptors[header] = node
        pending.append((node, dependencies, workspace))

    def resolve(name: str, spec: str) -> list[str]:
        for candidate in (f"{name}@{spec}", f"{name}@npm:{spec}"):
            if candidate in descriptors:
                return [descriptors[candidate]]
        options = by_name.get(name, set())
        return sorted(options) if len(options) == 1 else []

    for node, dependencies, workspace in pending:
        if node is not None:
            for name, spec in dependencies.items():
                for target in resolve(name, spec):
                    graph.edge(node, target)
        elif workspace is not None:
            owner = _join(context.directory, workspace)
            manifest = context.optional_json(_join(owner, "package.json"))
            if manifest is not None:
                _npm_manifest_roots(graph, manifest, owner, resolve)
            else:
                for name, spec in dependencies.items():
                    for target in resolve(name, spec):
                        graph.root(target, "unspecified", owner)
    if not berry:
        manifest = context.optional_json(context.sibling("package.json"))
        if manifest is None:
            graph.direct_known = False
            graph.note = "package.json beside yarn.lock was not readable; direct is unknown."
            return graph
        _npm_manifest_roots(graph, manifest, context.directory, resolve)
        for path in _workspace_members(context, manifest):
            member = context.optional_json(path)
            if member is not None:
                _npm_manifest_roots(graph, member, str(PurePosixPath(path).parent), resolve)
    return graph


# Rust and Python ----------------------------------------------------------------------


def _toml_packages(context: _Context) -> list[dict[str, Any]]:
    data = tomllib.loads(context.text(context.relative))
    packages = data.get("package", [])
    if not isinstance(packages, list) or len(packages) > MAX_LOCK_RECORDS:
        raise ValueError("lockfile package section is malformed or too large")
    return [package for package in packages if isinstance(package, dict)]


def _cargo_member_kinds(context: _Context) -> dict[str, dict[str, set[str]]]:
    """Member crate name -> dependency name -> kinds, from Cargo.toml dependency tables."""
    tables = {
        "dependencies": "production",
        "dev-dependencies": "development",
        "build-dependencies": "build",
    }
    prefix = "" if context.directory == "." else context.directory + "/"
    members: dict[str, dict[str, set[str]]] = {}
    sibling = context.sibling("Cargo.toml")
    manifests = [
        path
        for path in context.inventory
        if PurePosixPath(path).name == "Cargo.toml" and path.startswith(prefix) and path != sibling
    ][: MAX_MEMBER_MANIFESTS - 1]
    for path in [*manifests, sibling]:  # the lockfile's own manifest wins a name clash
        data = context.optional_toml(path)
        package = _mapping((data or {}).get("package"))
        if not data or not isinstance(package.get("name"), str):
            continue
        sections = [(data, table) for table in tables]
        sections += [
            (target, table)
            for target in _mapping(data.get("target")).values()
            if isinstance(target, dict)
            for table in tables
        ]
        kinds: dict[str, set[str]] = {}
        for container, table in sections:
            for alias, spec in _mapping(container.get(table)).items():
                real = spec.get("package") if isinstance(spec, dict) else None
                kinds.setdefault(name_key("crates.io", str(real or alias)), set()).add(
                    tables[table]
                )
        members[name_key("crates.io", package["name"])] = kinds
    return members


def _cargo_lock(context: _Context) -> LockGraph:
    graph = LockGraph(context.relative, "crates.io", "cargo-lock")
    packages = _toml_packages(context)
    by_name: dict[str, set[str]] = {}
    first_party: list[dict[str, Any]] = []
    ids: list[tuple[str, dict[str, Any]]] = []
    for package in packages:
        name, version = package.get("name"), package.get("version")
        if not isinstance(name, str) or not isinstance(version, str):
            continue
        if package.get("source") is None:
            first_party.append(package)
            continue
        node = graph.node(name, version)
        by_name.setdefault(name_key("crates.io", name), set()).add(node)
        ids.append((node, package))

    def resolve(reference: object) -> str | None:
        if not isinstance(reference, str):
            return None
        parts = reference.split(" ")
        key = name_key("crates.io", parts[0])
        if len(parts) > 1:
            identity = f"{key}@{parts[1]}"
            return identity if identity in graph.nodes else None
        options = by_name.get(key, set())
        return next(iter(options)) if len(options) == 1 else None

    for node, package in ids:
        for reference in package.get("dependencies") or []:
            graph.edge(node, resolve(reference))
    members = _cargo_member_kinds(context)
    for package in first_party:
        own = members.get(name_key("crates.io", str(package["name"])))
        for reference in package.get("dependencies") or []:
            target = resolve(reference)
            if target is None:
                continue
            kinds = (own or {}).get(graph.nodes[target][0]) or {"unspecified"}
            for kind in kinds:
                graph.root(target, kind, context.directory)
    return graph


def _uv_lock(context: _Context) -> LockGraph:
    graph = LockGraph(context.relative, "pypi", "uv-lock")
    packages = _toml_packages(context)
    by_name: dict[str, set[str]] = {}
    nodes: list[tuple[str, dict[str, Any]]] = []
    members: list[dict[str, Any]] = []
    for package in packages:
        name, version = package.get("name"), package.get("version")
        source = _mapping(package.get("source"))
        if not isinstance(name, str):
            continue
        if any(key in source for key in ("editable", "virtual", "directory", "path")):
            members.append(package)
            continue
        if isinstance(version, str):
            node = graph.node(name, version)
            by_name.setdefault(name_key("pypi", name), set()).add(node)
            nodes.append((node, package))

    def resolve(reference: object) -> list[str]:
        if not isinstance(reference, dict) or not isinstance(reference.get("name"), str):
            return []
        key = name_key("pypi", reference["name"])
        if isinstance(reference.get("version"), str):
            identity = f"{key}@{reference['version']}"
            return [identity] if identity in graph.nodes else []
        return sorted(by_name.get(key, set()))

    def groups(package: Mapping[str, Any]) -> Iterable[tuple[str, object]]:
        for reference in package.get("dependencies") or []:
            yield "production", reference
        for table, kind in (
            ("optional-dependencies", "optional"),
            ("dev-dependencies", "development"),
        ):
            for references in _mapping(package.get(table)).values():
                for reference in references if isinstance(references, list) else []:
                    yield kind, reference

    for node, package in nodes:
        for _, reference in groups(package):
            for target in resolve(reference):
                graph.edge(node, target)
    for package in members:
        source = _mapping(package.get("source"))
        location = next(
            (
                str(source[key])
                for key in ("editable", "virtual", "directory", "path")
                if key in source
            ),
            ".",
        )
        owner = _join(context.directory, location)
        for kind, reference in groups(package):
            for target in resolve(reference):
                graph.root(target, kind, owner)
    return graph


def _poetry_lock(context: _Context) -> LockGraph:
    graph = LockGraph(context.relative, "pypi", "poetry-lock")
    by_name: dict[str, set[str]] = {}
    nodes: list[tuple[str, dict[str, Any]]] = []
    for package in _toml_packages(context):
        name, version = package.get("name"), package.get("version")
        if isinstance(name, str) and isinstance(version, str):
            node = graph.node(name, version)
            by_name.setdefault(name_key("pypi", name), set()).add(node)
            nodes.append((node, package))
    for node, package in nodes:
        for name in _mapping(package.get("dependencies")):
            for target in by_name.get(name_key("pypi", name), ()):
                graph.edge(node, target)
    project = context.optional_toml(context.sibling("pyproject.toml"))
    if project is None:
        graph.direct_known = False
        graph.note = "pyproject.toml beside poetry.lock was not readable; direct is unknown."
        return graph

    def add(name: str, kind: str) -> None:
        if name_key("pypi", name) != "python":
            for target in by_name.get(name_key("pypi", name), ()):
                graph.root(target, kind, context.directory)

    poetry = _mapping(_mapping(project.get("tool")).get("poetry"))
    for name in _mapping(poetry.get("dependencies")):
        add(name, "production")
    for name in _mapping(poetry.get("dev-dependencies")):
        add(name, "development")
    for group, details in _mapping(poetry.get("group")).items():
        for name in _mapping(_mapping(details).get("dependencies")):
            add(name, "production" if group == "main" else "development")
    for requirement, kind in _pep621(project):
        add(requirement, kind)
    return graph


def _pep621(project: Mapping[str, Any]) -> Iterable[tuple[str, str]]:
    table = _mapping(project.get("project"))
    for requirement in table.get("dependencies") or []:
        if isinstance(requirement, str) and (match := _PY_NAME.match(requirement)):
            yield match.group(1), "production"
    for requirements in _mapping(table.get("optional-dependencies")).values():
        for requirement in requirements if isinstance(requirements, list) else []:
            if isinstance(requirement, str) and (match := _PY_NAME.match(requirement)):
                yield match.group(1), "optional"
    for requirements in _mapping(project.get("dependency-groups")).values():
        for requirement in requirements if isinstance(requirements, list) else []:
            if isinstance(requirement, str) and (match := _PY_NAME.match(requirement)):
                yield match.group(1), "development"


def _pyproject(context: _Context) -> LockGraph:
    graph = LockGraph(context.relative, "pypi", "pyproject", edges_available=False)
    data = tomllib.loads(context.text(context.relative))
    for name, kind in _pep621(data):
        graph.root(graph.node(name, "declared"), kind, context.directory)
    graph.note = "Declared dependencies are direct; a manifest has no transitive graph."
    return graph


def _requirements(context: _Context) -> LockGraph:
    """Plain lists are declared-only; pip-compile `# via` comments give the parents."""
    graph = LockGraph(context.relative, "pypi", "requirements")
    parents: dict[str, list[str]] = {}
    current: str | None = None
    in_via = False
    saw_via = False

    def via(node: str, value: str) -> None:
        nonlocal saw_via
        saw_via = True
        for item in value.split(","):
            item = item.strip()
            if item:
                parents.setdefault(node, []).append(item)

    for raw in context.text(context.relative).splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            comment = stripped[1:].strip()
            if current and comment.startswith("via"):
                in_via = True
                via(current, comment[3:])
            elif current and in_via and raw[:1].isspace():
                via(current, comment)
            else:
                in_via = False
            continue
        in_via = False
        requirement, _, inline = stripped.partition("#")
        match = _PY_NAME.match(requirement)
        if not match or requirement.startswith("-"):
            current = None
            continue
        pinned = re.search(r"===?\s*([^\s;,\\]+)", requirement)
        current = graph.node(match.group(1), pinned.group(1) if pinned else "declared")
        if inline.strip().startswith("via"):
            via(current, inline.strip()[3:])
    if not saw_via:
        graph.edges_available = graph.direct_known = False
        for node in graph.nodes:
            graph.root_owners.setdefault(node, set()).add(context.directory)
        graph.note = (
            "A plain requirements file lists packages without saying which are direct; "
            "direct/transitive is unknown (pip-compile `# via` comments are parsed when present)."
        )
        return graph
    by_name = {row[0]: identity for identity, row in graph.nodes.items()}
    for node in graph.nodes:
        for parent in parents.get(node, []):
            if parent.startswith(("-r", "-c")) or re.search(
                r"\((pyproject\.toml|setup\.(py|cfg))\)$", parent
            ):
                graph.root(node, "unspecified", context.directory)
            elif (match := _PY_NAME.match(parent)) and (
                source := by_name.get(name_key("pypi", match.group(1)))
            ):
                graph.edge(source, node)
    return graph


# Other ecosystems --------------------------------------------------------------------


def _go_mod(context: _Context) -> LockGraph:
    graph = LockGraph(context.relative, "go", "go.mod", edges_available=False)
    in_block = False
    for line in context.text(context.relative).splitlines():
        code, _, comment = line.partition("//")
        stripped = code.strip()
        if stripped.replace(" ", "") == "require(":
            in_block = True
            continue
        if in_block and stripped == ")":
            in_block = False
            continue
        candidate = stripped.removeprefix("require ")
        match = (
            _GO_REQUIRE.match(candidate)
            if in_block or line.strip().startswith("require ")
            else None
        )
        if match:
            node = graph.node(match.group(1), match.group(2))
            if comment.strip().startswith("indirect"):
                graph.indirect.add(node)
                graph.root_owners.setdefault(node, set()).add(context.directory)
            else:
                graph.root(node, "unspecified", context.directory)
    graph.note = (
        "go.mod marks indirect requirements but records no edges; the introducing module "
        "needs go.sum or `go mod graph`, which CodeSpyglass does not run."
    )
    return graph


def _nuget_lock(context: _Context) -> LockGraph:
    graph = LockGraph(context.relative, "nuget", "nuget-lock")
    data = json.loads(context.text(context.relative))
    frameworks = _mapping(_mapping(data).get("dependencies"))
    for packages in frameworks.values():
        ids: dict[str, str] = {}
        for name, details in _mapping(packages).items():
            details = _mapping(details)
            version = details.get("resolved") or details.get("version")
            if isinstance(version, str) or details.get("type") == "Project":
                ids[name.casefold()] = graph.node(name, str(version or "project"))
        for name, details in _mapping(packages).items():
            details = _mapping(details)
            node = ids.get(name.casefold())
            if node is None:
                continue
            for child in _mapping(details.get("dependencies")):
                graph.edge(node, ids.get(child.casefold()))
            if details.get("type") == "Direct":
                graph.root(node, "production", context.directory)
            elif details.get("type") == "Project":
                graph.root(node, "project", context.directory)
    return graph


def _declared_xml(context: _Context, ecosystem: str, label: str) -> LockGraph:
    graph = LockGraph(context.relative, ecosystem, label, edges_available=False)
    root = ET.fromstring(context.read(context.relative))
    for element in root.iter():
        tag = element.tag.split("}")[-1]
        if tag == "PackageReference":
            name = element.attrib.get("Include") or element.attrib.get("Update")
            if name:
                graph.root(graph.node(name, "declared"), "production", context.directory)
        elif tag == "dependency" and ecosystem == "maven":
            values = {child.tag.split("}")[-1]: (child.text or "").strip() for child in element}
            if not values.get("artifactId"):
                continue
            name = f"{values.get('groupId', '')}:{values['artifactId']}".lstrip(":")
            scope = values.get("scope", "compile").casefold()
            kind = (
                "optional"
                if values.get("optional", "").casefold() == "true"
                else "development"
                if scope == "test"
                else "production"
            )
            graph.root(graph.node(name, "declared"), kind, context.directory)
    graph.note = (
        "Declared dependencies are direct; transitive artifacts need build-tool resolution."
    )
    return graph


def _composer_lock(context: _Context) -> LockGraph:
    graph = LockGraph(context.relative, "composer", "composer-lock")
    data = _mapping(json.loads(context.text(context.relative)))
    by_name: dict[str, str] = {}
    entries: list[tuple[str, dict[str, Any]]] = []
    for section in ("packages", "packages-dev"):
        for package in data.get(section) or []:
            package = _mapping(package)
            name, version = package.get("name"), package.get("version")
            if isinstance(name, str) and isinstance(version, str):
                node = graph.node(name, version)
                by_name[name.casefold()] = node
                entries.append((node, package))
                for style in ("psr-4", "psr-0"):
                    for prefix in _mapping(_mapping(package.get("autoload")).get(style)):
                        cleaned = prefix.strip("\\").replace("\\", ".")
                        if cleaned:
                            graph.namespaces[cleaned] = name.casefold()
    for node, package in entries:
        for name in _mapping(package.get("require")):
            graph.edge(node, by_name.get(name.casefold()) if "/" in name else None)
    manifest = context.optional_json(context.sibling("composer.json"))
    if manifest is None:
        graph.direct_known = False
        graph.note = "composer.json beside composer.lock was not readable; direct is unknown."
        return graph
    for group, kind in (("require", "production"), ("require-dev", "development")):
        for name in _mapping(manifest.get(group)):
            graph.root(by_name.get(name.casefold()), kind, context.directory)
    return graph


def _gemfile_lock(context: _Context) -> LockGraph:
    graph = LockGraph(context.relative, "rubygems", "gemfile-lock")
    by_name: dict[str, str] = {}
    pending: list[tuple[str, str]] = []
    roots: list[str] = []
    section = ""
    current: str | None = None
    for line in context.text(context.relative).splitlines():
        if line and not line.startswith(" "):
            section, current = line.strip(), None
            continue
        if section == "DEPENDENCIES":
            if match := _GEM_ROOT.match(line):
                roots.append(match.group(1))
            continue
        if match := _GEM_SPEC.match(line):
            current = graph.node(match.group(1), match.group(2))
            by_name[match.group(1)] = current
        elif current and (match := _GEM_DEP.match(line)):
            pending.append((current, match.group(1)))
    for source, name in pending:
        graph.edge(source, by_name.get(name))
    for name in roots:
        graph.root(by_name.get(name), "unspecified", context.directory)
    return graph


_FORMATS: dict[str, Callable[[_Context], LockGraph]] = {
    "package-lock.json": _package_lock,
    "pnpm-lock.yaml": _pnpm_lock,
    "yarn.lock": _yarn_lock,
    "cargo.lock": _cargo_lock,
    "uv.lock": _uv_lock,
    "poetry.lock": _poetry_lock,
    "pyproject.toml": _pyproject,
    "requirements.txt": _requirements,
    "go.mod": _go_mod,
    "packages.lock.json": _nuget_lock,
    "composer.lock": _composer_lock,
    "gemfile.lock": _gemfile_lock,
    "pom.xml": lambda context: _declared_xml(context, "maven", "pom"),
}
_ECOSYSTEMS = {
    "package-lock.json": "npm",
    "pnpm-lock.yaml": "npm",
    "yarn.lock": "npm",
    "cargo.lock": "crates.io",
    "uv.lock": "pypi",
    "poetry.lock": "pypi",
    "pyproject.toml": "pypi",
    "requirements.txt": "pypi",
    "go.mod": "go",
    "packages.lock.json": "nuget",
    "composer.lock": "composer",
    "gemfile.lock": "rubygems",
    "pom.xml": "maven",
}


def build_lock_graph(root: Path, relative: str, inventory: Sequence[str]) -> LockGraph | None:
    """Parse one supported file; failures are recorded on the graph, never raised."""
    name = PurePosixPath(relative).name.lower()
    context = _Context(root, relative, tuple(inventory))
    if name.endswith(".csproj"):
        parser: Callable[[_Context], LockGraph] = lambda c: _declared_xml(c, "nuget", "csproj")
        ecosystem = "nuget"
    elif name in _FORMATS:
        parser, ecosystem = _FORMATS[name], _ECOSYSTEMS[name]
    else:
        return None
    try:
        return parser(context)
    except (OSError, ValueError, TypeError, KeyError, ET.ParseError, RecursionError) as exc:
        return LockGraph(
            relative,
            ecosystem,
            name,
            edges_available=False,
            direct_known=False,
            error=f"unable to read dependency edges ({type(exc).__name__})",
        )
