"""Evidence, coverage and safety checks for composition call graphs."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

import codespyglass.composition_graph as graph_module
from codespyglass.analyzers.inventory import FileInventory, inventory_file
from codespyglass.composition_graph import (
    assign_node_sizes,
    build_composition_graph,
    build_inventory_tree_files,
    module_purpose,
)
from codespyglass.languages.runner import analyze_languages


def _graph(tmp_path: Path, files: dict[str, str], projects: list[dict[str, str]] | None = None):
    paths = []
    for name, source in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(source.encode("utf-8"))
        paths.append(path)
    inventory = [inventory_file(path, tmp_path) for path in paths]
    return build_composition_graph(
        tmp_path,
        inventory,
        analyze_languages(tmp_path, inventory),
        {"projects": projects or [{"id": "root", "path": "."}]},
    )


def test_diameters_are_linear_above_common_floor_without_rank_buckets():
    nodes = [{"path": f"{index:02}.py", "loc": index * 100} for index in range(23)]
    sizing = assign_node_sizes(nodes)
    assert sizing == {
        "method": "linear_diameter",
        "minimum_diameter": 32,
        "reference_maximum_diameter": 160,
        "loc_to_diameter": 160 / 2200,
        "unit": "css_px_at_base_zoom",
    }
    assert nodes[0]["diameter"] == 32 and nodes[-1]["diameter"] == 160
    assert all(node["diameter"] >= 32 for node in nodes)
    assert all("septile" not in node for node in nodes)
    assert nodes[10]["diameter"] / nodes[5]["diameter"] == 2
    assert len({node["diameter"] for node in nodes}) > 7
    shuffled = list(reversed(nodes))
    assign_node_sizes(shuffled)
    assert list(reversed(shuffled)) == nodes


@pytest.mark.parametrize("count", [0, 1, 2, 6, 7, 8, 14])
def test_small_populations_use_continuous_sizes_without_dividing_by_zero(count):
    nodes = [{"path": str(i), "loc": i} for i in range(count)]
    assign_node_sizes(nodes)
    assert all(32 <= node["diameter"] <= 160 for node in nodes)
    if nodes:
        assert nodes[-1]["diameter"] == (160 if nodes[-1]["loc"] else 32)


def test_equal_loc_always_has_equal_diameter_and_zero_loc_has_clickable_floor():
    nodes = [{"path": str(i), "loc": 100, "septile": i} for i in range(20)]
    assign_node_sizes(nodes)
    assert {node["diameter"] for node in nodes} == {160}
    assert all("septile" not in node for node in nodes)
    zero = [{"path": "zero.py", "loc": 0}]
    assert assign_node_sizes(zero)["loc_to_diameter"] == 0
    assert zero[0]["diameter"] == 32


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/app/customer.component.ts", "User-interface presentation"),
        ("src/app/customer.service.ts", "Application service logic"),
        ("finance/public/scripts/agent.mjs", "Automation or background processing"),
        ("src/data/ModelRepository.ts", "Data storage and retrieval"),
        ("src/controllers/OrdersController.cs", "Request routing or API handling"),
        ("auth/login.py", "Authentication, session or access-control"),
        ("src/models/ExportService.ts", "Application service logic"),
        ("src/novel_module.py", "General module logic for novel module"),
    ],
)
def test_module_purpose_uses_explicit_low_confidence_name_clues(path, expected):
    purpose = module_purpose(path)
    assert expected in purpose["summary"]
    assert purpose["basis"] == "path_heuristic"
    assert purpose["confidence"] == "low"


def test_module_purpose_handles_long_hostile_names_without_copying_markup():
    purpose = module_purpose("src/</script><img onerror=alert(1)>" + "a" * 500 + ".js")
    assert "<" not in purpose["summary"]
    assert ">" not in purpose["summary"]
    assert len(purpose["summary"]) < 200


def test_python_import_calls_count_sites_and_keep_isolated_nodes(tmp_path):
    result = _graph(
        tmp_path,
        {
            "main.py": "from helper import transform as apply\nimport helper as lib\ndef run():\n apply()\n apply()\n lib.transform()\n unknown()\n",
            "helper.py": "def transform():\n return 1\n",
            "alone.py": "value=1\n",
        },
    )
    assert result["links"] == [{"source": "main.py", "target": "helper.py", "calls": 3}]
    assert len(result["nodes"]) == 3
    assert result["coverage"]["observed_call_sites"] == 4
    assert result["coverage"]["resolved_call_sites"] == 3
    assert result["coverage"]["unresolved_call_sites"] == 1
    assert result["status"] == "partial"
    assert result["version"] == "1.1"
    assert result["sizing"]["method"] == "linear_diameter"
    assert (
        next(node for node in result["nodes"] if node["path"] == "main.py")["callable_count"] == 1
    )
    assert all(node["purpose"]["basis"] == "path_heuristic" for node in result["nodes"])


def test_python_relative_package_and_src_imports(tmp_path):
    result = _graph(
        tmp_path,
        {
            "src/pkg/main.py": "from .helper import transform\ndef run(): transform()\n",
            "src/pkg/helper.py": "def transform(): return 1\n",
            "entry.py": "from pkg.main import run\nrun()\n",
        },
    )
    assert result["links"] == [
        {"source": "entry.py", "target": "src/pkg/main.py", "calls": 1},
        {"source": "src/pkg/main.py", "target": "src/pkg/helper.py", "calls": 1},
    ]


@pytest.mark.parametrize(
    "shadow",
    [
        "transform = lambda: 2",
        "def other(transform): return transform()",
        "def transform(): return 2",
    ],
)
def test_python_shadowed_imports_do_not_create_edges(tmp_path, shadow):
    result = _graph(
        tmp_path,
        {
            "main.py": f"from helper import transform\n{shadow}\ntransform()\n",
            "helper.py": "def transform(): return 1\n",
        },
    )
    assert not result["links"]


def test_calls_do_not_cross_project_boundary_or_guess_bare_names(tmp_path):
    result = _graph(
        tmp_path,
        {
            "api/main.py": "from helper import transform\ntransform()\nghost()\n",
            "web/helper.py": "def transform(): return 1\ndef ghost(): return 2\n",
        },
        [{"id": "api", "path": "api"}, {"id": "web", "path": "web"}],
    )
    assert not result["links"]
    assert result["coverage"]["unresolved_call_sites"] == 2


@pytest.mark.parametrize("extension", ["js", "ts", "tsx"])
def test_js_relative_named_default_namespace_imports(tmp_path, extension):
    result = _graph(
        tmp_path,
        {
            f"main.{extension}": "import {transform as apply} from './helper'; import * as lib from './helper'; import defaultFn from './helper'; function run(){ apply(); lib.transform(); defaultFn(); missing(); }",
            f"helper.{extension}": "export function transform(){return 1;} export default function other(){return 2;}",
        },
    )
    assert result["links"] == [
        {"source": f"main.{extension}", "target": f"helper.{extension}", "calls": 3}
    ]
    assert result["coverage"]["unresolved_call_sites"] == 1


def test_js_shadowed_alias_and_nonexported_functions_are_unresolved(tmp_path):
    result = _graph(
        tmp_path,
        {
            "main.js": "import {transform, hidden} from './helper'; function run(transform){ transform(); hidden(); }",
            "helper.js": "export function transform(){} function hidden(){}",
        },
    )
    assert not result["links"]


def test_js_emitted_extension_resolves_typescript_source(tmp_path):
    result = _graph(
        tmp_path,
        {
            "main.ts": "import {transform} from './helper.js'; transform();",
            "helper.ts": "export const transform=()=>1;",
        },
    )
    assert result["links"] == [{"source": "main.ts", "target": "helper.ts", "calls": 1}]


@pytest.mark.parametrize(
    ("extension", "caller", "callee"),
    [
        (
            "java",
            "package app; class A {void run(){ B.transform(); }}",
            "package app; class B {static void transform(){} }",
        ),
        (
            "cs",
            "namespace App; class A {void Run(){ B.Transform(); }}",
            "namespace App; class B {public static void Transform(){} }",
        ),
        (
            "php",
            "<?php namespace App; function run(){B::transform();}",
            "<?php namespace App; class B {public static function transform(){} }",
        ),
    ],
)
def test_class_qualified_static_calls_same_namespace(tmp_path, extension, caller, callee):
    result = _graph(tmp_path, {f"a.{extension}": caller, f"b.{extension}": callee})
    assert result["links"] == [{"source": f"a.{extension}", "target": f"b.{extension}", "calls": 1}]


def test_duplicate_static_type_and_instance_calls_are_unresolved(tmp_path):
    result = _graph(
        tmp_path,
        {
            "a.cs": "namespace App; class A {void Run(){ B.Transform(); obj.Transform(); }}",
            "b.cs": "namespace App; class B {public static void Transform(){} }",
            "other.cs": "namespace App; class B {public static void Transform(){} }",
        },
    )
    assert not result["links"]
    assert result["coverage"]["unresolved_call_sites"] == 2


def test_same_file_calls_are_node_counts_and_not_self_links(tmp_path):
    result = _graph(tmp_path, {"main.py": "def run(): return run()\nrun()\n"})
    assert not result["links"]
    assert result["nodes"][0]["internal_calls"] == 2
    assert result["coverage"]["resolved_call_sites"] == 2


def test_generated_source_and_sql_are_excluded(tmp_path):
    result = _graph(
        tmp_path,
        {
            "main.py": "def run(): return 1\n",
            "bundle.min.js": "function giant(){giant();}",
            "schema.sql": "SELECT 1;",
        },
    )
    assert [node["path"] for node in result["nodes"]] == ["main.py"]
    assert result["coverage"]["excluded_files"] == 2


def test_inventory_tree_retains_all_formats_and_reuses_deepest_graph_project(tmp_path):
    files = {
        "README.md": b"Shared documentation\n",
        "api/main.py": b"def run(): return 1\n",
        "api/nested/main.ts": b"export function run(){return 1;}\n",
        "api/nested/cache.generated.js": b"function generated(){return 1;}\n",
        "api/vendor/library.py": b"def library(): return 1\n",
        "web/settings.custom": b"Unknown format\n",
        "web/schema.sql": b"SELECT 1;\n",
        "web/asset.dat": b"\x00\x01\x02",
    }
    paths = []
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        paths.append(path)
    inventory = [inventory_file(path, tmp_path) for path in paths]
    analysis = analyze_languages(tmp_path, inventory)
    structure = {
        "projects": [
            {"id": "root", "path": "."},
            {"id": "api", "path": "api"},
            {"id": "nested", "path": "api/nested"},
            {"id": "web", "path": "web"},
        ]
    }
    graph = build_composition_graph(tmp_path, inventory, analysis, structure)
    records = {record["path"]: record for record in graph["inventory_files"]}
    nodes = {node["path"]: node for node in graph["nodes"]}
    assert list(records) == sorted(files)
    assert len(records) == len(inventory)
    assert sum(record["loc"] for record in records.values()) == sum(i.loc for i in inventory)
    assert set(nodes) == {"api/main.py", "api/nested/main.ts"}
    for item in inventory:
        record = records[item.path]
        assert record["loc"] == item.loc
        assert record["language"] == item.language
        assert record["mapped"] == (item.path in nodes)
        if item.path in nodes:
            assert record["project_id"] == nodes[item.path]["project_id"]
            assert record["project_path"] == nodes[item.path]["project_path"]
        else:
            assert record["mapping_reason"]
            assert "calls" not in record
    assert records["README.md"]["project_path"] == "."
    assert records["api/nested/cache.generated.js"]["project_id"] == "nested"
    assert records["web/asset.dat"]["loc"] == 0
    assert "Binary" in records["web/asset.dat"]["mapping_reason"]
    assert "Generated" in records["api/vendor/library.py"]["mapping_reason"]
    assert graph == build_composition_graph(
        tmp_path, list(reversed(inventory)), list(reversed(analysis)), structure
    )


def test_inventory_tree_helper_is_complete_and_pure_when_graph_is_unavailable(monkeypatch):
    def unexpected_read(*args, **kwargs):
        raise AssertionError("Inventory tree must not read files or source.")

    monkeypatch.setattr(graph_module, "_read_source", unexpected_read)
    inventory = [
        FileInventory("z/logo.dat", "unknown", 0, 0, 0, 4, is_binary=True),
        FileInventory("a/custom.data", "unknown", 10, 0, 10, 100),
    ]
    records = build_inventory_tree_files(inventory, {})
    assert [r["path"] for r in records] == ["a/custom.data", "z/logo.dat"]
    assert all(not r["mapped"] for r in records)
    assert all(r["project_id"] == "root" and r["project_path"] == "." for r in records)
    assert sum(r["loc"] for r in records) == 10
    assert records == build_inventory_tree_files(list(reversed(inventory)), {})


def test_inventory_tree_keeps_files_omitted_by_source_graph_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(graph_module, "MAX_GRAPH_FILES", 1)
    graph = _graph(tmp_path, {"a.py": "run()\n", "b.py": "other()\n"})
    assert len(graph["nodes"]) == 1
    assert [record["path"] for record in graph["inventory_files"]] == ["a.py", "b.py"]
    first, second = graph["inventory_files"]
    assert first["mapped"] is True
    assert second["mapped"] is False
    assert "Graph file limit" in second["mapping_reason"]


def test_inventory_tree_remains_available_without_any_eligible_source(tmp_path):
    graph = _graph(
        tmp_path,
        {"README.md": "Project description\n", "settings.custom": "custom configuration\n"},
    )
    assert graph["status"] == "unavailable"
    assert not graph["nodes"] and not graph["links"]
    assert [record["path"] for record in graph["inventory_files"]] == [
        "README.md",
        "settings.custom",
    ]
    assert all(not record["mapped"] for record in graph["inventory_files"])


def test_malformed_source_node_retains_size_and_reports_gap(tmp_path):
    result = _graph(tmp_path, {"broken.py": "def (:\n", "ok.py": "x=1\n"})
    assert len(result["nodes"]) == 2
    assert result["coverage"]["eligible_files"] == 2
    assert result["coverage"]["parsed_files"] == 1
    assert result["status"] == "partial"


def test_source_changed_to_symlink_is_not_read(tmp_path):
    path = tmp_path / "main.py"
    path.write_text("def run(): return run()\n")
    inventory = [inventory_file(path, tmp_path)]
    analysis = analyze_languages(tmp_path, inventory)
    path.unlink()
    path.symlink_to(Path(__file__))
    result = build_composition_graph(tmp_path, inventory, analysis, {})
    assert result["status"] == "unavailable"
    assert result["coverage"]["parsed_files"] == 0


def test_parent_directory_symlink_is_not_read(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "main.py").write_text("run()")
    (tmp_path / "link").symlink_to(real, target_is_directory=True)
    with pytest.raises(OSError):
        graph_module._read_source(tmp_path, "link/main.py")


def test_source_paths_outside_scope_are_rejected(tmp_path):
    for path in ["../main.py", "/tmp/main.py", "dir/../../main.py", "dir\\main.py"]:
        with pytest.raises(OSError):
            graph_module._read_source(tmp_path, path)


def test_caps_report_unknown_omissions_and_reconcile_retained_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(graph_module, "MAX_FILE_CALL_SITES", 2)
    result = _graph(tmp_path, {"main.py": "def run(): return 1\nrun();run();run();run()\n"})
    assert result["status"] == "partial"
    assert result["coverage"]["observed_call_sites"] == 2
    assert result["coverage"]["resolved_call_sites"] == 0
    assert result["coverage"]["limited_files"] == 1
    assert result["coverage"]["omitted_call_sites"] is None


def test_empty_graph_and_no_source_text_or_function_names_in_artifact(tmp_path):
    assert build_composition_graph(tmp_path, [], [], {})["status"] == "unavailable"
    result = _graph(
        tmp_path,
        {"main.py": "def PRIVATE_IDENTIFIER(): return 'SECRET_LITERAL'\nPRIVATE_IDENTIFIER()\n"},
    )
    assert "PRIVATE_IDENTIFIER" not in json.dumps(result)
    assert "SECRET_LITERAL" not in json.dumps(result)


def test_declared_unparsed_source_is_not_reparsed(tmp_path, monkeypatch):
    from codespyglass.languages import treesitter

    # Only the strict-parser fallback skips the reparse; the tolerant parser retries.
    monkeypatch.delattr(treesitter, "parse_source_tolerant")
    path = tmp_path / "main.py"
    path.write_text("run()\n")
    inventory = [inventory_file(path, tmp_path)]
    analysis = [replace(analyze_languages(tmp_path, inventory)[0], parsed=False)]
    assert (
        build_composition_graph(tmp_path, inventory, analysis, {})["coverage"]["parsed_files"] == 0
    )


@pytest.mark.parametrize(
    ("extension", "caller", "callee"),
    [
        (
            "py",
            "from helper import transform\ntransform()\n",
            "def transform(): pass\ntransform=unknown\n",
        ),
        (
            "js",
            "import {transform} from './helper'; transform();",
            "export function transform(){} transform=unknown;",
        ),
    ],
)
def test_rebound_target_symbol_is_not_resolved(tmp_path, extension, caller, callee):
    result = _graph(tmp_path, {f"main.{extension}": caller, f"helper.{extension}": callee})
    assert not result["links"]


def test_python_attribute_mutation_blocks_import_resolution(tmp_path):
    result = _graph(
        tmp_path,
        {
            "main.py": "import helper\nhelper.transform = other\nhelper.transform()\n",
            "helper.py": "def transform(): pass\n",
        },
    )
    assert not result["links"]


def test_multiple_csharp_namespaces_do_not_guess_static_method_owner(tmp_path):
    result = _graph(
        tmp_path,
        {
            "main.cs": "namespace Second; class A {void Run(){B.Transform();}}",
            "helper.cs": "namespace First {class B {public static void Transform(){}}} namespace Second {class C {}}",
        },
    )
    assert not result["links"]


def test_total_byte_cap_exact_boundary_marks_omissions_unknown(tmp_path, monkeypatch):
    monkeypatch.setattr(graph_module, "MAX_TOTAL_BYTES", len("value=1\n"))
    result = _graph(tmp_path, {"a.py": "value=1\n", "b.py": "run()\n"})
    assert result["status"] == "partial"
    assert result["coverage"]["parsed_files"] == 1
    assert result["coverage"]["omitted_call_sites"] is None


def test_file_cap_and_total_call_site_cap_are_explicit(tmp_path, monkeypatch):
    monkeypatch.setattr(graph_module, "MAX_GRAPH_FILES", 1)
    monkeypatch.setattr(graph_module, "MAX_CALL_SITES", 2)
    result = _graph(tmp_path, {"a.py": "unknown();unknown();unknown()\n", "b.py": "unknown()\n"})
    assert len(result["nodes"]) == 1
    assert result["coverage"]["omitted_files"] == 1
    assert result["coverage"]["observed_call_sites"] == 2
    assert result["coverage"]["unresolved_call_sites"] == 2
    assert result["coverage"]["omitted_call_sites"] is None


@pytest.mark.parametrize(
    ("extension", "source"),
    [
        ("go", "package app\nfunc run(){ other(); }"),
        ("rb", "def run\n other()\nend"),
        ("c", "void run(){other();}"),
        ("cpp", "void run(){other();}"),
        ("kt", "fun run(){other()}"),
        ("sh", "run(){ other; };"),
        ("ps1", "function Run { Other }"),
        ("rs", "fn run(){other();}"),
        ("scala", "def run()={other();}"),
    ],
)
def test_other_imperative_languages_keep_unknown_call_coverage(tmp_path, extension, source):
    result = _graph(tmp_path, {f"main.{extension}": source})
    assert result["coverage"]["parsed_files"] == 1
    assert result["coverage"]["observed_call_sites"] == 1
    assert result["coverage"]["unresolved_call_sites"] == 1
    assert not result["links"]


@pytest.mark.parametrize(
    "body",
    [
        "function run({foo}){foo();}",
        "try {} catch(foo){foo();}",
        "const {foo}=other; foo();",
        "const [foo]=other; foo();",
    ],
)
def test_js_destructuring_and_catch_bindings_shadow_imports(tmp_path, body):
    result = _graph(
        tmp_path,
        {
            "main.js": "import {foo} from './helper'; " + body,
            "helper.js": "export function foo(){}",
        },
    )
    assert not result["links"]


@pytest.mark.parametrize(
    "body",
    [
        "try: pass\nexcept Exception as foo: foo()\n",
        "match data:\n case {'foo': foo}: foo()\n",
        "match data:\n case [*foo]: foo()\n",
        "match data:\n case {**foo}: foo()\n",
    ],
)
def test_python_exception_and_pattern_bindings_shadow_imports(tmp_path, body):
    result = _graph(
        tmp_path, {"main.py": "from helper import foo\n" + body, "helper.py": "def foo(): pass\n"}
    )
    assert not result["links"]


@pytest.mark.parametrize(
    ("extension", "caller", "callee"),
    [
        (
            "java",
            "package app; import external.Util; class Main {void run(){Util.go();}}",
            "package app; class Util {static void go(){}}",
        ),
        (
            "cs",
            "namespace App {using Util = External.Util; class Main {void Run(){Util.Go();}}}",
            "namespace App; class Util {public static void Go(){}}",
        ),
        (
            "php",
            "<?php namespace App; use External\\Util; function run(){Util::go();}",
            "<?php namespace App; class Util {public static function go(){}}",
        ),
    ],
)
def test_explicit_class_imports_prevent_ambiguous_same_namespace_lookup(
    tmp_path, extension, caller, callee
):
    result = _graph(tmp_path, {f"main.{extension}": caller, f"helper.{extension}": callee})
    assert not result["links"]


def test_nested_java_class_requires_qualification(tmp_path):
    result = _graph(
        tmp_path,
        {
            "main.java": "package app; class Main {void run(){Util.go();}}",
            "helper.java": "package app; class Outer {static class Util {static void go(){}}}",
        },
    )
    assert not result["links"]


def test_syntax_capped_units_do_not_resolve_potentially_rebound_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(graph_module, "MAX_SYNTAX_NODES", 9)
    result = _graph(
        tmp_path,
        {
            "main.py": "from helper import foo\nfoo()\nx=1\nx=2\nx=3\nfoo=other\n",
            "helper.py": "def foo(): pass\n",
        },
    )
    assert result["coverage"]["limited_files"] > 0
    assert not result["links"]
