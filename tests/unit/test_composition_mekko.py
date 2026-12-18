"""Exercise the actual shared Mekko geometry algorithm without a browser."""

from __future__ import annotations

import json
import shutil
import subprocess
from html.parser import HTMLParser

import pytest

from codespyglass.renderers.composition_mekko import MEKKO_CONTROLLER, MEKKO_MARKUP


def _series(nodes, *, maximum=2000):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to execute the shared JavaScript geometry algorithm")
    script = (
        MEKKO_CONTROLLER
        + "\nconst fs=require('fs'); const input=JSON.parse(fs.readFileSync(0,'utf8'));"
        + "const original=JSON.stringify(input);"
        + "const compare=(a,b)=>a<b?-1:a>b?1:0;"
        + f"const result=buildMekkoSeries(input,compare,{maximum});"
        + "result.inputUnchanged=JSON.stringify(input)===original;"
        + "result.originalNodes=result.groups.every(g=>g.segments.every(s=>s.aggregate||input.includes(s.node)));"
        + "process.stdout.write(JSON.stringify(result));"
    )
    completed = subprocess.run(
        [node, "-e", script],
        input=json.dumps(nodes),
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    return json.loads(completed.stdout)


def _module(path, loc, project):
    return {"id": path, "path": path, "loc": loc, "project_path": project}


def test_application_width_and_module_height_make_area_proportional_to_loc():
    nodes = [
        _module("a/two.ts", 100, "a"),
        _module("b/one.ts", 400, "b"),
        _module("a/one.ts", 100, "a"),
        _module("a/empty.ts", 0, "a"),
    ]
    result = _series(nodes)
    assert result["totalLoc"] == 600
    assert result["zeroLocFiles"] == 1
    assert result["renderedFiles"] == 3
    assert result["inputUnchanged"] and result["originalNodes"]
    first, second = result["groups"]
    assert first["scope"] == "a" and second["scope"] == "b"
    assert first["x1"] - first["x0"] == pytest.approx(1 / 3)
    assert second["x1"] - second["x0"] == pytest.approx(2 / 3)
    for group in result["groups"]:
        assert sum(segment["loc"] for segment in group["segments"]) == group["loc"]
        assert group["segments"][0]["y0"] == 0
        assert group["segments"][-1]["y1"] == 1
        for segment in group["segments"]:
            area = (group["x1"] - group["x0"]) * (segment["y1"] - segment["y0"])
            assert area == pytest.approx(segment["loc"] / result["totalLoc"])
    assert [s["id"] for s in first["segments"]] == ["a/one.ts", "a/two.ts"]
    assert result == _series(list(reversed(nodes)))


def test_aggregation_preserves_application_widths_and_all_loc():
    nodes = [
        _module(f"app{index % 2}/{index}.ts", index + 1, f"app{index % 2}") for index in range(10)
    ]
    full = _series(nodes)
    limited = _series(nodes, maximum=3)
    assert limited["totalLoc"] == full["totalLoc"] == 55
    assert limited["renderedFiles"] == 3
    assert limited["aggregatedFiles"] == 7
    assert sum(len(g["segments"]) for g in limited["groups"]) == 5
    for full_group, group in zip(full["groups"], limited["groups"], strict=True):
        assert group["loc"] == full_group["loc"]
        assert (group["x0"], group["x1"]) == (full_group["x0"], full_group["x1"])
        assert sum(s["loc"] for s in group["segments"]) == group["loc"]
        assert group["segments"][-1]["aggregate"] is True
        assert group["segments"][-1]["y1"] == 1
    retained = {s["id"] for g in limited["groups"] for s in g["segments"] if not s["aggregate"]}
    assert retained == {"app1/9.ts", "app0/8.ts", "app1/7.ts"}


def test_large_module_set_combines_remainder_without_minimum_area_distortion():
    nodes = [_module(f"app/{index}.ts", index + 1, "app") for index in range(2501)]
    result = _series(nodes)
    assert result["renderedFiles"] == 2000
    assert result["aggregatedFiles"] == 501
    assert result["totalLoc"] == sum(n["loc"] for n in nodes)
    group = result["groups"][0]
    assert len(group["segments"]) == 2001
    remainder = group["segments"][-1]
    assert remainder["moduleCount"] == 501
    assert remainder["loc"] == sum(range(1, 502))
    assert remainder["shareOfTotal"] == pytest.approx(remainder["loc"] / result["totalLoc"])


@pytest.mark.parametrize("nodes", [[], [_module("empty.ts", 0, ".")]])
def test_empty_and_zero_line_inputs_have_no_fabricated_areas(nodes):
    result = _series(nodes)
    assert result["groups"] == []
    assert result["totalLoc"] == 0
    assert result["positiveFiles"] == 0
    assert result["zeroLocFiles"] == len(nodes)
    assert result["renderedFiles"] == result["aggregatedFiles"] == 0


def test_hostile_paths_remain_plain_data_and_are_never_interpreted_by_geometry():
    hostile = '</script><img src=x onerror="alert(1)">'
    result = _series([_module(hostile, 10, hostile)])
    assert result["groups"][0]["scope"] == hostile
    assert result["groups"][0]["segments"][0]["node"]["path"] == hostile
    assert result["totalLoc"] == 10


class _MarkupAudit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = {}
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "id" in attributes:
            assert attributes["id"] not in self.elements
            self.elements[attributes["id"]] = (tag, attributes)
        if tag == "script":
            self.scripts.append(attributes)


def test_markup_names_the_chart_and_keeps_inactive_view_hidden_without_scripts():
    audit = _MarkupAudit()
    audit.feed(MEKKO_MARKUP)
    assert "hidden" in audit.elements["cg-mekko-view"][1]
    svg_tag, svg = audit.elements["cg-mekko-canvas"]
    assert svg_tag == "svg" and svg["role"] == "group"
    assert all(key in audit.elements for key in svg["aria-labelledby"].split())
    assert svg["aria-describedby"] in audit.elements
    assert audit.elements["cg-mekko-count"][1]["role"] == "status"
    assert not audit.scripts
