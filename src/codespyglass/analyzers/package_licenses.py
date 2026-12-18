"""Extract declared package license identifiers with explicit provenance."""

from __future__ import annotations

import json
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from codespyglass.analyzers.dependencies import MAX_MANIFEST_BYTES
from codespyglass.scope import scoped_files


@dataclass(frozen=True)
class DeclaredPackageLicense:
    ecosystem: str
    package: str
    version: str | None
    license: str
    source_path: str
    confidence: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _json_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError("expected JSON object")
    return value


def _license_values(value: Any) -> list[str]:
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    if isinstance(value, dict):
        candidate = value.get("type") or value.get("id") or value.get("text")
        return [candidate.strip()] if isinstance(candidate, str) and candidate.strip() else []
    if isinstance(value, list):
        return sorted({license_value for item in value for license_value in _license_values(item)})
    return []


def _parse_manifest(path: Path, relative: str) -> list[DeclaredPackageLicense]:
    filename = path.name.casefold()
    if filename in {"package.json", "composer.json"}:
        data = _json_object(path)
        ecosystem = "npm" if filename == "package.json" else "composer"
        licenses = _license_values(data.get("license", data.get("licenses")))
        name, version = data.get("name"), data.get("version")
    elif filename == "pyproject.toml":
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        project = data.get("project", {})
        if not isinstance(project, dict):
            return []
        license_value = project.get("license")
        if isinstance(license_value, dict) and isinstance(license_value.get("file"), str):
            licenses = [f"file: {license_value['file']}"]
        else:
            licenses = _license_values(license_value)
        ecosystem, name, version = "pypi", project.get("name"), project.get("version")
    elif filename == "pom.xml" or path.suffix.casefold() == ".csproj":
        root = ET.parse(path).getroot()
        if filename == "pom.xml":
            root_values = {
                element.tag.split("}")[-1]: element.text.strip()
                for element in root
                if element.text and element.text.strip()
            }
            project_values = {
                key: root_values[key]
                for key in ("groupId", "artifactId", "version")
                if key in root_values
            }
            ecosystem = "maven"
            group = project_values.get("groupId", "")
            artifact = project_values.get("artifactId", "")
            name, version = f"{group}:{artifact}".lstrip(":"), project_values.get("version")
            license_container = next(
                (element for element in root if element.tag.split("}")[-1] == "licenses"), None
            )
            licenses = sorted(
                {
                    name_element.text.strip()
                    for license_element in (
                        license_container if license_container is not None else []
                    )
                    if license_element.tag.split("}")[-1] == "license"
                    for name_element in license_element
                    if name_element.tag.split("}")[-1] == "name"
                    and name_element.text
                    and name_element.text.strip()
                }
            )
        else:
            values = {
                element.tag.split("}")[-1]: element.text.strip()
                for element in root.iter()
                if element.text and element.text.strip()
            }
            ecosystem = "nuget"
            name = values.get("PackageId") or values.get("AssemblyName")
            version = values.get("PackageVersion") or values.get("Version")
            license_expression = values.get("PackageLicenseExpression")
            license_file = values.get("PackageLicenseFile")
            licenses = [license_expression] if license_expression else []
            if license_file:
                licenses.append(f"file: {license_file}")
    else:
        return []

    if not isinstance(name, str) or not name.strip():
        name = "package name not declared"
    if not isinstance(version, str):
        version = None
    return [
        DeclaredPackageLicense(
            ecosystem=ecosystem,
            package=name.strip(),
            version=version,
            license=license_value,
            source_path=relative,
            confidence="declared",
        )
        for license_value in licenses
    ]


def discover_declared_package_licenses(
    root: Path,
    excludes: tuple[str, ...] = (),
    exclude_paths: tuple[Path, ...] = (),
    *,
    include_hidden: bool = False,
    scope_paths: frozenset[str] | None = None,
) -> tuple[list[DeclaredPackageLicense], list[str]]:
    """Read a small set of common manifests; return declaration evidence and parse errors."""
    records: set[DeclaredPackageLicense] = set()
    errors: list[str] = []
    for entry in scoped_files(
        root,
        scope_paths,
        excludes=excludes,
        include_hidden=include_hidden,
        exclude_paths=exclude_paths,
    ):
        if (
            entry.path.name.casefold()
            not in {"package.json", "composer.json", "pyproject.toml", "pom.xml"}
            and entry.path.suffix.casefold() != ".csproj"
        ):
            continue
        try:
            if entry.path.stat().st_size > MAX_MANIFEST_BYTES:
                raise ValueError("manifest exceeds size limit")
            records.update(_parse_manifest(entry.path, entry.relative_path))
        except (OSError, ValueError, TypeError, ET.ParseError, tomllib.TOMLDecodeError) as exc:
            errors.append(
                f"{entry.relative_path}: unable to parse declared license ({type(exc).__name__})"
            )
    return sorted(
        records,
        key=lambda record: (
            record.ecosystem.casefold(),
            record.package.casefold(),
            record.license.casefold(),
            record.source_path.casefold(),
        ),
    ), errors
