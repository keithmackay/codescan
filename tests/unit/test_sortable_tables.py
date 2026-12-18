"""Execute the bundled table controller against a small native-DOM fixture."""

import json
import shutil
import subprocess

import pytest

from codespyglass.renderers.sortable_tables import (
    _CONTROLLER,
    SORTABLE_TABLE_STYLE,
    render_sortable_tables_script,
)

NODE = shutil.which("node")
_NODE_FIXTURE = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0,'utf8'));
let document;
class Element {
  constructor(attributes={}) { this.attributes = new Map(Object.entries(attributes).map(([key,value])=>[key,String(value)])); this.listeners = new Map(); }
  getAttribute(name) { return this.attributes.has(name) ? this.attributes.get(name) : null; }
  hasAttribute(name) { return this.attributes.has(name); }
  setAttribute(name,value) { this.attributes.set(name,String(value)); }
  removeAttribute(name) { this.attributes.delete(name); }
  addEventListener(name,callback) { if (!this.listeners.has(name)) this.listeners.set(name,[]); this.listeners.get(name).push(callback); }
  set innerHTML(_) { throw new Error('HTML replacement must not be used'); }
}
class Indicator extends Element {
  constructor() { super({'aria-hidden':'true'}); this.textContent = '↕'; }
}
class Button extends Element {
  constructor(label,id) { super(); this.id=id; this.disabled=true; this.indicator=new Indicator(); this.childNodes=[{textContent:label+' '},this.indicator]; }
  querySelector(selector) { if (selector === '.sys-sort-indicator') return this.indicator; return null; }
  focus() { document.activeElement=this; }
  click() { if (!this.disabled) for (const callback of this.listeners.get('click') || []) callback({currentTarget:this}); }
}
class Header extends Element {
  constructor(spec,index,tableIndex) { super({'data-sort-type':spec.type,'aria-sort':'none'}); this.button=new Button(spec.label,`table-${tableIndex}-header-${index}`); }
  querySelector(selector) { return selector === 'button.sys-sort-button' ? this.button : null; }
}
class Cell extends Element {
  constructor(spec) { super(Object.hasOwn(spec,'raw') ? {'data-sort-value':spec.raw} : {}); this.textContent=String(spec.text ?? spec.raw ?? ''); this.colSpan=spec.colspan || 1; this.link={listener:()=>42}; this.disclosure={open:true}; }
}
class Row {
  constructor(spec) { this.id=spec.id; this.cells=spec.cells.map(cell=>new Cell(cell)); }
}
class Body {
  constructor(rows) { this.rows=rows.map(row=>new Row(row)); }
  appendChild(row) { const index=this.rows.indexOf(row); if (index>=0) this.rows.splice(index,1); this.rows.push(row); return row; }
}
class Table extends Element {
  constructor(spec,index) { super({'data-sortable':'','data-default-sort':spec.default ?? 2}); this.headers=spec.headers.map((header,column)=>new Header(header,column,index)); this.tHead={rows:[{cells:this.headers}]}; this.tBodies=(spec.bodies || [spec.rows || []]).map(rows=>new Body(rows)); }
}
const tables=input.tables.map((table,index)=>new Table(table,index));
const originalRows=new Set(), originalChildren=new WeakMap();
tables.forEach(table=>table.tBodies.forEach(body=>body.rows.forEach(row=>{ originalRows.add(row); originalChildren.set(row,row.cells.map(cell=>[cell,cell.link,cell.disclosure])); })));
document={activeElement:null,querySelectorAll:selector=>selector==='table[data-sortable]'?tables:[]};
const context={document};
function snapshot() {
  return {
    orders:tables.map(table=>table.tBodies.map(body=>body.rows.map(row=>row.id))),
    metadata:tables.map(table=>table.headers.map(header=>({sort:header.getAttribute('aria-sort'),label:header.button.getAttribute('aria-label'),indicator:header.button.indicator.textContent,hidden:header.button.indicator.getAttribute('aria-hidden'),disabled:header.button.disabled,listeners:(header.button.listeners.get('click') || []).length}))),
    focus:document.activeElement && document.activeElement.id,
    preserved:tables.every(table=>table.tBodies.every(body=>body.rows.every(row=>originalRows.has(row) && row.cells.every((cell,index)=>{ const original=originalChildren.get(row)[index]; return original[0]===cell && original[1]===cell.link && original[2]===cell.disclosure && cell.disclosure.open && cell.link.listener()===42; }))))
  };
}
vm.runInNewContext(input.script,context);
const initial=snapshot(), states=[];
if (input.rerun) vm.runInNewContext(input.script,context);
for (const action of input.actions || []) { const button=tables[action.table || 0].headers[action.column].button; button.focus(); button.click(); states.push(snapshot()); }
process.stdout.write(JSON.stringify({initial,states,final:snapshot()}));
"""


def _headers():
    return [
        {"label": "Language / file format", "type": "text"},
        {"label": "Files", "type": "number"},
        {"label": "Nonblank lines", "type": "number"},
    ]


def _row(name, loc, files=1, *, display=None):
    return {
        "id": name,
        "cells": [
            {"raw": name, "text": name},
            {"raw": files},
            {"raw": loc, "text": str(loc) if display is None else display},
        ],
    }


def _run(tables, actions=(), *, rerun=False):
    if not NODE:
        pytest.skip("Node.js is not installed; no extra dependency is required")
    completed = subprocess.run(
        [NODE, "-e", _NODE_FIXTURE],
        input=json.dumps(
            {"script": _CONTROLLER, "tables": tables, "actions": list(actions), "rerun": rerun}
        ),
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    return json.loads(completed.stdout)


def _table(rows, **extra):
    return {"headers": _headers(), "rows": rows, **extra}


def test_default_loc_sort_is_numeric_descending_and_header_metadata_is_accessible():
    result = _run(
        [
            _table(
                [
                    _row("small", 9, display="nine lines"),
                    _row("big", 1300, display="1,300"),
                    _row("middle", 80, display="eighty lines"),
                ]
            )
        ]
    )
    assert result["initial"]["orders"] == [[["big", "middle", "small"]]]
    headers = result["initial"]["metadata"][0]
    assert [header["sort"] for header in headers] == [None, None, "descending"]
    assert [header["indicator"] for header in headers] == ["↕", "↕", "▼"]
    assert headers[2]["label"] == "Nonblank lines, sort ascending"
    assert all(not header["disabled"] and header["hidden"] == "true" for header in headers)


def test_repeated_header_clicks_toggle_and_keep_original_ties_in_both_directions():
    result = _run(
        [
            _table(
                [_row("tie-first", 80), _row("small", 9), _row("tie-second", 80), _row("big", 1300)]
            )
        ],
        [{"column": 2}, {"column": 2}],
    )
    assert result["states"][0]["orders"] == [[["small", "tie-first", "tie-second", "big"]]]
    assert result["states"][0]["metadata"][0][2]["sort"] == "ascending"
    assert result["states"][0]["metadata"][0][2]["label"] == "Nonblank lines, sort descending"
    assert result["states"][1]["orders"] == [[["big", "tie-first", "tie-second", "small"]]]
    assert result["states"][1]["metadata"][0][2]["indicator"] == "▼"


def test_new_text_column_starts_ascending_and_text_ties_use_original_index():
    result = _run(
        [_table([_row("Zulu", 9), _row("alpha", 80), _row("ALPHA", 1300), _row("Beta", 20)])],
        [{"column": 0}, {"column": 0}, {"column": 1}],
    )
    assert result["states"][0]["orders"] == [[["alpha", "ALPHA", "Beta", "Zulu"]]]
    assert result["states"][1]["orders"] == [[["Zulu", "Beta", "alpha", "ALPHA"]]]
    assert result["states"][2]["metadata"][0][1]["sort"] == "ascending"
    assert result["states"][2]["orders"] == [[["Zulu", "alpha", "ALPHA", "Beta"]]]
    assert [header["sort"] for header in result["states"][2]["metadata"][0]] == [
        None,
        "ascending",
        None,
    ]


def test_decimals_zero_and_missing_numeric_values_sort_correctly_both_ways():
    rows = [
        _row("blank", ""),
        _row("zero", 0),
        _row("decimal-high", "80.5"),
        _row("dash", "—"),
        _row("decimal-low", "9.25"),
        _row("invalid", "not measured"),
    ]
    result = _run([_table(rows)], [{"column": 2}])
    assert result["initial"]["orders"] == [
        [["decimal-high", "decimal-low", "zero", "blank", "dash", "invalid"]]
    ]
    assert result["states"][0]["orders"] == [
        [["zero", "decimal-low", "decimal-high", "blank", "dash", "invalid"]]
    ]


def test_legacy_display_only_cells_have_safe_numeric_fallback():
    rows = [_row("nine", 9), _row("eighty", 80), _row("thousand", 1300), _row("percent", 12.5)]
    for row, display in zip(rows, ["9", "80", "1,300", "12.5%"], strict=True):
        row["cells"][2] = {"text": display}
    result = _run([_table(rows)])
    assert result["initial"]["orders"] == [[["thousand", "eighty", "percent", "nine"]]]


def test_colspan_messages_empty_bodies_and_multiple_tables_remain_independent():
    message = {"id": "empty", "cells": [{"text": "No inventoried files", "colspan": 3}]}
    result = _run(
        [
            _table([], bodies=[[message], [_row("low", 9), _row("high", 80)]]),
            _table([_row("second-low", 9), _row("second-high", 1300)]),
        ],
        [{"table": 0, "column": 2}],
    )
    assert result["initial"]["orders"] == [
        [["empty"], ["high", "low"]],
        [["second-high", "second-low"]],
    ]
    assert result["states"][0]["orders"] == [
        [["empty"], ["low", "high"]],
        [["second-high", "second-low"]],
    ]
    assert result["states"][0]["metadata"][1][2]["sort"] == "descending"


def test_sorting_moves_existing_nodes_preserving_links_disclosures_and_header_focus():
    result = _run(
        [_table([_row("<img src=x onerror=alert(1)>", 9), _row("safe", 80)])],
        [{"column": 2}, {"column": 0}],
        rerun=True,
    )
    assert result["initial"]["preserved"]
    assert all(state["preserved"] for state in result["states"])
    assert result["states"][0]["focus"] == "table-0-header-2"
    assert result["states"][1]["focus"] == "table-0-header-0"
    assert all(header["listeners"] == 1 for header in result["final"]["metadata"][0])


def test_script_and_styles_are_self_contained_and_disabled_headers_remain_readable():
    script = render_sortable_tables_script()
    assert script.startswith("<script>") and script.endswith("</script>")
    assert script.count("<script>") == script.count("</script>") == 1
    assert "innerHTML" not in _CONTROLLER and "eval(" not in _CONTROLLER
    assert "https://" not in script and "fetch(" not in script
    assert (
        ".sys-sort-button:disabled{opacity:1;color:inherit;cursor:default}" in SORTABLE_TABLE_STYLE
    )
    assert ":focus-visible" in SORTABLE_TABLE_STYLE
