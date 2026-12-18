"""Offline parsing of common dependency manifests and lockfiles."""

from __future__ import annotations

import json
import re
import tomllib
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from codespyglass.analyzers.pnpm import parse_pnpm_lock
from codespyglass.file_classification import counts_as_team_code
from codespyglass.languages.source_origin import is_declared_vendored
from codespyglass.scope import scoped_files

MAX_MANIFEST_BYTES = 20 * 1024 * 1024
PYTHON_REQUIREMENT = re.compile(
    r"^\s*([A-Za-z0-9_.-]+)(?:\[[^]]+\])?\s*((?:===|==|~=|!=|<=|>=|<|>).+?)\s*$"
)
GO_REQUIRE = re.compile(r"^\s*([^\s]+)\s+(v[^\s]+)")
GEM_SPEC = re.compile(r"^    ([A-Za-z0-9_.-]+) \(([^)]+)\)$")


@dataclass(frozen=True, order=True)
class Dependency:
    ecosystem: str
    name: str
    version: str
    source_path: str
    version_kind: str = "resolved"
    source_paths: tuple[str, ...] = ()
    # "vendored" when every source manifest is under a folder declared with --vendored.
    origin: str = "first_party"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _requirements(path: Path, relative: str) -> list[Dependency]:
    found: list[Dependency] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        candidate = line.split(";", 1)[0].strip()
        match = PYTHON_REQUIREMENT.match(candidate)
        if match and not line.lstrip().startswith("#"):
            found.append(Dependency("pypi", match.group(1), match.group(2), relative, "declared"))
    return found


def _json_object(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError("expected a JSON object")
    return data


def _package_lock(path: Path, relative: str) -> list[Dependency]:
    data = _json_object(path)
    packages = data.get("packages", {})
    legacy_dependencies = data.get("dependencies")
    if not isinstance(packages, dict):
        raise TypeError("package-lock packages must be an object")
    if legacy_dependencies is not None and not isinstance(legacy_dependencies, dict):
        raise TypeError("package-lock dependencies must be an object")
    if "packages" not in data and legacy_dependencies is None:
        raise TypeError("package-lock has no supported package section")
    found = []
    for lock_path, entry in packages.items():
        if (
            not lock_path
            or not isinstance(entry, dict)
            or not isinstance(entry.get("version"), str)
        ):
            continue
        marker = "node_modules/"
        if marker not in lock_path:
            continue
        name = lock_path.rsplit(marker, 1)[-1]
        if name:
            found.append(Dependency("npm", name, entry["version"], relative))
    if not found:
        pending = [legacy_dependencies]
        while pending:
            dependencies = pending.pop()
            if not isinstance(dependencies, dict):
                continue
            for name, entry in dependencies.items():
                if not isinstance(entry, dict):
                    continue
                version = entry.get("version")
                if isinstance(name, str) and isinstance(version, str):
                    found.append(Dependency("npm", name, version, relative))
                pending.append(entry.get("dependencies"))
    return found


def _go_mod(path: Path, relative: str) -> list[Dependency]:
    found = []
    in_block = False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.split("//", 1)[0].strip()
        if stripped.replace(" ", "") == "require(":
            in_block = True
            continue
        if in_block and stripped == ")":
            in_block = False
            continue
        candidate = stripped
        candidate = candidate.removeprefix("require ")
        match = (
            GO_REQUIRE.match(candidate)
            if (in_block or line.strip().startswith("require "))
            else None
        )
        if match:
            found.append(Dependency("go", match.group(1), match.group(2), relative))
    return found


def _toml(path: Path, relative: str) -> list[Dependency]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    found: list[Dependency] = []
    project = data.get("project", {})
    if isinstance(project, dict):
        requirements = project.get("dependencies", [])
        if isinstance(requirements, list):
            for requirement in requirements:
                if not isinstance(requirement, str):
                    continue
                match = PYTHON_REQUIREMENT.match(requirement)
                if match:
                    found.append(
                        Dependency("pypi", match.group(1), match.group(2), relative, "declared")
                    )
    optional = project.get("optional-dependencies", {})
    if isinstance(optional, dict):
        for requirements in optional.values():
            if not isinstance(requirements, list):
                continue
            for requirement in requirements:
                if isinstance(requirement, str):
                    match = PYTHON_REQUIREMENT.match(requirement)
                    if match:
                        found.append(
                            Dependency("pypi", match.group(1), match.group(2), relative, "declared")
                        )
    packages = data.get("package", [])
    if isinstance(packages, list):
        for package in packages:
            if not isinstance(package, dict):
                continue
            name, version = package.get("name"), package.get("version")
            if isinstance(name, str) and isinstance(version, str):
                found.append(Dependency("pypi", name, version, relative))
    return found


def _composer_lock(path: Path, relative: str) -> list[Dependency]:
    data = _json_object(path)
    if "packages" not in data and "packages-dev" not in data:
        raise TypeError("composer lock has no package sections")
    found = []
    for section in ("packages", "packages-dev"):
        packages = data.get(section, [])
        if not isinstance(packages, list):
            raise TypeError(f"composer lock {section} must be an array")
        for package in packages:
            if not isinstance(package, dict):
                continue
            name, version = package.get("name"), package.get("version")
            if isinstance(name, str) and isinstance(version, str):
                found.append(Dependency("composer", name, version, relative))
    return found


def _nuget_packages_lock(path: Path, relative: str) -> list[Dependency]:
    data = _json_object(path)
    found: list[Dependency] = []
    frameworks = data.get("dependencies", {})
    if not isinstance(frameworks, dict):
        raise TypeError("NuGet lock dependencies must be an object")
    for packages in frameworks.values():
        if not isinstance(packages, dict):
            continue
        for name, details in packages.items():
            if not isinstance(details, dict):
                continue
            version = details.get("resolved")
            if isinstance(name, str) and isinstance(version, str):
                found.append(Dependency("nuget", name, version, relative))
    return found


def _gemfile_lock(path: Path, relative: str) -> list[Dependency]:
    found = []
    in_specs = False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip() == "specs:":
            in_specs = True
            continue
        if line and not line.startswith(" "):
            in_specs = False
        match = GEM_SPEC.match(line) if in_specs else None
        if match:
            found.append(Dependency("rubygems", match.group(1), match.group(2), relative))
    return found


def _xml_dependencies(path: Path, relative: str, ecosystem: str) -> list[Dependency]:
    root = ET.parse(path).getroot()
    found = []
    for element in root.iter():
        if element.tag.split("}")[-1] == "PackageReference":
            name = element.attrib.get("Include") or element.attrib.get("Update")
            version = element.attrib.get("Version")
            if version is None:
                version_element = next(
                    (child for child in element if child.tag.split("}")[-1] == "Version"), None
                )
                version = version_element.text if version_element is not None else None
            if name and version:
                found.append(Dependency(ecosystem, name, version, relative, "declared"))
        elif element.tag.split("}")[-1] == "dependency":
            values = {
                child.tag.split("}")[-1]: child.text
                for child in element
                if child.tag.split("}")[-1] in {"groupId", "artifactId", "version"}
            }
            artifact, version = values.get("artifactId"), values.get("version")
            if artifact and version:
                name = f"{values.get('groupId', '')}:{artifact}".lstrip(":")
                found.append(Dependency(ecosystem, name, version, relative, "declared"))
    return found


MAX_LOCK_RECORDS = 100_000
MAX_COORDINATE_CHARS = 16_384
_CRATES_IO_SOURCES = frozenset(
    {"registry+https://github.com/rust-lang/crates.io-index", "sparse+https://index.crates.io/"}
)
_PYPI_REGISTRY = "https://pypi.org/simple"
_YARN_V1_REGISTRIES = (
    "https://registry.yarnpkg.com/",
    "https://registry.npmjs.org/",
)
_YARN_FIELD = re.compile(r"^  ([A-Za-z]+):? (.+?)\s*$")


def _lock_record(
    ecosystem: str, name: Any, version: Any, relative: str, kind: str = "resolved"
) -> Dependency | None:
    """Validate one lockfile coordinate; unusable or oversized values are not guessed."""
    if not isinstance(name, str) or not isinstance(version, str) or not name or not version:
        return None
    if len(name) > MAX_COORDINATE_CHARS or len(version) > MAX_COORDINATE_CHARS:
        raise ValueError("lockfile coordinate exceeds size limit")
    return Dependency(ecosystem, name, version, relative, kind)


def _lock_packages(path: Path, label: str) -> list[dict[str, Any]]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    packages = data.get("package", [])
    if not isinstance(packages, list):
        raise TypeError(f"{label} package section must be an array")
    if len(packages) > MAX_LOCK_RECORDS:
        raise ValueError(f"{label} exceeds the package record limit")
    return [package for package in packages if isinstance(package, dict)]


def _cargo_lock(path: Path, relative: str) -> list[Dependency]:
    """Registry crates only; path/workspace crates are first-party and omitted."""
    found = []
    for package in _lock_packages(path, "Cargo.lock"):
        source = package.get("source")
        if source is None:
            continue
        if isinstance(source, str) and source in _CRATES_IO_SOURCES:
            record = _lock_record(
                "crates.io", package.get("name"), package.get("version"), relative
            )
        else:
            kind = "git" if isinstance(source, str) and source.startswith("git+") else "custom"
            record = _lock_record(
                "crates.io",
                package.get("name"),
                f"{kind}:non-registry" if package.get("version") else None,
                relative,
                "non_registry",
            )
        if record is not None:
            found.append(record)
    return found


def _uv_lock(path: Path, relative: str) -> list[Dependency]:
    """PyPI registry packages only; editable/virtual/directory entries are first-party."""
    found = []
    for package in _lock_packages(path, "uv.lock"):
        source = package.get("source")
        if not isinstance(source, dict):
            continue
        registry = source.get("registry")
        if isinstance(registry, str) and registry.rstrip("/") == _PYPI_REGISTRY:
            record = _lock_record("pypi", package.get("name"), package.get("version"), relative)
        elif any(key in source for key in ("editable", "virtual", "directory", "path")):
            continue
        else:
            kind = "git" if "git" in source else "custom"
            record = _lock_record(
                "pypi",
                package.get("name"),
                f"{kind}:non-registry" if package.get("version") else None,
                relative,
                "non_registry",
            )
        if record is not None:
            found.append(record)
    return found


def _yarn_split(descriptor: str) -> tuple[str, str] | None:
    """Split ``name@range`` (scoped names keep their leading ``@``)."""
    value = descriptor.strip().strip("\"'")
    index = value.find("@", 1)
    return (value[:index], value[index + 1 :]) if index > 0 else None


def _yarn_kind(spec: str) -> str:
    protocol = spec.split(":", 1)[0].lower() if ":" in spec else ""
    if (
        protocol in {"git", "github", "gitlab", "bitbucket", "ssh"}
        or spec.startswith("git")
        or spec.split("#", 1)[0].endswith(".git")
    ):
        return "git"
    if protocol in {"http", "https"}:
        return "tarball"
    if protocol in {"file", "link", "portal", "exec"}:
        return "file"
    return "custom"


def _yarn_entries(text: str) -> list[tuple[list[str], dict[str, str]]]:
    entries: list[tuple[list[str], dict[str, str]]] = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            if line.rstrip().endswith(":"):
                headers = [item for item in line.rstrip()[:-1].split(",") if item.strip()]
                entries.append((headers, {}))
            continue
        field = _YARN_FIELD.match(line)
        if field and entries:
            entries[-1][1].setdefault(field.group(1), field.group(2).strip().strip("\"'"))
    if len(entries) > MAX_LOCK_RECORDS:
        raise ValueError("yarn.lock exceeds the package record limit")
    return entries


def _yarn_lock(path: Path, relative: str) -> list[Dependency]:
    """Classic v1 and Berry (v2+) lockfiles; only npm-registry entries are queried."""
    text = path.read_text(encoding="utf-8", errors="replace")
    berry = any(line.startswith("__metadata:") for line in text.splitlines())
    if not berry and "yarn lockfile v1" not in text[:1024]:
        raise TypeError("unsupported or malformed yarn.lock")
    found = []
    for headers, fields in _yarn_entries(text):
        version = fields.get("version")
        if version is None or not headers or headers[0].strip().strip("\"'") == "__metadata":
            continue
        if berry:
            resolution = _yarn_split(fields.get("resolution", ""))
            if resolution is None:
                continue
            name, spec = resolution
            if spec.startswith(("workspace:", "patch:")):
                continue
            registry = spec.startswith("npm:")
        else:
            descriptor = _yarn_split(headers[0])
            if descriptor is None:
                continue
            name, spec = descriptor
            if spec.startswith("npm:") and (aliased := _yarn_split(spec[4:])):
                name = aliased[0]
            if spec.startswith("workspace:"):
                continue
            registry = fields.get("resolved", "").startswith(_YARN_V1_REGISTRIES)
        if registry:
            record = _lock_record("npm", name, version, relative)
        else:
            record = _lock_record(
                "npm", name, f"{_yarn_kind(spec)}:non-registry", relative, "non_registry"
            )
        if record is not None:
            found.append(record)
    return found


PARSERS: dict[str, tuple[str, Callable[[Path, str], list[Dependency]]]] = {
    "requirements.txt": ("pypi", _requirements),
    "package-lock.json": ("npm", _package_lock),
    "pnpm-lock.yaml": ("npm", parse_pnpm_lock),
    "yarn.lock": ("npm", _yarn_lock),
    "cargo.lock": ("crates.io", _cargo_lock),
    "uv.lock": ("pypi", _uv_lock),
    "packages.lock.json": ("nuget", _nuget_packages_lock),
    "go.mod": ("go", _go_mod),
    "pyproject.toml": ("pypi", _toml),
    "poetry.lock": ("pypi", _toml),
    "composer.lock": ("composer", _composer_lock),
    "gemfile.lock": ("rubygems", _gemfile_lock),
    "pom.xml": ("maven", lambda path, relative: _xml_dependencies(path, relative, "maven")),
}


def origin_for_paths(paths: tuple[str, ...] | list[str]) -> str:
    """First-party when any source manifest is outside the declared vendored folders."""
    if paths and all(is_declared_vendored(path) for path in paths):
        return "vendored"
    return "first_party"


def team_dependencies(dependencies: list[Dependency]) -> tuple[list[Dependency], int]:
    """Dependencies the team itself declares, for evidence that describes the team's stack.

    A record declared only in generated or vendored manifests is left out (and
    counted); a record also declared by the team cites the team's manifest. The
    dependency inventory and advisory checks still use every record.
    """
    kept: list[Dependency] = []
    left_out = 0
    for dependency in dependencies:
        paths = [path for path in (dependency.source_path, *dependency.source_paths) if path]
        team_paths = [path for path in paths if counts_as_team_code(path)]
        if paths and not team_paths:
            left_out += 1
        elif dependency.source_path and dependency.source_path not in team_paths:
            kept.append(replace(dependency, source_path=team_paths[0]))
        else:
            kept.append(dependency)
    return kept, left_out


def is_supported_manifest(path: Path) -> bool:
    return path.name.lower() in PARSERS or path.suffix.lower() == ".csproj"


def _canonical_package_name(ecosystem: str, name: str) -> str:
    if ecosystem == "pypi":
        return re.sub(r"[-_.]+", "-", name).lower()
    if ecosystem == "nuget":
        return name.casefold()
    return name


def discover_dependencies(
    root: Path,
    include_errors: bool = False,
    excludes: tuple[str, ...] = (),
    exclude_paths: tuple[Path, ...] = (),
    *,
    include_hidden: bool = False,
    scope_paths: frozenset[str] | None = None,
) -> list[Dependency] | tuple[list[Dependency], list[str]]:
    """Read supported manifests inside the scan scope (``scope_paths``, else derived)."""
    dependencies: set[Dependency] = set()
    errors: list[str] = []
    for entry in scoped_files(
        root,
        scope_paths,
        excludes=excludes,
        include_hidden=include_hidden,
        exclude_paths=exclude_paths,
    ):
        parser_entry = PARSERS.get(Path(entry.relative_path).name.lower())
        if not is_supported_manifest(entry.path):
            continue
        parser: Callable[[Path, str], list[Dependency]]
        if entry.path.suffix.lower() == ".csproj":

            def parser(path: Path, relative: str) -> list[Dependency]:
                return _xml_dependencies(path, relative, "nuget")
        else:
            assert parser_entry is not None
            _, parser = parser_entry
        try:
            if entry.path.stat().st_size > MAX_MANIFEST_BYTES:
                errors.append(f"{entry.relative_path}: manifest exceeds size limit")
                continue
            dependencies.update(parser(entry.path, entry.relative_path))
        except (
            OSError,
            ValueError,
            TypeError,
            ET.ParseError,
            tomllib.TOMLDecodeError,
        ) as exc:
            errors.append(f"{entry.relative_path}: unable to parse manifest ({type(exc).__name__})")
    records_by_coordinate: dict[tuple[str, str, str, str], tuple[set[str], set[str]]] = {}
    for dependency in dependencies:
        coordinate = (
            dependency.ecosystem,
            _canonical_package_name(dependency.ecosystem, dependency.name),
            dependency.version,
            dependency.version_kind,
        )
        source_paths, display_names = records_by_coordinate.setdefault(coordinate, (set(), set()))
        source_paths.add(dependency.source_path)
        display_names.add(dependency.name)
    result: list[Dependency] = []
    for (ecosystem, _, version, version_kind), (
        source_paths,
        display_names,
    ) in records_by_coordinate.items():
        sources = tuple(sorted(source_paths))
        name = min(display_names, key=lambda value: (value.casefold(), value))
        result.append(
            Dependency(
                ecosystem=ecosystem,
                name=name,
                version=version,
                source_path=sources[0],
                version_kind=version_kind,
                source_paths=sources,
                origin=origin_for_paths(sources),
            )
        )
    result.sort(
        key=lambda dependency: (
            dependency.ecosystem.casefold(),
            dependency.name.casefold(),
            dependency.version,
            dependency.version_kind,
        )
    )
    if include_errors:
        return result, errors
    return result
