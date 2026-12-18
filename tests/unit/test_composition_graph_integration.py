"""Graph evidence survives real scans and shares the report's scope and data."""

import json
import subprocess
from html.parser import HTMLParser

import pytest

from codespyglass.renderers.html import render_html_report
from codespyglass.scan import write_scan


class _ReportData(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = {}
        self.current_script = None
        self.section_ids = []
        self.element_sections = {}
        self.buttons = {}
        self.current_button = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        identifier = attributes.get("id")
        if tag == "section":
            self.section_ids.append(identifier)
        if identifier:
            self.element_sections[identifier] = tuple(self.section_ids)
        if tag == "script":
            self.current_script = identifier
            if identifier:
                self.scripts[identifier] = ""
        elif tag == "button" and identifier:
            self.current_button = identifier
            self.buttons[identifier] = {"attributes": attributes, "text": ""}

    def handle_data(self, data):
        if self.current_script:
            self.scripts[self.current_script] += data
        if self.current_button:
            self.buttons[self.current_button]["text"] += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.current_script = None
        elif tag == "button":
            self.current_button = None
        elif tag == "section":
            self.section_ids.pop()


def _nested_sources(tmp_path):
    root = tmp_path / "system"
    root.mkdir()
    sources = {
        "api/main.py": (
            "from helper import transform\ndef run():\n    transform()\n    return transform()\n"
        ),
        "api/helper.py": "import main\ndef transform():\n    return main.run()\n",
        "api/unbound.py": ("from only_web import ghost\ndef ask():\n    return ghost()\n"),
        "web/main.js": (
            "import { transform } from './helper.js';\n"
            "export function run() { transform(); return transform(); }\n"
        ),
        "web/helper.js": (
            "import { run } from './main.js';\nexport function transform() { return run(); }\n"
        ),
        "web/only_web.py": "def ghost():\n    return 1\n",
    }
    for project in ("api", "web"):
        path = root / project
        path.mkdir()
        subprocess.run(["git", "init", "-q", str(path)], check=True)
    for name, source in sources.items():
        (root / name).write_text(source, encoding="utf-8")
    return root, sources


def test_nested_call_graph_reconciles_inventory_scopes_and_full_report_data(tmp_path):
    root, sources = _nested_sources(tmp_path)
    extras = {
        "README.md": "Shared documentation\n" * 100,
        "api/settings.custom": "Unsupported inventory format\n",
        "web/assets/image.dat": b"\x00binary fixture\x01",
        "web/cache.generated.js": "export function generatedOnly() {}\n",
        "web/untrusted & 'quoted'.custom": "Untrusted filename\n",
    }
    for name, value in extras.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else value.encode("utf-8"))
    output = tmp_path / "report"
    write_scan(
        root,
        output,
        vulnerability_mode=None,
        include_package_licenses=False,
        report_layout="overall",
        activity_view="aggregate",
    )
    data = json.loads((output / "results.json").read_text(encoding="utf-8"))
    graph = data["composition_graph"]
    assert data["composition_graph_contract_version"] == graph["version"] == "1.1"
    assert graph["sizing"]["method"] == "linear_diameter"
    assert graph["sizing"]["minimum_diameter"] == 32
    assert graph["sizing"]["reference_maximum_diameter"] == 160
    assert graph["sizing"]["unit"] == "css_px_at_base_zoom"
    nodes = {row["path"]: row for row in graph["nodes"]}
    inventory = {row["path"]: row for row in data["files"]}
    projects = {row["path"]: row["id"] for row in data["project_structure"]["projects"]}
    assert set(nodes) == set(sources)
    assert set(inventory) == set(sources) | set(extras)
    inventory_rows = graph["inventory_files"]
    assert [row["path"] for row in inventory_rows] == sorted(inventory)
    assert len(inventory_rows) == len(inventory)
    for row in inventory_rows:
        path = row["path"]
        project = path.split("/", 1)[0] if path.startswith(("api/", "web/")) else "."
        assert row["loc"] == inventory[path]["loc"]
        assert row["language"] == inventory[path]["language"]
        assert row["project_id"] == projects[project]
        assert row["project_path"] == project
        assert row["mapped"] is (path in nodes)
    assert inventory["web/assets/image.dat"]["is_binary"]
    assert inventory["web/assets/image.dat"]["loc"] == 0
    scale = 160 / max(row["loc"] for row in nodes.values())
    assert graph["sizing"]["loc_to_diameter"] == pytest.approx(scale)
    for path, node in nodes.items():
        assert node["id"] == path
        assert node["loc"] == inventory[path]["loc"]
        assert node["project_id"] == projects[path.split("/", 1)[0]]
        assert "septile" not in node
        assert node["diameter"] == pytest.approx(max(32, scale * node["loc"]))
        assert node["purpose"]["basis"] == "path_heuristic"
        assert node["purpose"]["confidence"] == "low"
        assert node["purpose"]["summary"]
        assert node["callable_count"] == 1
    equal_loc_pairs = [
        (left, right)
        for left in nodes.values()
        for right in nodes.values()
        if left["path"] != right["path"] and left["loc"] == right["loc"]
    ]
    assert equal_loc_pairs
    assert all(left["diameter"] == right["diameter"] for left, right in equal_loc_pairs)
    links = {(row["source"], row["target"]): row["calls"] for row in graph["links"]}
    assert links == {
        ("api/main.py", "api/helper.py"): 2,
        ("api/helper.py", "api/main.py"): 1,
        ("web/main.js", "web/helper.js"): 2,
        ("web/helper.js", "web/main.js"): 1,
    }
    assert graph["coverage"]["resolved_call_sites"] == sum(links.values()) == 6
    assert graph["coverage"]["unresolved_call_sites"] >= 1
    assert not any(source.split("/")[0] != target.split("/")[0] for source, target in links)
    html = (output / "report.html").read_text(encoding="utf-8")
    audit = _ReportData()
    audit.feed(html)
    assert "codespyglass-evidence-data" not in audit.scripts
    evidence_audit = _ReportData()
    evidence_audit.feed((output / "evidence.html").read_text(encoding="utf-8"))
    assert json.loads(evidence_audit.scripts["codespyglass-evidence-data"]) == data
    assert json.loads(audit.scripts["codespyglass-code-map-data"]) == graph
    assert "what-it-is" in audit.element_sections["composition-code-map"]
    assert "what-it-is" in audit.element_sections["cg-file-tree"]
    assert "composition-code-map" in audit.element_sections["cg-file-tree"]
    for identifier in (
        "cg-node-view",
        "cg-view-toggle",
        "cg-mekko-view",
        "cg-mekko-canvas",
    ):
        assert "what-it-is" in audit.element_sections[identifier]
        assert "composition-code-map" in audit.element_sections[identifier]
    assert html.index('id="cg-colors"') < html.index('id="cg-file-tree"')
    toggle = audit.buttons["cg-view-toggle"]
    assert toggle["text"].strip() == "Show Mekko"
    assert toggle["attributes"]["type"] == "button"
    assert set(toggle["attributes"]["aria-controls"].split()) == {
        "cg-node-view",
        "cg-mekko-view",
    }
    assert "cg-view-graph" not in audit.element_sections
    assert "cg-view-mekko" not in audit.element_sections
    assert html.index('id="cg-view-toggle"') < html.index('id="cg-zoom-in"')
    assert (
        html.index("1. Composition") < html.index("Functional code map") < html.index("2. Analysis")
    )
    # Windows forbids angle brackets in filenames. Exercise hostile saved-report
    # metadata in memory, while retaining the real portable inventory scan above.
    hostile_graph = json.loads(json.dumps(graph))
    hostile_path = "web/<img src=x onerror=alert(1)>.custom"
    for row in hostile_graph["inventory_files"]:
        if row["path"] == "web/untrusted & 'quoted'.custom":
            row["path"] = hostile_path
    hostile_html = render_html_report(
        "Saved hostile metadata", [], results_json=json.dumps({"composition_graph": hostile_graph})
    )
    hostile_audit = _ReportData()
    hostile_audit.feed(hostile_html)
    assert json.loads(hostile_audit.scripts["codespyglass-code-map-data"]) == hostile_graph
    assert hostile_path in {row["path"] for row in hostile_graph["inventory_files"]}
    assert "<img src=x onerror=alert(1)>" not in hostile_html


def test_graph_failure_is_sanitized_and_does_not_stop_scan(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()
    (root / "main.py").write_text("def run():\n    return 1\n", encoding="utf-8")

    def fail_graph(*args, **kwargs):
        raise RuntimeError("private source detail must not be included")

    monkeypatch.setattr("codespyglass.scan.build_composition_graph", fail_graph)
    output = tmp_path / "report"
    write_scan(root, output, vulnerability_mode=None, include_package_licenses=False)
    data = json.loads((output / "results.json").read_text(encoding="utf-8"))
    status = next(row for row in data["analyzers"] if row["name"] == "composition_graph")
    assert status["status"] == "failed"
    assert data["files"][0]["path"] == "main.py"
    assert data["language_analysis"]["files"][0]["parsed"]
    tree_files = data["composition_graph"]["inventory_files"]
    assert len(tree_files) == 1
    assert tree_files[0]["path"] == "main.py"
    assert tree_files[0]["mapped"] is False
    assert "private source detail" not in json.dumps(data)
    html = (output / "report.html").read_text(encoding="utf-8")
    assert "private source detail" not in html
    assert "2. Analysis" in html
    audit = _ReportData()
    audit.feed(html)
    assert "what-it-is" in audit.element_sections["cg-file-tree"]


def test_inventory_only_project_keeps_the_file_tree_without_callable_nodes(tmp_path):
    root = tmp_path / "documentation"
    root.mkdir()
    (root / "README.md").write_text("Project documentation\n", encoding="utf-8")
    (root / "settings.custom").write_text("Unsupported file format\n", encoding="utf-8")
    (root / "image.dat").write_bytes(b"\x00binary fixture")
    output = tmp_path / "report"
    write_scan(root, output, vulnerability_mode=None, include_package_licenses=False)
    data = json.loads((output / "results.json").read_text(encoding="utf-8"))
    graph = data["composition_graph"]
    assert graph["nodes"] == []
    assert {row["path"] for row in graph["inventory_files"]} == {
        "README.md",
        "settings.custom",
        "image.dat",
    }
    assert all(row["mapped"] is False for row in graph["inventory_files"])
    audit = _ReportData()
    audit.feed((output / "report.html").read_text(encoding="utf-8"))
    assert "what-it-is" in audit.element_sections["cg-file-tree"]
    assert json.loads(audit.scripts["codespyglass-code-map-data"]) == graph


def test_standalone_html_recovers_graph_from_serialized_results(tmp_path):
    root, _ = _nested_sources(tmp_path)
    output = tmp_path / "report"
    write_scan(
        root,
        output,
        vulnerability_mode=None,
        include_package_licenses=False,
        report_layout="overall",
        activity_view="aggregate",
    )
    serialized = (output / "results.json").read_text(encoding="utf-8")
    html = render_html_report("Saved graph", [], results_json=serialized)
    assert "Functional code map" in html
    audit = _ReportData()
    audit.feed(html)
    assert (
        json.loads(audit.scripts["codespyglass-code-map-data"])
        == json.loads(serialized)["composition_graph"]
    )
