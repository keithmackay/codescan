import hashlib
import html
import json
from html.parser import HTMLParser
from importlib.resources import files

from codespyglass.renderers.composition_graph import render_composition_graph


class GraphAudit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.current_script = None
        self.ids = []
        self.labels = []
        self.inputs = []
        self.tags = []
        self.external_scripts = []
        self.buttons = []
        self.legend_circles = []
        self.in_legend = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append(tag)
        if attrs.get("id"):
            self.ids.append(attrs["id"])
        if tag == "script":
            self.current_script = {"id": attrs.get("id"), "text": ""}
            self.scripts.append(self.current_script)
            if attrs.get("src"):
                self.external_scripts.append(attrs["src"])
        if tag == "button":
            self.buttons.append(attrs)
        if tag == "label":
            self.labels.append(attrs.get("for"))
        if tag in {"input", "select"}:
            self.inputs.append(attrs.get("id"))
        if tag == "svg" and attrs.get("class") == "cg-size-key":
            self.in_legend = True
        if tag == "circle" and self.in_legend:
            self.legend_circles.append((float(attrs["cx"]), float(attrs["r"])))

    def handle_endtag(self, tag):
        if tag == "script":
            self.current_script = None
        if tag == "svg":
            self.in_legend = False

    def handle_data(self, data):
        if self.current_script is not None:
            self.current_script["text"] += data


def sample_payload(path="src/main.py"):
    return {
        "version": "1.1",
        "status": "partial",
        "node_unit": "file",
        "nodes": [
            {
                "id": path,
                "path": path,
                "label": path,
                "loc": 90,
                "diameter": 160,
                "purpose": {
                    "summary": "Application entry point.",
                    "basis": "path_heuristic",
                    "confidence": "low",
                },
                "callable_count": 1,
                "project_path": ".",
                "project_id": "root",
                "language": "python",
                "internal_calls": 1,
            }
        ],
        "links": [],
        "coverage": {
            "eligible_files": 1,
            "parsed_files": 1,
            "observed_call_sites": 2,
            "resolved_call_sites": 1,
            "unresolved_call_sites": 1,
            "omitted_call_sites": 0,
        },
        "limitations": ["Dynamic calls remain unresolved."],
    }


def render(payload):
    return render_composition_graph(
        payload, escape=lambda value: html.escape(str(value), quote=True)
    )


def test_graph_payload_is_lossless_and_cannot_inject_html_or_script():
    hostile = '</ScRiPt><img src="x" onerror="alert(1)"><script>alert(2)</script>&\u2028\u2029'
    payload = sample_payload(hostile)
    payload["limitations"] = [hostile]
    rendered = render(payload)
    audit = GraphAudit()
    audit.feed(rendered)
    inert = next(
        item["text"] for item in audit.scripts if item["id"] == "codespyglass-code-map-data"
    )
    assert json.loads(inert) == payload
    assert "<" not in inert and "&" not in inert
    assert "img" not in audit.tags
    assert hostile not in rendered
    assert len(audit.scripts) == 3
    assert not audit.external_scripts
    assert len(audit.ids) == len(set(audit.ids))
    assert set(audit.inputs) <= set(audit.labels)


def test_renderer_explains_fitted_overview_and_inspection_size():
    rendered = render(sample_payload())
    assert "Node diameter is directly proportional to nonblank LOC" in rendered
    assert "32-pixel minimum at base zoom" in rendered
    assert "The full-map overview may shrink nodes to fit" in rendered
    assert "Fit full graph" in rendered
    assert "Zoom in or out" in rendered
    assert "Files from the same application stay together" in rendered
    assert "Nodes stay at least 32 pixels wide" not in rendered
    assert "Center largest module" not in rendered
    assert "Size bucket" not in rendered
    assert "septile" not in rendered.lower()
    assert "cg-size-key" not in rendered
    audit = GraphAudit()
    audit.feed(rendered)
    assert not audit.legend_circles


def test_renderer_omits_obsolete_legacy_size_explanation_but_retains_original_data():
    payload = sample_payload()
    payload["version"] = "1.0"
    payload["nodes"][0]["septile"] = 7
    payload["limitations"].append(
        "Seven diameters use descending nonblank LOC ranks with nearly equal file counts."
    )
    rendered = render(payload)
    audit = GraphAudit()
    audit.feed(rendered)
    inert = next(
        item["text"] for item in audit.scripts if item["id"] == "codespyglass-code-map-data"
    )
    assert json.loads(inert) == payload
    # Old saved evidence remains intact, while the active reader explanation is current.
    assert "<li>Seven diameters" not in rendered
    assert "32-pixel minimum" in rendered


def test_no_graph_and_empty_graph_explain_missing_collection_without_loading_d3():
    old = render(None)
    assert "predates code-map collection" in old
    assert "<script" not in old
    payload = sample_payload()
    payload["nodes"] = []
    rendered = render(payload)
    assert "No eligible source files" in rendered
    assert "<script" not in rendered


def test_collection_cap_with_unknown_omitted_count_is_visible():
    payload = sample_payload()
    payload["coverage"]["omitted_call_sites"] = None
    rendered = render(payload)
    assert "Collection reached a safety limit" in rendered
    assert "their number is unknown" in rendered


def test_bundled_d3_asset_is_exact_pinned_upstream_and_retains_license():
    vendor = files("codespyglass.renderers").joinpath("vendor")
    source = vendor.joinpath("d3.v7.9.0.min.js").read_bytes()
    assert hashlib.sha256(source).hexdigest() == (
        "f2094bbf6141b359722c4fe454eb6c4b0f0e42cc10cc7af921fc158fceb86539"
    )
    assert b"d3js.org v7.9.0" in source
    assert "Mike Bostock" in vendor.joinpath("D3-LICENSE.txt").read_text()
    assert "</script" not in source.decode().lower()


def test_full_file_tree_metadata_is_embedded_without_turning_paths_into_markup():
    payload = sample_payload()
    hostile = "<img src=x onerror=alert(1)>.custom"
    payload["inventory_files"] = [
        {
            "path": "src/main.py",
            "loc": 90,
            "language": "Python",
            "project_id": "root",
            "project_path": ".",
            "mapped": True,
        },
        {
            "path": "__proto__/" + hostile,
            "loc": 4,
            "language": "unknown",
            "project_id": "root",
            "project_path": ".",
            "mapped": False,
            "mapping_reason": hostile,
        },
    ]
    rendered = render(payload)
    audit = GraphAudit()
    audit.feed(rendered)
    assert "cg-file-tree" in audit.ids
    assert "cg-tree-body" in audit.ids
    assert "cg-tree-search" in audit.inputs
    assert "All inventoried files appear here" in rendered
    assert "Not mapped" in rendered
    assert "img" not in audit.tags
    inert = next(
        item["text"] for item in audit.scripts if item["id"] == "codespyglass-code-map-data"
    )
    assert json.loads(inert) == payload
    assert set(audit.inputs) <= set(audit.labels)
    assert len(audit.ids) == len(set(audit.ids))


def test_inventory_only_project_keeps_tree_when_no_module_is_mapped():
    payload = sample_payload()
    payload["nodes"] = []
    payload["status"] = "unavailable"
    payload["inventory_files"] = [
        {
            "path": "README.md",
            "loc": 12,
            "language": "Markdown",
            "project_id": "root",
            "project_path": ".",
            "mapped": False,
            "mapping_reason": "Not an imperative source module.",
        }
    ]
    rendered = render(payload)
    audit = GraphAudit()
    audit.feed(rendered)
    assert "No eligible source files" in rendered
    assert "cg-file-tree" in audit.ids
    assert "cg-canvas" in audit.ids
    assert len(audit.scripts) == 3
    assert not audit.external_scripts
    inert = next(
        item["text"] for item in audit.scripts if item["id"] == "codespyglass-code-map-data"
    )
    assert json.loads(inert)["inventory_files"][0]["path"] == "README.md"


def test_application_legend_is_at_top_before_tree_controls_and_chart():
    rendered = render(sample_payload())
    legend = rendered.index('id="cg-colors"')
    assert rendered.index('id="cg-heading"') < legend
    assert legend < rendered.index('id="cg-project"')
    assert legend < rendered.index('id="cg-file-tree"')
    assert legend < rendered.index('id="cg-canvas"')
    assert rendered.count('id="cg-colors"') == 1
    assert "Application colors" in rendered


def test_single_view_button_precedes_zoom_controls_and_keeps_shared_report_data():
    rendered = render(sample_payload())
    audit = GraphAudit()
    audit.feed(rendered)
    toggle = next(button for button in audit.buttons if button.get("id") == "cg-view-toggle")
    assert toggle["type"] == "button"
    assert set(toggle["aria-controls"].split()) == {"cg-node-view", "cg-mekko-view"}
    assert ">Show Mekko</button>" in rendered
    assert "cg-view-graph" not in audit.ids
    assert "cg-view-mekko" not in audit.ids
    assert "cg-view-toggle" not in audit.inputs
    assert {
        "cg-node-view",
        "cg-mekko-view",
        "cg-mekko-canvas",
        "cg-graph-controls",
        "cg-chart-controls",
    } <= set(audit.ids)
    assert set(audit.inputs) <= set(audit.labels)
    assert rendered.index('id="cg-colors"') < rendered.index('id="cg-view-toggle"')
    assert rendered.index('id="cg-view-toggle"') < rendered.index('id="cg-zoom-in"')
    assert rendered.index('id="cg-zoom-in"') < rendered.index('id="cg-zoom-out"')
    assert rendered.index('id="cg-zoom-out"') < rendered.index('id="cg-reset"')
    assert len(audit.scripts) == 3
    inert = next(
        item["text"] for item in audit.scripts if item["id"] == "codespyglass-code-map-data"
    )
    assert json.loads(inert) == sample_payload()
