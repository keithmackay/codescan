import json

import pytest

from codespyglass.insights.module_graph import _expand_rust, _feedback_edges, build_module_graph

STRUCTURE = {"projects": [{"id": "root", "path": "."}]}


def _project(tmp_path, sources):
    files = []
    for path, text in sources.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        files.append(
            {
                "path": path,
                "loc": text.count("\n") + 1,
                "language": "x",
                "is_binary": False,
                "file_category": "dependency_metadata"
                if path.endswith(("Cargo.toml", "package.json"))
                else "source_code",
            }
        )
    return files


def _edges(graph):
    return {(edge["source"], edge["target"]): edge for edge in graph["edges"]}


def test_python_imports_connect_modules_and_report_cycles_with_a_cut_candidate(tmp_path):
    files = _project(
        tmp_path,
        {
            "app/api/routes.py": "from app.core import models\nfrom app.core.models import X\n"
            "import app.db.store\nimport os\n",
            "app/core/models.py": "from ..db import store\n",
            "app/db/store.py": "from app.core.models import X  # back reference\n",
            "app/db/__init__.py": "",
            "tests/test_api.py": "from app.api import routes\n",
        },
    )
    graph = build_module_graph(tmp_path, files, STRUCTURE)
    edges = _edges(graph)

    assert graph["status"] == "completed"
    assert ("app/api", "app/core") in edges and ("app/api", "app/db") in edges
    assert graph["cycles"] == [["app/core", "app/db"]]
    assert edges[("app/core", "app/db")]["in_cycle"] and edges[("app/db", "app/core")]["in_cycle"]
    # Exactly one of the two opposing edges is proposed as the dependency to remove.
    assert edges[("app/core", "app/db")]["feedback"] != edges[("app/db", "app/core")]["feedback"]
    assert not edges[("app/api", "app/core")]["in_cycle"]
    tests = next(module for module in graph["modules"] if module["id"] == "tests")
    assert tests["is_test"] and tests["fan_out"] == 1
    assert graph["coverage"]["imports_external_or_unresolved"] == 1  # `import os`


def test_rust_typescript_and_csharp_imports_resolve_inside_the_project(tmp_path):
    files = _project(
        tmp_path,
        {
            "Cargo.toml": '[package]\nname = "my-crate"\n',
            "src/main.rs": "use crate::db::{pool::Pool, self};\nuse serde::Serialize;\n",
            "src/db/mod.rs": "pub mod pool;\n",
            "src/db/pool.rs": "use super::super::config::Settings;\n",
            "src/config.rs": "pub struct Settings;\n",
            "tests/it.rs": "use my_crate::db::pool::Pool;\n",
            "web/package.json": '{"name": "web"}',
            "web/src/pages/home.tsx": "import { Button } from '../ui/button';\n"
            "import x from '@/lib/api';\nimport React from 'react';\n",
            "web/src/ui/button.tsx": "export const Button = 1;\n",
            "web/src/lib/api.ts": "export default 1;\n",
            "svc/Api/Controller.cs": "using Company.Domain;\nusing System.Text;\n"
            "namespace Company.Api;\n",
            "svc/Domain/Order.cs": "namespace Company.Domain\n{\n}\n",
        },
    )
    edges = _edges(build_module_graph(tmp_path, files, STRUCTURE))

    assert ("src", "src/db") in edges
    assert ("src/db", "src") in edges  # pool.rs -> config.rs via super::super
    assert ("tests", "src/db") in edges  # crate name with hyphen resolves to its own source
    assert ("web/src/pages", "web/src/ui") in edges and ("web/src/pages", "web/src/lib") in edges
    assert ("svc/Api", "svc/Domain") in edges


def test_graph_records_paths_and_counts_but_never_source_text(tmp_path):
    files = _project(
        tmp_path,
        {
            "a/one.py": "from b import two\nAPI_KEY = 'super-secret-value'\n",
            "b/two.py": "VALUE = 'another-private-literal'\n",
        },
    )
    text = json.dumps(build_module_graph(tmp_path, files, STRUCTURE))

    assert "super-secret-value" not in text and "another-private-literal" not in text
    assert '"from": "a/one.py"' in text


def test_missing_unsupported_and_empty_inputs_degrade_without_raising(tmp_path):
    files = _project(
        tmp_path, {"a/one.py": "import b.two\n", "b/two.py": "", "c/q.sql": "select 1"}
    )
    files.append(
        {"path": "gone/x.py", "loc": 1, "is_binary": False, "file_category": "source_code"}
    )
    files.append({"path": "../escape.py", "loc": 1, "is_binary": False,
                  "file_category": "source_code"})  # fmt: skip

    graph = build_module_graph(tmp_path, files, STRUCTURE)
    empty = build_module_graph(tmp_path, [], STRUCTURE)

    assert graph["status"] == "partial"
    assert graph["coverage"]["files_unreadable"] == 2
    assert graph["coverage"]["files_unsupported_language"] == 1
    assert ("a", "b") in _edges(graph)
    assert empty["status"] == "unavailable" and empty["modules"] == []


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("crate::a::b", ["crate::a::b"]),
        ("crate::a::{b, c::{d as e, f}, g::*}", ["crate::a::b", "crate::a::c::d", "crate::a::c::f",
                                                 "crate::a::g::*"]),
        ("std::io::Read as _", ["std::io::Read"]),
    ],
)  # fmt: skip
def test_rust_use_trees_expand_to_plain_paths(spec, expected):
    assert _expand_rust(spec) == expected


def test_feedback_edges_prefer_cutting_the_lightest_dependency():
    weights = {("a", "b"): 9, ("b", "c"): 7, ("c", "a"): 1}

    assert _feedback_edges(["a", "b", "c"], weights) == {("c", "a")}
