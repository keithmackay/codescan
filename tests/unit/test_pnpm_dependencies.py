"""Offline pnpm coordinates, provenance, malformed input and resource boundaries."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from codespyglass.analyzers import pnpm
from codespyglass.analyzers.dependencies import discover_dependencies, is_supported_manifest
from codespyglass.analyzers.pnpm import parse_pnpm_lock


def _write(tmp_path: Path, document: dict, name="pnpm-lock.yaml") -> Path:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    return path


@pytest.mark.parametrize("version", ["5.0", "5.3", "5.4", "6.0", "9.0"])
def test_supported_formats_preserve_actual_scoped_identity_and_exact_versions(tmp_path, version):
    old = version.startswith("5")
    separator = "/" if old else "@"
    prefix = "/" if old or version.startswith("6") else ""
    peer = "_host@2.0.0" if old else "(host@2.0.0)"
    package_key = f"{prefix}@scope/actual{separator}1.2.3-beta.2+build.9"
    document = {
        "lockfileVersion": version,
        "packages": {
            package_key: {"resolution": {"integrity": "sha512-fixture"}},
            package_key + peer: {"resolution": {"integrity": "sha512-fixture"}},
            f"{prefix}host{separator}2.0.0": {},
        },
        "importers": {
            ".": {
                "dependencies": {
                    "renamed": {
                        "specifier": "npm:@scope/actual@1.2.3-beta.2+build.9",
                        "version": package_key + peer,
                    }
                }
            }
        },
    }
    path = _write(tmp_path, document)
    dependencies = parse_pnpm_lock(path, "pnpm-lock.yaml")
    assert {(d.name, d.version, d.version_kind) for d in dependencies} == {
        ("@scope/actual", "1.2.3-beta.2+build.9", "resolved"),
        ("host", "2.0.0", "resolved"),
    }
    assert all(d.ecosystem == "npm" and d.source_path == "pnpm-lock.yaml" for d in dependencies)
    assert is_supported_manifest(path)


def test_v9_snapshots_nested_peers_patch_hash_and_platform_variants_do_not_duplicate(tmp_path):
    document = {
        "lockfileVersion": "9.0",
        "packages": {"plugin@1.0.0": {}, "host@2.0.0": {}},
        "snapshots": {
            "plugin@1.0.0(host@2.0.0(other@3.0.0))": {"dependencies": {"host": "2.0.0"}},
            "plugin@1.0.0(patch_hash=deadbeef)(host@2.0.0)": {},
            "plugin@1.0.0/variants/linux-x64(host@2.0.0)": {},
            "host@2.0.0": {},
        },
    }
    dependencies = parse_pnpm_lock(_write(tmp_path, document), "pnpm-lock.yaml")
    assert {(d.name, d.version) for d in dependencies} == {("plugin", "1.0.0"), ("host", "2.0.0")}


def test_v9_boot_and_project_documents_are_both_inventoried(tmp_path):
    boot = {
        "lockfileVersion": "9.0",
        "importers": {".": {"packageManagerDependencies": {"pnpm": {"version": "12.0.0"}}}},
        "packages": {"pnpm@12.0.0": {}, "shared@1.0.0": {}},
        "snapshots": {"pnpm@12.0.0": {}, "shared@1.0.0": {}},
    }
    project = {
        "lockfileVersion": "9.0",
        "importers": {".": {"dependencies": {"application": {"version": "2.0.0"}}}},
        "packages": {"application@2.0.0": {}, "shared@1.0.0": {}},
        "snapshots": {"application@2.0.0": {}, "shared@1.0.0": {}},
    }
    path = tmp_path / "pnpm-lock.yaml"
    path.write_text(yaml.safe_dump_all([boot, project], explicit_start=True))
    assert {(d.name, d.version) for d in parse_pnpm_lock(path, "pnpm-lock.yaml")} == {
        ("pnpm", "12.0.0"),
        ("application", "2.0.0"),
        ("shared", "1.0.0"),
    }


@pytest.mark.parametrize("version", ["5.4", "6.0", "9.0"])
def test_npm_alias_references_use_the_real_package_name(tmp_path, version):
    package_key = "/actual/1.0.0" if version.startswith("5") else "actual@1.0.0"
    path = _write(
        tmp_path,
        {
            "lockfileVersion": version,
            "importers": {".": {"dependencies": {"alias": {"version": "npm:actual@1.0.0"}}}},
            "packages": {package_key: {}},
        },
    )
    assert [(d.name, d.version) for d in parse_pnpm_lock(path, "pnpm-lock.yaml")] == [
        ("actual", "1.0.0")
    ]


def test_nonregistry_sources_remain_unqueryable_without_exposing_uris_or_local_paths(tmp_path):
    document = {
        "lockfileVersion": "9.0",
        "importers": {
            ".": {
                "dependencies": {
                    "workspace-lib": {"version": "workspace:*"},
                    "linked-lib": {"version": "link:../PRIVATE_PATH"},
                    "directory-lib": {"version": "file:/Users/private/PRIVATE_PATH"},
                    "git-lib": {"version": "git+https://TOKEN@example.invalid/private.git#abc"},
                    "tarball-lib": {
                        "version": "https://TOKEN@example.invalid/PRIVATE.tgz?secret=1"
                    },
                }
            }
        },
        "packages": {
            "archive@1.0.0": {
                "resolution": {"tarball": "https://TOKEN@example.invalid/PRIVATE.tgz"}
            },
            "directory@file:PRIVATE_PATH": {"version": "1.0.0"},
            "repo@git+https://TOKEN@example.invalid/private.git#abc": {"version": "1.0.0"},
            "private-registry@private:1.0.0": {},
            "revision@1.0.0": {"resolution": {"revision": 1}},
        },
        "snapshots": {"archive@1.0.0": {}},
    }
    dependencies = parse_pnpm_lock(_write(tmp_path, document), "pnpm-lock.yaml")
    assert len(dependencies) == 10
    assert all(d.version_kind == "non_registry" for d in dependencies)
    assert all(not pnpm._version(d.version) for d in dependencies)
    assert {d.name for d in dependencies} >= {"directory", "archive", "repo", "git-lib"}
    serialized = json.dumps([d.to_dict() for d in dependencies])
    assert "TOKEN" not in serialized
    assert "PRIVATE" not in serialized
    assert "example.invalid" not in serialized
    assert "/Users/" not in serialized


def test_v5_host_qualified_and_git_package_keys_are_not_public_registry_guesses(tmp_path):
    path = _write(
        tmp_path,
        {
            "lockfileVersion": "5.4",
            "packages": {
                "private.example.invalid/@scope/pkg/1.0.0": {},
                "github.com/org/repo/abcdef": {"name": "repo", "version": "2.0.0"},
            },
        },
    )
    dependencies = parse_pnpm_lock(path, "pnpm-lock.yaml")
    assert {d.name for d in dependencies} == {"@scope/pkg", "repo"}
    assert all(d.version_kind == "non_registry" for d in dependencies)
    assert "private.example.invalid" not in json.dumps([d.to_dict() for d in dependencies])


def test_coordinates_merge_provenance_across_npm_and_multiple_pnpm_locks(tmp_path):
    document = {"lockfileVersion": "9.0", "packages": {"shared@1.2.3": {}}}
    _write(tmp_path, document)
    _write(tmp_path, document, "app/pnpm-lock.yaml")
    (tmp_path / "package-lock.json").write_text(
        json.dumps({"packages": {"node_modules/shared": {"version": "1.2.3"}}})
    )
    dependencies, errors = discover_dependencies(tmp_path, include_errors=True)
    assert not errors
    assert len(dependencies) == 1
    assert dependencies[0].source_paths == (
        "app/pnpm-lock.yaml",
        "package-lock.json",
        "pnpm-lock.yaml",
    )
    assert dependencies[0].source_path == "app/pnpm-lock.yaml"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "null\n",
        "[]\n",
        "{}\n",
        "lockfileVersion: 9.0\n",
        "lockfileVersion: 9.0\npackages: []\n",
        "lockfileVersion: 9.0\npackages: {pkg@1.0.0: null}\n",
        "lockfileVersion: 9.0\npackages: {pkg@1.0.0: {resolution: []}}\n",
        "lockfileVersion: 9.0\npackages: {pkg@1.0.0: {dependencies: []}}\n",
        "lockfileVersion: 9.0\nsnapshots: {pkg@1.0.0: {}}\nimporters: {}\n",
        "lockfileVersion: 9.0\nimporters: {'.': []}\n",
        "lockfileVersion: 9.0\nimporters: {'.': {dependencies: {pkg: []}}}\n",
        "lockfileVersion: 9.0\npackages: {}\nsettings: []\n",
        "lockfileVersion: 9.0\npackages: {not-a-coordinate: {}}\n",
        "lockfileVersion: 9.0\npackages: {pkg@^1.0.0: {}}\n",
        "lockfileVersion: 9.0\npackages: {pkg@1.0.0-beta.01: {}}\n",
        "lockfileVersion: 9.0\npackages: {pkg@1.0.0: {name: other}}\n",
        "lockfileVersion: 9.0\npackages: {pkg@1.0.0: {version: 2.0.0}}\n",
        "lockfileVersion: 9.0\nimporters: {'.': {dependencies: {pkg: 1.0.0}}}\npackages: {}\n",
    ],
)
def test_malformed_pnpm_is_partial_without_aborting_other_manifests(tmp_path, text):
    (tmp_path / "pnpm-lock.yaml").write_text(text)
    (tmp_path / "requirements.txt").write_text("idna==3.7\n")
    dependencies, errors = discover_dependencies(tmp_path, include_errors=True)
    assert [d.name for d in dependencies] == ["idna"]
    assert len(errors) == 1 and "pnpm-lock.yaml" in errors[0]


@pytest.mark.parametrize("version", ["4.0", "5.5", "6.1", "7.0", "9.1", "12.0", "13.0", "secret"])
def test_unsupported_lockfile_versions_fail_explicitly(tmp_path, version):
    path = _write(tmp_path, {"lockfileVersion": version, "packages": {}})
    with pytest.raises(ValueError, match="unsupported"):
        parse_pnpm_lock(path, "pnpm-lock.yaml")


@pytest.mark.parametrize(
    "text",
    [
        "lockfileVersion: 9.0\npackages: &SECRET {pkg@1.0.0: {}}\n",
        "lockfileVersion: 9.0\npackages: &SECRET {pkg@1.0.0: *SECRET}\n",
        "lockfileVersion: 9.0\npackages: !!python/object/apply:os.system ['SECRET']\n",
        "lockfileVersion: 9.0\npackages: !!map {}\n",
        "lockfileVersion: 9.0\npackages: {}\npackages: {SECRET@1.0.0: {}}\n",
        "lockfileVersion: 9.0\npackages: {pkg@1.0.0: {a: 1, a: SECRET}}\n",
        "lockfileVersion: 9.0\npackages: {<<: {SECRET@1.0.0: {}}}\n",
        "lockfileVersion: 9.0\npackages: {[SECRET]: {}}\n",
    ],
)
def test_yaml_tags_aliases_cycles_duplicate_and_merge_keys_are_rejected_safely(tmp_path, text):
    path = tmp_path / "pnpm-lock.yaml"
    path.write_text(text)
    with pytest.raises(ValueError) as exc:
        parse_pnpm_lock(path, "pnpm-lock.yaml")
    assert "SECRET" not in str(exc.value)
    _, errors = discover_dependencies(tmp_path, include_errors=True)
    assert len(errors) == 1 and "SECRET" not in errors[0]


@pytest.mark.parametrize(
    ("limit", "value", "text"),
    [
        ("MAX_LOCKFILE_BYTES", 10, "lockfileVersion: 9.0\npackages: {}\n"),
        ("MAX_YAML_NODES", 3, "lockfileVersion: 9.0\npackages: {}\n"),
        ("MAX_YAML_DEPTH", 2, "lockfileVersion: 9.0\nsettings: {a: {b: {c: 1}}}\npackages: {}\n"),
        ("MAX_PACKAGE_RECORDS", 1, "lockfileVersion: 9.0\npackages: {a@1.0.0: {}, b@2.0.0: {}}\n"),
        (
            "MAX_DOCUMENTS",
            1,
            "---\nlockfileVersion: 9.0\npackages: {}\n---\nlockfileVersion: 9.0\npackages: {}\n",
        ),
        ("MAX_COORDINATE_CHARS", 5, "lockfileVersion: 9.0\npackages: {package@1.0.0: {}}\n"),
    ],
)
def test_limits_are_reported_without_partial_empty_success(
    tmp_path, monkeypatch, limit, value, text
):
    monkeypatch.setattr(pnpm, limit, value)
    path = tmp_path / "pnpm-lock.yaml"
    path.write_text(text)
    with pytest.raises(ValueError):
        parse_pnpm_lock(path, "pnpm-lock.yaml")
    dependencies, errors = discover_dependencies(tmp_path, include_errors=True)
    assert dependencies == []
    assert len(errors) == 1


def test_valid_empty_workspace_and_exclusion_need_no_package_manager(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("No package manager or target code may run")

    monkeypatch.setattr("subprocess.run", forbidden)
    _write(tmp_path, {"lockfileVersion": "9.0", "importers": {".": {}}})
    dependencies, errors = discover_dependencies(tmp_path, include_errors=True)
    assert dependencies == [] and errors == []
    assert discover_dependencies(tmp_path, excludes=("pnpm-lock.yaml",), include_errors=True) == (
        [],
        [],
    )
