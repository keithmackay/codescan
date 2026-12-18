import json

import pytest

from codespyglass.analyzers import lock_graph
from codespyglass.analyzers.lock_graph import build_lock_graph, ecosystem_key, name_key


def _write(tmp_path, files):
    for path, text in files.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return sorted(files)


def _graph(tmp_path, files, lockfile):
    inventory = _write(tmp_path, files)
    graph = build_lock_graph(tmp_path, lockfile, inventory)
    assert graph is not None
    return graph


def _routes(graph, ecosystem, name, version):
    found = graph.trace(graph.find(ecosystem, name, version))
    return {
        (graph.nodes[root][1], tuple(graph.nodes[node][1] for node in path)) for root, path in found
    }


def _kinds(graph, name):
    return {
        kind
        for node, kinds in graph.roots.items()
        if graph.nodes[node][1] == name
        for kind in kinds
    }


PNPM_V9 = """lockfileVersion: '9.0'
importers:
  .:
    dependencies:
      next:
        specifier: ^14.0.0
        version: 14.0.0(react@18.2.0)
      react:
        specifier: ^18
        version: 18.2.0
    devDependencies:
      vitest:
        specifier: ^1
        version: 1.0.0
  packages/web:
    dependencies:
      shared:
        specifier: workspace:*
        version: link:../shared
packages:
  next@14.0.0:
    resolution: {integrity: sha512-a}
  react@18.2.0:
    resolution: {integrity: sha512-b}
  postcss@8.4.0:
    resolution: {integrity: sha512-c}
  nanoid@3.3.0:
    resolution: {integrity: sha512-d}
  vitest@1.0.0:
    resolution: {integrity: sha512-e}
  tinyspy@2.0.0:
    resolution: {integrity: sha512-f}
snapshots:
  next@14.0.0(react@18.2.0):
    dependencies:
      postcss: 8.4.0
      react: 18.2.0
  react@18.2.0: {}
  postcss@8.4.0:
    dependencies:
      nanoid: 3.3.0
  nanoid@3.3.0:
    dependencies:
      postcss: 8.4.0
  vitest@1.0.0:
    dependencies:
      nanoid: 3.3.0
      tinyspy: 2.0.0
  tinyspy@2.0.0: {}
"""


def test_pnpm_peer_suffixed_versions_cycles_and_several_introducers(tmp_path):
    graph = _graph(tmp_path, {"pnpm-lock.yaml": PNPM_V9}, "pnpm-lock.yaml")

    assert graph.error is None and graph.edges_available and graph.direct_known
    # The peer suffix `(react@18.2.0)` is not part of the package identity.
    assert _routes(graph, "npm", "next", "14.0.0") == {("next", ("next",))}
    # nanoid <-> postcss is a cycle; both direct dependencies are found with a shortest path.
    assert _routes(graph, "npm", "nanoid", "3.3.0") == {
        ("next", ("next", "postcss", "nanoid")),
        ("vitest", ("vitest", "nanoid")),
    }
    assert _kinds(graph, "vitest") == {"development"}
    assert _routes(graph, "npm", "tinyspy", "2.0.0") == {("vitest", ("vitest", "tinyspy"))}
    # A workspace link is first-party, not a package node.
    assert not any(row[1] == "shared" for row in graph.nodes.values())


def test_pnpm_v6_keys_and_v5_underscore_peer_suffix(tmp_path):
    v6 = """lockfileVersion: '6.0'
dependencies:
  express:
    specifier: ^4
    version: 4.18.0
packages:
  /express@4.18.0:
    resolution: {integrity: sha512-a}
    dependencies:
      qs: 6.11.0
  /qs@6.11.0:
    resolution: {integrity: sha512-b}
"""
    graph = _graph(tmp_path, {"pnpm-lock.yaml": v6}, "pnpm-lock.yaml")
    assert _routes(graph, "npm", "qs", "6.11.0") == {("express", ("express", "qs"))}
    assert _kinds(graph, "express") == {"production"}

    v5 = """lockfileVersion: 5.4
specifiers:
  plugin: ^1
devDependencies:
  plugin: 1.0.0_react@18.2.0
packages:
  /plugin/1.0.0_react@18.2.0:
    resolution: {integrity: sha512-a}
    dependencies:
      react: 18.2.0
  /react/18.2.0:
    resolution: {integrity: sha512-b}
"""
    graph = _graph(tmp_path / "v5", {"pnpm-lock.yaml": v5}, "pnpm-lock.yaml")
    assert _routes(graph, "npm", "react", "18.2.0") == {("plugin", ("plugin", "react"))}
    assert _kinds(graph, "plugin") == {"development"}


PACKAGE_LOCK = {
    "name": "app",
    "lockfileVersion": 3,
    "packages": {
        "": {
            "name": "app",
            "dependencies": {"express": "^4"},
            "devDependencies": {"jest": "^29"},
            "workspaces": ["packages/*"],
        },
        "node_modules/express": {"version": "4.18.0", "dependencies": {"qs": "^6", "debug": "2"}},
        "node_modules/qs": {"version": "6.11.0"},
        "node_modules/debug": {"version": "4.3.4"},
        "node_modules/express/node_modules/debug": {
            "version": "2.6.9",
            "dependencies": {"ms": "2.0.0"},
        },
        "node_modules/ms": {"version": "2.1.2"},
        "node_modules/express/node_modules/ms": {"version": "2.0.0"},
        "node_modules/jest": {"version": "29.0.0", "dev": True, "dependencies": {"debug": "^4"}},
        "packages/lib": {"name": "lib", "dependencies": {"lodash": "^4"}},
        "node_modules/lib": {"resolved": "packages/lib", "link": True},
        "node_modules/lodash": {"version": "4.17.20"},
    },
}


def test_package_lock_nested_resolution_dev_only_and_workspace_members(tmp_path):
    graph = _graph(
        tmp_path, {"web/package-lock.json": json.dumps(PACKAGE_LOCK)}, "web/package-lock.json"
    )

    # The nested copy wins for express; the hoisted copy is what jest gets.
    assert _routes(graph, "npm", "ms", "2.0.0") == {("express", ("express", "debug", "ms"))}
    assert _routes(graph, "npm", "debug", "4.3.4") == {("jest", ("jest", "debug"))}
    assert _kinds(graph, "jest") == {"development"}
    assert _routes(graph, "npm", "lodash", "4.17.20") == {("lodash", ("lodash",))}
    lodash = next(node for node, row in graph.nodes.items() if row[1] == "lodash")
    assert graph.root_owners[lodash] == {"web/packages/lib"}
    assert not any(row[1] == "lib" for row in graph.nodes.values())


def test_package_lock_v1_is_unknown_not_inferred(tmp_path):
    legacy = {"lockfileVersion": 1, "dependencies": {"a": {"version": "1.0.0"}}}
    graph = _graph(tmp_path, {"package-lock.json": json.dumps(legacy)}, "package-lock.json")
    assert not graph.edges_available and not graph.direct_known
    assert "unknown" in graph.note


YARN_V1 = """# yarn lockfile v1


express@^4.18.0:
  version "4.18.0"
  resolved "https://registry.yarnpkg.com/express/-/express-4.18.0.tgz"
  dependencies:
    qs "^6.11.0"
    "@scope/util" "^1.0.0"

qs@^6.11.0:
  version "6.11.0"
  resolved "https://registry.yarnpkg.com/qs/-/qs-6.11.0.tgz"

"@scope/util@^1.0.0":
  version "1.2.0"
  resolved "https://registry.yarnpkg.com/@scope/util/-/util-1.2.0.tgz"
"""


def test_yarn_v1_edges_and_direct_from_package_json(tmp_path):
    files = {
        "yarn.lock": YARN_V1,
        "package.json": json.dumps({"devDependencies": {"express": "^4.18.0"}}),
    }
    graph = _graph(tmp_path, files, "yarn.lock")
    assert _routes(graph, "npm", "@scope/util", "1.2.0") == {
        ("express", ("express", "@scope/util"))
    }
    assert _kinds(graph, "express") == {"development"}


def test_yarn_v1_without_package_json_keeps_edges_but_direct_unknown(tmp_path):
    graph = _graph(tmp_path, {"yarn.lock": YARN_V1}, "yarn.lock")
    assert graph.edges_available and not graph.direct_known and not graph.roots


def test_yarn_berry_workspace_entries_are_roots(tmp_path):
    berry = """__metadata:
  version: 6

"app@workspace:.":
  version: 0.0.0-use.local
  resolution: "app@workspace:."
  dependencies:
    express: "npm:^4.18.0"
  languageName: unknown

"express@npm:^4.18.0":
  version: 4.18.0
  resolution: "express@npm:4.18.0"
  dependencies:
    qs: "npm:^6.11.0"

"qs@npm:^6.11.0":
  version: 6.11.0
  resolution: "qs@npm:6.11.0"
"""
    graph = _graph(tmp_path, {"yarn.lock": berry}, "yarn.lock")
    assert _routes(graph, "npm", "qs", "6.11.0") == {("express", ("express", "qs"))}
    assert _kinds(graph, "express") == {"unspecified"}  # no package.json to say which group
    graph = _graph(
        tmp_path / "b",
        {"yarn.lock": berry, "package.json": json.dumps({"dependencies": {"express": "^4.18.0"}})},
        "yarn.lock",
    )
    assert _kinds(graph, "express") == {"production"}


CARGO_LOCK = """version = 3

[[package]]
name = "app"
version = "0.1.0"
dependencies = ["serde", "tokio 1.0.0", "tempfile", "renamed-real"]

[[package]]
name = "serde"
version = "1.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "tokio"
version = "1.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"
dependencies = ["mio"]

[[package]]
name = "mio"
version = "0.8.0"
source = "registry+https://github.com/rust-lang/crates.io-index"
dependencies = ["tokio 1.0.0"]

[[package]]
name = "tempfile"
version = "3.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"
dependencies = ["rustix"]

[[package]]
name = "rustix"
version = "0.38.0"
source = "registry+https://github.com/rust-lang/crates.io-index"

[[package]]
name = "renamed-real"
version = "2.0.0"
source = "registry+https://github.com/rust-lang/crates.io-index"
"""
CARGO_TOML = """[package]
name = "app"
version = "0.1.0"

[dependencies]
serde = "1"
tokio = "1"
alias = { package = "renamed-real", version = "2" }

[dev-dependencies]
tempfile = "3"
"""


def test_cargo_members_are_roots_with_kinds_from_cargo_toml(tmp_path):
    graph = _graph(tmp_path, {"Cargo.lock": CARGO_LOCK, "Cargo.toml": CARGO_TOML}, "Cargo.lock")
    assert _routes(graph, "crates.io", "mio", "0.8.0") == {("tokio", ("tokio", "mio"))}
    assert _routes(graph, "crates.io", "rustix", "0.38.0") == {("tempfile", ("tempfile", "rustix"))}
    assert _kinds(graph, "tempfile") == {"development"}
    assert _kinds(graph, "renamed-real") == {"production"}  # `package = ...` rename
    assert not any(row[1] == "app" for row in graph.nodes.values())


def test_uv_lock_members_groups_and_edges(tmp_path):
    uv = """version = 1

[[package]]
name = "app"
version = "0.1.0"
source = { editable = "." }
dependencies = [{ name = "requests" }]

[package.optional-dependencies]
extra = [{ name = "rich" }]

[package.dev-dependencies]
dev = [{ name = "pytest" }]

[[package]]
name = "requests"
version = "2.31.0"
source = { registry = "https://pypi.org/simple" }
dependencies = [{ name = "urllib3" }]

[[package]]
name = "urllib3"
version = "1.26.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "rich"
version = "13.0.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "pytest"
version = "7.0.0"
source = { registry = "https://pypi.org/simple" }
"""
    graph = _graph(tmp_path, {"uv.lock": uv}, "uv.lock")
    assert _routes(graph, "PyPI", "urllib3", "1.26.0") == {("requests", ("requests", "urllib3"))}
    assert _kinds(graph, "rich") == {"optional"} and _kinds(graph, "pytest") == {"development"}


def test_poetry_lock_with_pyproject_groups(tmp_path):
    poetry = """[[package]]
name = "requests"
version = "2.31.0"

[package.dependencies]
urllib3 = ">=1.21"

[[package]]
name = "urllib3"
version = "1.26.0"

[[package]]
name = "pytest"
version = "7.0.0"

[package.dependencies]
pluggy = "*"

[[package]]
name = "pluggy"
version = "1.0.0"
"""
    pyproject = """[tool.poetry.dependencies]
python = "^3.11"
Requests = "^2.31"

[tool.poetry.group.dev.dependencies]
pytest = "^7"
"""
    graph = _graph(tmp_path, {"poetry.lock": poetry, "pyproject.toml": pyproject}, "poetry.lock")
    assert _routes(graph, "pypi", "pluggy", "1.0.0") == {("pytest", ("pytest", "pluggy"))}
    assert _kinds(graph, "pytest") == {"development"}
    assert _kinds(graph, "requests") == {"production"}  # PEP 503 name equivalence


def test_go_mod_marks_indirect_without_inventing_a_path(tmp_path):
    gomod = """module example.com/app

go 1.22

require (
\tgithub.com/a/b v1.0.0
\tgolang.org/x/net v0.1.0 // indirect
)
"""
    graph = _graph(tmp_path, {"go.mod": gomod}, "go.mod")
    net = graph.find("Go", "golang.org/x/net", "v0.1.0")
    assert net <= graph.indirect and not graph.trace(net)
    assert _routes(graph, "go", "github.com/a/b", "v1.0.0") == {
        ("github.com/a/b", ("github.com/a/b",))
    }
    assert not graph.edges_available


def test_nuget_lock_direct_and_transitive(tmp_path):
    lock = {
        "version": 1,
        "dependencies": {
            "net8.0": {
                "Newtonsoft.Json": {"type": "Direct", "resolved": "13.0.1"},
                "Serilog.Sinks.File": {
                    "type": "Direct",
                    "resolved": "5.0.0",
                    "dependencies": {"Serilog": "2.10.0"},
                },
                "Serilog": {"type": "Transitive", "resolved": "2.10.0"},
            }
        },
    }
    graph = _graph(tmp_path, {"packages.lock.json": json.dumps(lock)}, "packages.lock.json")
    assert _routes(graph, "NuGet", "serilog", "2.10.0") == {
        ("Serilog.Sinks.File", ("Serilog.Sinks.File", "Serilog"))
    }


def test_composer_lock_dev_roots_and_autoload_namespaces(tmp_path):
    lock = {
        "packages": [
            {
                "name": "guzzlehttp/guzzle",
                "version": "7.0.0",
                "require": {"php": ">=7", "guzzlehttp/psr7": "^2"},
                "autoload": {"psr-4": {"GuzzleHttp\\": "src/"}},
            },
            {"name": "guzzlehttp/psr7", "version": "2.0.0"},
        ],
        "packages-dev": [{"name": "phpunit/phpunit", "version": "9.0.0"}],
    }
    manifest = {"require": {"guzzlehttp/guzzle": "^7"}, "require-dev": {"phpunit/phpunit": "^9"}}
    graph = _graph(
        tmp_path,
        {"composer.lock": json.dumps(lock), "composer.json": json.dumps(manifest)},
        "composer.lock",
    )
    assert _routes(graph, "Packagist", "guzzlehttp/psr7", "2.0.0") == {
        ("guzzlehttp/guzzle", ("guzzlehttp/guzzle", "guzzlehttp/psr7"))
    }
    assert _kinds(graph, "phpunit/phpunit") == {"development"}
    assert graph.namespaces == {"GuzzleHttp": "guzzlehttp/guzzle"}


def test_gemfile_lock_dependency_lists(tmp_path):
    gemfile = """GEM
  remote: https://rubygems.org/
  specs:
    rails (7.0.0)
      actionpack (= 7.0.0)
    actionpack (7.0.0)
      rack (~> 2.0)
    rack (2.2.0)

PLATFORMS
  ruby

DEPENDENCIES
  rails (~> 7.0)
"""
    graph = _graph(tmp_path, {"Gemfile.lock": gemfile}, "Gemfile.lock")
    assert _routes(graph, "RubyGems", "rack", "2.2.0") == {
        ("rails", ("rails", "actionpack", "rack"))
    }


def test_pom_declared_scopes_and_name_fallback(tmp_path):
    pom = """<project xmlns="http://maven.apache.org/POM/4.0.0"><dependencies>
<dependency><groupId>com.google.guava</groupId><artifactId>guava</artifactId><version>31.0</version></dependency>
<dependency><groupId>junit</groupId><artifactId>junit</artifactId><version>4.12</version><scope>test</scope></dependency>
</dependencies></project>"""
    graph = _graph(tmp_path, {"pom.xml": pom}, "pom.xml")
    assert _routes(graph, "Maven", "junit:junit", "4.12") == {("junit:junit", ("junit:junit",))}
    assert _kinds(graph, "junit:junit") == {"development"}
    assert not graph.edges_available


def test_requirements_plain_is_unknown_and_pip_compile_via_gives_parents(tmp_path):
    graph = _graph(
        tmp_path, {"requirements.txt": "requests==2.31.0\nurllib3==1.26.0\n"}, "requirements.txt"
    )
    assert not graph.direct_known and not graph.edges_available and not graph.roots

    compiled = """requests==2.31.0
    # via -r requirements.in
urllib3==1.26.0
    # via requests
idna==3.4
    # via
    #   requests
    #   httpx
certifi==2023.1.1  # via requests
"""
    graph = _graph(tmp_path / "c", {"requirements.txt": compiled}, "requirements.txt")
    assert _routes(graph, "pypi", "requests", "2.31.0") == {("requests", ("requests",))}
    for name, version in (("urllib3", "1.26.0"), ("idna", "3.4"), ("certifi", "2023.1.1")):
        assert _routes(graph, "pypi", name, version) == {("requests", ("requests", name))}


def test_malformed_and_oversized_files_record_an_error_instead_of_raising(tmp_path, monkeypatch):
    graph = _graph(tmp_path, {"package-lock.json": "{not json"}, "package-lock.json")
    assert graph.error and not graph.edges_available and not graph.direct_known
    assert "{not json" not in graph.error  # no source text in the message

    monkeypatch.setattr(lock_graph, "MAX_MANIFEST_BYTES", 10)
    graph = _graph(tmp_path / "big", {"Cargo.lock": CARGO_LOCK}, "Cargo.lock")
    assert graph.error and "ValueError" in graph.error
    assert build_lock_graph(tmp_path, "README.md", []) is None


def test_symlinked_lockfile_is_not_followed(tmp_path):
    (tmp_path / "real.json").write_text(json.dumps(PACKAGE_LOCK), encoding="utf-8")
    (tmp_path / "package-lock.json").symlink_to(tmp_path / "real.json")
    graph = build_lock_graph(tmp_path, "package-lock.json", ["package-lock.json"])
    assert graph is not None and graph.error


@pytest.mark.parametrize(
    ("ecosystem", "name", "expected"),
    [
        ("PyPI", "Ruamel.YAML", "ruamel-yaml"),
        ("crates.io", "serde-json", "serde_json"),
        ("NuGet", "Newtonsoft.Json", "newtonsoft.json"),
        ("Packagist", "Vendor/Pkg", "vendor/pkg"),
        ("Go", "github.com/A/b", "github.com/A/b"),
    ],
)
def test_registry_name_equivalence(ecosystem, name, expected):
    assert name_key(ecosystem, name) == expected
    assert ecosystem_key("Packagist") == "composer"
