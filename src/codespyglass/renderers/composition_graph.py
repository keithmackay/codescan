"""Offline D3 code map with a searchable, keyboard-accessible table equivalent."""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import lru_cache
from importlib.resources import files
from typing import Any

from codespyglass.renderers.composition_mekko import MEKKO_CONTROLLER, MEKKO_MARKUP, MEKKO_STYLE

GRAPH_STYLE = (
    """
.code-map{margin:1rem 0;padding:.85rem;border:1px solid var(--line,#cbd5e1);border-radius:8px;background:#fff;min-width:0}
.code-map [hidden]{display:none!important}
.code-map h3{font-size:1.15rem;margin:.1rem 0 .4rem}.code-map p{overflow-wrap:anywhere}
.cg-help,.cg-coverage,.cg-count,.cg-key{font-size:.83rem;color:#34485b}.cg-coverage{padding:.5rem .7rem;border-left:3px solid #075985;background:#eff6ff}
#cg-chart-controls{align-items:flex-start}.cg-zoom-controls{display:flex;align-items:flex-start;flex-wrap:wrap;flex:1 1 0;min-width:0;gap:.6rem}
.cg-controls{display:flex;align-items:end;flex-wrap:wrap;gap:.6rem;margin:.7rem 0}.cg-controls label{display:flex;flex-direction:column;gap:.2rem;font-size:.83rem;font-weight:650;flex:1 1 180px}
.cg-controls input,.cg-controls select,.code-map button{font:inherit;color:#10283f;border:1px solid #94a3b8;border-radius:5px;background:#fff;padding:.4rem .55rem;min-width:0;max-width:100%}
.code-map button{font-size:.82rem;cursor:pointer;background:#f1f5f9}.code-map button:hover{background:#e2e8f0}.code-map button:disabled{cursor:default;color:#64748b;background:#f8fafc}
.code-map :is(button,input,select,[tabindex]):focus-visible{outline:3px solid #f1a82b;outline-offset:3px}
.cg-map-layout{display:grid;grid-template-columns:minmax(230px,.7fr) minmax(0,2fr);gap:.8rem;align-items:start}.cg-cloud{min-width:0}.cg-tree-panel{border:1px solid #cbd5e1;border-radius:7px;background:#f8fafc;min-width:0;margin:0!important;padding:.5rem!important}.cg-tree-panel>summary{font-weight:750;font-size:.9rem}.cg-tree-panel label{display:flex;flex-direction:column;gap:.25rem;font-size:.8rem;margin:.6rem 0}.cg-tree-panel input{min-width:0;width:100%;box-sizing:border-box;font:inherit;padding:.4rem;border:1px solid #94a3b8;border-radius:4px}.cg-tree{max-height:370px;overflow:auto;padding:.25rem .15rem .25rem .8rem;font-size:.8rem}.cg-tree ul{list-style:none;margin:.2rem 0;padding-left:.8rem;border-left:2px solid var(--cg-tree-color,#64748b)}.cg-tree li{position:relative;margin:.2rem 0;padding-left:.15rem;overflow-wrap:anywhere}.cg-tree li:before{content:"";position:absolute;top:.8rem;left:-.8rem;width:.7rem;border-top:2px solid var(--cg-tree-color,#64748b)}.cg-tree details{margin:.1rem 0!important;padding:0!important;border:0!important}.cg-tree summary{font-size:.8rem!important;overflow-wrap:anywhere;cursor:pointer;min-height:24px;box-sizing:border-box;padding:.15rem 0;line-height:1.4}.cg-tree .cg-tree-file{font-size:.78rem;display:block;max-width:100%;text-align:left;overflow-wrap:anywhere;white-space:normal;background:#fff;border-left:3px solid var(--cg-tree-color,#64748b)}.cg-tree-file[aria-pressed="true"]{outline:2px solid #10283f;outline-offset:1px}.cg-tree-unmapped{font-size:.7rem;color:#526579;margin-left:.3rem}.cg-tree-count{font-size:.76rem;color:#526579}.cg-tree-more{font-size:.75rem!important}.cg-canvas{width:100%;height:480px;border:1px solid #cbd5e1;border-radius:7px;background:#f8fafc;display:block;touch-action:pan-y}
.cg-canvas text{font:10px system-ui,sans-serif;fill:#10283f;pointer-events:none;paint-order:stroke;stroke:#fff;stroke-width:3px;stroke-linejoin:round}
.cg-node{cursor:pointer;stroke:#fff;stroke-width:2px}.cg-node.is-selected{stroke:#10283f;stroke-width:4px}.cg-node:focus{outline:none;stroke:#10283f;stroke-width:5px}
.cg-color-key{display:flex;flex-wrap:wrap;gap:.35rem .8rem;font-size:.8rem}.cg-color-key span{display:inline-flex;align-items:center;gap:.3rem;overflow-wrap:anywhere}.cg-swatch{display:inline-block;width:11px;height:11px;border:1px solid #34485b;border-radius:50%;flex-shrink:0}
.cg-detail{padding:.7rem;border:1px solid #94a3b8;border-radius:7px;background:#f8fafc;margin:.7rem 0;overflow-wrap:anywhere}.cg-detail h4{margin:.1rem 0 .5rem;font-size:1rem}.cg-detail ul{padding-left:1.3rem;font-size:.85rem}.cg-detail li{margin:.25rem 0}.cg-detail p{font-size:.85rem}
.cg-table-wrap{max-width:100%;overflow:auto;border:1px solid #cbd5e1;border-radius:7px}.cg-table{width:100%;table-layout:fixed;min-width:540px;font-size:.8rem}.cg-table th,.cg-table td{padding:.4rem;overflow-wrap:anywhere;vertical-align:top}.cg-table th:first-child{width:46%}.cg-table button{text-align:left;overflow-wrap:anywhere;max-width:100%}
.cg-pager{display:flex;gap:.6rem;align-items:center;flex-wrap:wrap;margin:.6rem 0;font-size:.83rem}.cg-error{color:#991b1b;font-weight:650}
@media(max-width:950px){.cg-map-layout{grid-template-columns:1fr}.cg-tree{max-height:300px}}
@media(max-width:600px){.code-map{padding:.6rem}.cg-canvas{height:370px}.cg-controls label{flex-basis:100%}.cg-controls{gap:.5rem}}
"""
    + MEKKO_STYLE
)

_MARKUP = """
<div class="cg-controls">
<label for="cg-project">Application / project<select id="cg-project"><option value="">All applications / projects</option></select></label>
<label for="cg-search">Find a file or functional area<input id="cg-search" type="search" placeholder="File, folder or language"></label>
<button type="button" id="cg-clear">Clear filters</button>
</div>
<div id="cg-chart-controls" class="cg-controls" role="group" aria-label="Composition chart controls">
<button type="button" id="cg-view-toggle" aria-controls="cg-node-view cg-mekko-view">Show Mekko</button>
<div id="cg-graph-controls" class="cg-zoom-controls" role="group" aria-label="Code map zoom controls">
<button type="button" id="cg-zoom-in" aria-label="Zoom in on code map">Zoom in</button>
<button type="button" id="cg-zoom-out" aria-label="Zoom out of code map">Zoom out</button>
<button type="button" id="cg-reset">Fit full graph</button>
</div></div>
<p class="cg-count" id="cg-count" role="status" aria-live="polite"></p>
<div class="cg-map-layout">
<details id="cg-file-tree" class="cg-tree-panel"><summary>Project files <span id="cg-tree-total"></span></summary>
<p class="cg-help">Folder lines use the same application colors as the map. All inventoried files appear here; files outside the call map are marked Not mapped.</p>
<label for="cg-tree-search">Find a project file<input id="cg-tree-search" type="search" placeholder="File, folder or language"></label>
<p id="cg-tree-count" class="cg-tree-count" role="status" aria-live="polite"></p>
<div id="cg-tree-body" class="cg-tree" tabindex="0" role="group" aria-label="Project file organization"></div>
</details>
<div class="cg-cloud"><div id="cg-node-view">
<svg id="cg-canvas" class="cg-canvas" role="group" aria-labelledby="cg-svg-title cg-svg-desc" tabindex="-1"><title id="cg-svg-title">Functional code map</title><desc id="cg-svg-desc">Each circle represents one source file or module. Larger circles have more lines. Thicker connections represent more statically resolved call sites. Select a circle, or use the searchable table below, for details. The complete map initially fits this window. Zoom in or out with the buttons and drag the background to pan. Arrow keys step between files from largest to smallest; Enter or Space opens details.</desc></svg>
<p class="cg-help">The complete graph fits this window. Files from the same application stay together; connections influence their positions. Zoom in or out, or drag the background to pan. Select a module to focus its connections and see its role, lines of code and calls; Fit full graph restores the overview. Small overview nodes can also be selected from the file tree or table. Arrow keys focus and magnify modules; Enter or Space opens details. Tab leaves the graph. Normal page scrolling is preserved.</p>
</div>
/*MEKKO_MARKUP*/
</div></div>
<section id="cg-detail" class="cg-detail" aria-labelledby="cg-detail-title" tabindex="-1" hidden></section>
<details id="cg-table-detail"><summary>Browse every mapped file and its call counts</summary>
<p class="cg-help">This table includes every file matching the filters, even when the visual map is capped. Incoming and outgoing values count resolved static call sites across files; calls within the file appear in its details.</p>
<div class="cg-pager"><button type="button" id="cg-prev">Previous page</button><span id="cg-page"></span><button type="button" id="cg-next">Next page</button></div>
<div class="cg-table-wrap" tabindex="0" role="group" aria-label="Code map files and call counts"><table class="cg-table"><caption>Mapped source files, largest first</caption><thead><tr><th scope="col">File / module</th><th scope="col">Nonblank lines</th><th scope="col">Incoming calls</th><th scope="col">Outgoing calls</th></tr></thead><tbody id="cg-body"></tbody></table></div>
</details>
""".replace("/*MEKKO_MARKUP*/", MEKKO_MARKUP)

_CONTROLLER = r"""
(() => {
  'use strict';
  /*MEKKO_CONTROLLER*/
  const get = id => document.getElementById(id), host = get('composition-code-map');
  if (!host) return;
  const status = get('cg-count');
  try {
    const data = JSON.parse(get('codespyglass-code-map-data').textContent);
    const d = window.d3, MAX_NODES = 1000, MAX_LINKS = 3000, PAGE = 25;
    const MIN_DIAMETER = 32, REFERENCE_DIAMETER = 160;
    if (!d || !Array.isArray(data.nodes) || !Array.isArray(data.links)) throw new Error('Graph data or bundled D3 is unavailable.');
    const text = (tag, value, cls) => { const el = document.createElement(tag); el.textContent = String(value); if (cls) el.className = cls; return el; };
    const number = value => Number.isFinite(value) ? value.toLocaleString('en-US') : '0';
    const stableCompare = (a,b) => a < b ? -1 : a > b ? 1 : 0;
    const maximumLoc = d.max(data.nodes, node => Math.max(0, Number(node.loc) || 0)) || 0;
    const pixelsPerLine = maximumLoc ? REFERENCE_DIAMETER / maximumLoc : 0;
    // Derive presentation from LOC even for saved maps with older diameter metadata.
    const nodes = data.nodes.map(node => ({...node, diameter: Math.max(MIN_DIAMETER, pixelsPerLine * Math.max(0, Number(node.loc) || 0))})).sort((a,b) => b.loc - a.loc || stableCompare(a.id,b.id));
    const byId = new Map(nodes.map(node => [node.id, node]));
    const links = data.links.filter(link => byId.has(link.source) && byId.has(link.target) && link.source !== link.target && link.calls > 0);
    const counts = new Map(nodes.map(node => [node.id, {incoming: 0, outgoing: 0, incomingLinks: [], outgoingLinks: []}]));
    links.forEach(link => {
      const source = counts.get(link.source), target = counts.get(link.target);
      source.outgoing += link.calls; source.outgoingLinks.push(link);
      target.incoming += link.calls; target.incomingLinks.push(link);
    });
    const inventoryFiles = (Array.isArray(data.inventory_files) ? data.inventory_files : nodes.map(node => ({...node, mapped: true}))).filter(file => file && typeof file.path === 'string').slice().sort((a,b) => stableCompare(a.path,b.path));
    const scopes = [...new Set([...nodes, ...inventoryFiles].map(node => String(node.project_path || '.')))].sort();
    const palette = ['#2563eb','#0f766e','#9333ea','#c2410c','#be185d','#475569','#854d0e','#0369a1'];
    const color = d.scaleOrdinal(scopes, palette), project = get('cg-project'), search = get('cg-search'), svg = d.select(get('cg-canvas'));
    scopes.forEach(scope => { const option = text('option', scope === '.' ? 'Shared / root' : scope); option.value = scope; project.append(option); });
    const legend = get('cg-colors');
    scopes.slice(0,24).forEach(scope => { const item = text('span', ''), swatch = text('i', '', 'cg-swatch'); swatch.style.backgroundColor = color(scope); swatch.setAttribute('aria-hidden', 'true'); item.append(swatch, document.createTextNode(scope === '.' ? 'Shared / root' : scope)); legend.append(item); });
    if (scopes.length > 24) legend.append(text('span', 'Colors repeat; select a file for its application.'));
    const viewport = svg.append('g'), edgeLayer = viewport.append('g'), nodeLayer = viewport.append('g');
    let filtered = nodes.slice(), page = 0, selected = null, layoutRequest = 0, layoutNodes = new Map(), revealedId = null, layoutBounds = null, activeView = 'graph', viewRequest = 0, projectRequest = 0;
    const zoom = d.zoom().scaleExtent([.005,8]).filter(event => event.type !== 'wheel' && event.type !== 'dblclick' && !event.ctrlKey && (!event.button || event.type === 'touchstart')).extent(() => [[0,0],[get('cg-canvas').clientWidth,get('cg-canvas').clientHeight]]).on('zoom', event => {
      viewport.attr('transform', event.transform);
      const limits = zoom.scaleExtent();
      get('cg-zoom-out').disabled = event.transform.k <= limits[0] * (1 + 1e-9);
      get('cg-zoom-in').disabled = event.transform.k >= limits[1] * (1 - 1e-9);
    });
    svg.call(zoom).on('dblclick.zoom', null);
    const fitGraph = () => {
      if (!layoutBounds) { svg.call(zoom.transform, d.zoomIdentity); return; }
      const canvas = get('cg-canvas'), [[x0,y0],[x1,y1]] = layoutBounds;
      const scale = Math.max(.00001, Math.min(8, (canvas.clientWidth - 32) / Math.max(1,x1-x0), (canvas.clientHeight - 32) / Math.max(1,y1-y0)));
      zoom.scaleExtent([Math.min(.01, scale / 20), Math.max(8, scale * 10)]);
      svg.call(zoom.transform, d.zoomIdentity.translate(canvas.clientWidth / 2 - scale * (x0+x1) / 2, canvas.clientHeight / 2 - scale * (y0+y1) / 2).scale(scale));
    };
    const centerNode = id => {
      if (activeView !== 'graph') return;
      const node = layoutNodes.get(id);
      if (!node) return;
      const canvas = get('cg-canvas'), limits = zoom.scaleExtent();
      const scale = Math.min(limits[1], Math.max(limits[0], 1, d.zoomTransform(canvas).k));
      svg.call(zoom.transform, d.zoomIdentity.translate(canvas.clientWidth / 2 - scale * node.x, canvas.clientHeight / 2 - scale * node.y).scale(scale));
    };
    const highlightSelection = () => {
      const active = byId.has(selected), neighbors = new Set([selected]);
      if (active) links.forEach(link => { if (link.source === selected) neighbors.add(link.target); if (link.target === selected) neighbors.add(link.source); });
      nodeLayer.selectAll('circle').classed('is-selected', node => active && node.id === selected).attr('opacity', node => !active || neighbors.has(node.id) ? 1 : .25);
      edgeLayer.selectAll('line').attr('stroke-opacity', link => !active ? .85 : link.source === selected || link.target === selected ? 1 : .1);
    };
    const choose = (node, focus = true) => {
      selected = node.id;
      highlightSelection(); mekko.select(selected);
      if (layoutNodes.has(selected)) { nodeLayer.selectAll('circle').attr('tabindex', item => item.id === selected ? 0 : -1); centerNode(selected); }
      const detail = get('cg-detail'); detail.replaceChildren();
      const heading = text('h4', node.path || node.id); heading.id = 'cg-detail-title'; detail.append(heading);
      detail.append(text('p', `${node.language} · Application: ${node.project_path || '.'}`));
      const purpose = node.purpose;
      detail.append(text('h5', purpose && purpose.basis === 'path_heuristic' ? 'Likely module role' : 'Module function'));
      detail.append(text('p', purpose && typeof purpose.summary === 'string' ? purpose.summary : 'A purpose description was not collected for this saved module. Rerun the scan for filename and path-based role clues.'));
      if (purpose && purpose.basis === 'path_heuristic') detail.append(text('p', 'Inferred from the filename and folder path; confirm the module’s behavior with its owner.', 'cg-help'));
      detail.append(text('p', `Lines of code (LOC): ${formatKloc(node.loc)} nonblank lines.`));
      detail.append(text('p', Number.isInteger(node.callable_count) ? `Recognized functions and methods: ${number(node.callable_count)}.` : 'Recognized functions and methods: Not measured.'));
      const count = counts.get(node.id);
      detail.append(text('p', `${number(count.incoming)} incoming call sites from ${number(new Set(count.incomingLinks.map(link => link.source)).size)} other modules; ${number(count.outgoing)} outgoing call sites to ${number(new Set(count.outgoingLinks.map(link => link.target)).size)} other modules.`));
      const directionList = (title, records, incoming) => {
        detail.append(text('h5', title));
        if (!records.length) { detail.append(text('p', incoming ? 'No resolved incoming calls from other modules.' : 'No resolved outgoing calls to other modules.')); return; }
        const list = document.createElement('ul'), ordered = records.slice().sort((a,b) => b.calls - a.calls || stableCompare(a.source,b.source) || stableCompare(a.target,b.target));
        ordered.slice(0,60).forEach(link => { const other = byId.get(incoming ? link.source : link.target), li = text('li', ''), button = text('button', other.path || other.id); button.type = 'button'; button.addEventListener('click', () => selectMapped(other).catch(failed)); li.append(button, document.createTextNode(`: ${number(link.calls)} static call site${link.calls === 1 ? '' : 's'}`)); list.append(li); });
        detail.append(list);
        if (ordered.length > 60) detail.append(text('p', `Showing the 60 strongest of ${number(ordered.length)} module connections in this direction. Full links remain in the saved JSON.`));
      };
      directionList('Incoming calls — modules that call this module', count.incomingLinks, true);
      directionList('Outgoing calls — modules called by this module', count.outgoingLinks, false);
      detail.append(text('p', `${number(node.internal_calls || 0)} call sites resolve within this module. Counts describe resolved static source locations; unresolved, dynamic and external calls can hide other connections.`, 'cg-help'));
      get('cg-tree-body').querySelectorAll('button[data-file-path]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.filePath === node.path)));
      detail.hidden = false; if (focus) detail.focus();
    };
    const renderTable = () => {
      const body = get('cg-body'); body.replaceChildren(); page = Math.max(0, Math.min(page, Math.max(0, Math.ceil(filtered.length / PAGE) - 1)));
      filtered.slice(page * PAGE, (page + 1) * PAGE).forEach(node => { const row = document.createElement('tr'), cell = document.createElement('td'), button = text('button', node.path || node.id); button.type = 'button'; button.addEventListener('click', () => selectMapped(node).catch(failed)); cell.append(button); row.append(cell, text('td', formatKloc(node.loc)), text('td', number(counts.get(node.id).incoming)), text('td', number(counts.get(node.id).outgoing))); body.append(row); });
      if (!filtered.length) { const row = document.createElement('tr'), cell = text('td', 'No files match these filters.'); cell.colSpan = 4; row.append(cell); body.append(row); }
      get('cg-page').textContent = `Page ${filtered.length ? page + 1 : 0} of ${Math.ceil(filtered.length / PAGE)} · ${number(filtered.length)} matching files`;
      get('cg-prev').disabled = page === 0; get('cg-next').disabled = (page + 1) * PAGE >= filtered.length;
    };
    const draw = async () => {
      if (activeView !== 'graph') return;
      const request = ++layoutRequest, retained = filtered.slice(0,MAX_NODES);
      if (revealedId && !retained.some(node => node.id === revealedId)) { const reveal = filtered.find(node => node.id === revealedId); if (reveal) { if (retained.length === MAX_NODES) retained.pop(); retained.push(reveal); retained.sort((a,b) => b.loc - a.loc || stableCompare(a.id,b.id)); } }
      const subset = retained.map(node => ({...node, r: node.diameter / 2 + 6})), ids = new Set(subset.map(node => node.id)), matchedIds = new Set(filtered.map(node => node.id));
      const combined = new Map();
      links.filter(link => matchedIds.has(link.source) && matchedIds.has(link.target)).forEach(link => { const key = JSON.stringify([link.source, link.target].sort()); if (combined.has(key)) combined.get(key).calls += link.calls; else combined.set(key, {source: link.source, target: link.target, calls: link.calls}); });
      const allEdges = [...combined.values()].sort((a,b) => b.calls - a.calls || stableCompare(a.source,b.source) || stableCompare(a.target,b.target));
      const visibleEdges = allEdges.filter(link => ids.has(link.source) && ids.has(link.target)).slice(0,MAX_LINKS);
      const finalStatus = `Map: ${number(subset.length)} of ${number(filtered.length)} matching modules; ${number(visibleEdges.length)} of ${number(allEdges.length)} connections. ${filtered.length > MAX_NODES || allEdges.length > visibleEdges.length ? 'Visual limits apply; filters and the complete table expose the remaining modules.' : 'All matching modules are mapped.'} The overview fits all mapped modules; zoom or select a file for detail.${!allEdges.length ? ' No cross-module calls were resolved in this view.' : ''}`;
      status.textContent = 'Arranging application groups and call connections…';
      nodeLayer.selectAll('*').remove(); edgeLayer.selectAll('*').remove(); layoutNodes = new Map(); layoutBounds = null;
      await new Promise(resolve => setTimeout(resolve, 0)); if (request !== layoutRequest) return;
      if (!subset.length) { status.textContent = finalStatus; fitGraph(); return; }
      // Each application's deterministic force layout settles before measured envelopes
      // are arranged. This preserves graph topology without mixing unrelated applications.
      const groups = [...d.group(subset, node => String(node.project_path || '.'))].sort((a,b) => stableCompare(a[0],b[0])).map(([scope,members]) => ({scope, nodes: members}));
      const simulations = groups.map(group => {
        const ids = new Set(group.nodes.map(node => node.id));
        const localLinks = visibleEdges.filter(link => ids.has(link.source) && ids.has(link.target)).map(link => ({...link}));
        return d.forceSimulation(group.nodes).randomSource(d.randomLcg(.42)).alphaDecay(.025).velocityDecay(.45)
          .force('link', d.forceLink(localLinks).id(node => node.id).distance(link => 55 + (link.source.diameter + link.target.diameter) / 2).strength(.22))
          .force('charge', d.forceManyBody().strength(node => -Math.max(25,node.diameter * .45)))
          .force('x', d.forceX(0).strength(.025)).force('y', d.forceY(0).strength(.025))
          .force('collide', d.forceCollide(node => node.diameter / 2 + 7).iterations(3)).stop();
      });
      for (let step = 0; step < 320; step += 8) {
        simulations.forEach(simulation => simulation.tick(8));
        await new Promise(resolve => setTimeout(resolve,0));
        if (request !== layoutRequest) return;
      }
      const GAP = 60;
      groups.forEach(group => {
        group.x0 = d.min(group.nodes,node => node.x - node.diameter / 2) - 8;
        group.y0 = d.min(group.nodes,node => node.y - node.diameter / 2) - 8;
        group.width = d.max(group.nodes,node => node.x + node.diameter / 2) + 8 - group.x0;
        group.height = d.max(group.nodes,node => node.y + node.diameter / 2) + 8 - group.y0;
      });
      const orderedGroups = groups.slice().sort((a,b) => b.width * b.height - a.width * a.height || stableCompare(a.scope,b.scope));
      const canvas = get('cg-canvas'); let best = null;
      for (let columns = 1; columns <= Math.min(groups.length,64); columns++) {
        const rows = [];
        for (let index = 0; index < orderedGroups.length; index += columns) {
          const entries = orderedGroups.slice(index,index+columns);
          rows.push({entries, width: d.sum(entries,group => group.width) + GAP * (entries.length-1), height: d.max(entries,group => group.height)});
        }
        const width = d.max(rows,row => row.width), height = d.sum(rows,row => row.height) + GAP * (rows.length-1);
        const score = Math.min((canvas.clientWidth-32)/width,(canvas.clientHeight-32)/height);
        if (!best || score > best.score + 1e-9) best = {rows,width,height,score};
      }
      let top = 0;
      best.rows.forEach(row => {
        let left = (best.width-row.width)/2;
        row.entries.forEach(group => {
          group.nodes.forEach(node => { node.x += left - group.x0; node.y += top + (row.height-group.height)/2 - group.y0; });
          left += group.width + GAP;
        });
        top += row.height + GAP;
      });
      layoutNodes = new Map(subset.map(node => [node.id,node]));
      layoutBounds = [[d.min(subset,node => node.x-node.diameter/2)-8,d.min(subset,node => node.y-node.diameter/2)-8],[d.max(subset,node => node.x+node.diameter/2)+8,d.max(subset,node => node.y+node.diameter/2)+8]];
      const clipped = link => {
        const source = layoutNodes.get(link.source), target = layoutNodes.get(link.target), dx = target.x-source.x, dy = target.y-source.y, length = Math.hypot(dx,dy) || 1;
        const start = Math.min(source.diameter/2+2,length/2), end = Math.min(target.diameter/2+2,length/2);
        return {x1:source.x+dx/length*start,y1:source.y+dy/length*start,x2:target.x-dx/length*end,y2:target.y-dy/length*end};
      };
      visibleEdges.forEach(link => Object.assign(link,clipped(link)));
      const maximumCalls = d.max(visibleEdges, link => link.calls) || 1;
      const strokeWidth = d.scaleSqrt().domain([1,Math.max(2,maximumCalls)]).range([1.5,10]);
      edgeLayer.selectAll('line').data(visibleEdges).join('line').attr('x1', link => link.x1).attr('y1', link => link.y1).attr('x2', link => link.x2).attr('y2', link => link.y2).attr('stroke', '#334155').attr('stroke-opacity', .85).attr('stroke-width', link => strokeWidth(link.calls)).attr('vector-effect', 'non-scaling-stroke').append('title').text(link => `${link.source} ↔ ${link.target}: ${number(link.calls)} resolved call sites in both directions`);
      const focusId = subset.some(node => node.id === selected) ? selected : subset[0].id;
      const circles = nodeLayer.selectAll('circle').data(subset).join('circle').attr('class', node => 'cg-node' + (node.id === selected ? ' is-selected' : '')).attr('cx', node => node.x).attr('cy', node => node.y).attr('r', node => node.diameter / 2).attr('fill', node => color(String(node.project_path || '.'))).attr('tabindex', node => node.id === focusId ? 0 : -1).attr('role', 'button').attr('aria-label', node => `${node.path}, ${formatKloc(node.loc)} lines of code. Open module function and call details.`).on('click', (_,node) => choose(node)).on('keydown', (event,node) => {
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); choose(node); }
        else if (['ArrowRight','ArrowDown','ArrowLeft','ArrowUp','Home','End'].includes(event.key)) {
          event.preventDefault(); const elements = circles.nodes(), index = elements.indexOf(event.currentTarget), next = event.key === 'Home' ? 0 : event.key === 'End' ? elements.length - 1 : (index + (event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : -1) + elements.length) % elements.length;
          elements.forEach((circle,i) => circle.setAttribute('tabindex', i === next ? '0' : '-1')); centerNode(subset[next].id); elements[next].focus({preventScroll: true});
        }
      });
      circles.append('title').text(node => `${node.path} · ${formatKloc(node.loc)} nonblank lines of code`);
      status.textContent = finalStatus; highlightSelection(); fitGraph();
    };
    const failed = () => { status.textContent = 'The visual map could not be drawn. The searchable file table and full saved JSON remain available.'; status.classList.add('cg-error'); };
    const filter = () => { const query = search.value.trim().toLowerCase(), scope = project.value; filtered = nodes.filter(node => (!scope || String(node.project_path || '.') === scope) && (!query || [node.path,node.label,node.language,node.project_path,node.purpose && node.purpose.summary].some(value => String(value || '').toLowerCase().includes(query)))); page = 0; renderTable(); return renderCurrent().catch(failed); };
    const renderCurrent = async () => {
      if (activeView === 'graph') { await draw(); return; }
      layoutRequest++;
      status.textContent = `Mekko: ${number(filtered.length)} matching mapped modules. Application width shows its share of mapped LOC; a module's segment height shows its share within the application.`;
      mekko.render(filtered); mekko.select(selected);
    };
    const selectMapped = async node => {
      clearTimeout(timer);
      const needsScope = !filtered.some(item => item.id === node.id);
      if (needsScope) { project.value = String(node.project_path || '.'); search.value = ''; filtered = nodes.filter(item => String(item.project_path || '.') === project.value); await syncTreeToProject(project.value); }
      revealedId = node.id;
      if (activeView === 'mekko') { renderTable(); await renderCurrent(); }
      else if (needsScope || !layoutNodes.has(node.id)) {
        page = Math.max(0, Math.floor(filtered.findIndex(item => item.id === node.id) / PAGE));
        renderTable(); await draw();
      }
      choose(node);
      get('cg-tree-body').querySelectorAll('button[data-file-path]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.filePath === node.path)));
    };
    const selectUnmapped = file => {
      selected = file.path; highlightSelection(); mekko.select(null);
      const detail = get('cg-detail'); detail.replaceChildren();
      const heading = text('h4', file.path); heading.id = 'cg-detail-title'; detail.append(heading);
      detail.append(text('p', `${file.file_format || file.language || 'Unrecognized format'} · Application: ${file.project_path || '.'}`));
      if (file.file_category_label) detail.append(text('p', `File category: ${file.file_category_label}.`));
      if (file.classification_basis) detail.append(text('p', file.classification_basis, 'cg-help'));
      detail.append(text('p', `Lines of code (LOC): ${formatKloc(file.loc)} nonblank lines.`));
      detail.append(text('p', 'Not mapped to the call graph.'));
      detail.append(text('p', typeof file.mapping_reason === 'string' ? file.mapping_reason : 'This inventoried file is outside the collected source-module call map. It may be unsupported, generated, excluded or beyond a collection limit.'));
      detail.append(text('p', 'Incoming and outgoing calls: Not assessed for this file.'));
      get('cg-tree-body').querySelectorAll('button[data-file-path]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.filePath === file.path)));
      detail.hidden = false; detail.focus();
    };
    const treeBody = get('cg-tree-body'), treeSearch = get('cg-tree-search'), TREE_PAGE = 100;
    let treeRequest = 0, treeTimer;
    const renderTree = async ({expandedProject = null} = {}) => {
      const request = ++treeRequest, query = treeSearch.value.trim().toLowerCase();
      const wanted = expandedProject && expandedProject !== '.' ? String(expandedProject).replace(/\/+$/,'') : null;
      const onProjectPath = path => Boolean(wanted && (path === wanted || wanted.startsWith(path + '/')));
      const matching = inventoryFiles.filter(file => !query || [file.path, file.file_format, file.file_category_label, file.language, file.project_path].some(value => String(value || '').toLowerCase().includes(query)));
      const mappedCount = matching.filter(file => file.mapped !== false && byId.has(file.path)).length;
      get('cg-tree-total').textContent = `(${number(inventoryFiles.length)})`;
      get('cg-tree-count').textContent = `${number(matching.length)} of ${number(inventoryFiles.length)} inventoried files · ${number(mappedCount)} mapped · ${number(matching.length - mappedCount)} not mapped`;
      const branch = (name,path) => ({name, path, children: new Map(), files: [], count: 0, scopes: new Set()});
      const root = branch('','');
      for (let index = 0; index < matching.length; index++) {
        const file = matching[index], parts = file.path.split('/').filter(Boolean), scope = String(file.project_path || '.');
        let current = root; current.count++; current.scopes.add(scope);
        for (const part of parts.slice(0,-1)) { if (!current.children.has(part)) current.children.set(part, branch(part,current.path ? current.path + '/' + part : part)); current = current.children.get(part); current.count++; current.scopes.add(scope); }
        current.files.push(file);
        if (index && index % 1000 === 0) { await new Promise(resolve => setTimeout(resolve, 0)); if (request !== treeRequest) return; }
      }
      if (request !== treeRequest) return;
      treeBody.replaceChildren();
      if (!matching.length) { treeBody.append(text('p', 'No inventoried files match this search.')); return; }
      const branchColor = entry => entry.scopes.size === 1 ? color([...entry.scopes][0]) : '#64748b';
      const fillBranch = (entry, list) => {
        const entries = [...entry.children.values()].sort((a,b) => stableCompare(a.name,b.name)).map(folder => ({folder})).concat(entry.files.map(file => ({file})));
        // Reveal a selected branch even beyond the first sibling page without building every preceding branch.
        const requestedIndex = entries.findIndex(item => item.folder && onProjectPath(item.folder.path));
        if (requestedIndex >= TREE_PAGE) entries.unshift(...entries.splice(requestedIndex,1));
        let shown = 0;
        const appendPage = () => {
          const until = Math.min(entries.length, shown + TREE_PAGE);
          for (; shown < until; shown++) {
            const item = entries[shown], li = document.createElement('li');
            if (item.folder) {
              const folder = item.folder, details = document.createElement('details'), summary = text('summary', `${folder.name}/ (${number(folder.count)})`), children = document.createElement('ul');
              li.style.setProperty('--cg-tree-color', branchColor(folder));
              details.dataset.folderPath = folder.path;
              details.append(summary, children); let loaded = false;
              const load = () => { if (!loaded) { loaded = true; fillBranch(folder,children); } };
              details.addEventListener('toggle', () => { if (details.open && request === treeRequest) load(); });
              const expand = onProjectPath(folder.path) || Boolean(query && matching.length <= TREE_PAGE);
              if (expand) load();
              details.open = expand;
              li.append(details);
            } else {
              const file = item.file, mapped = file.mapped !== false && byId.has(file.path), name = file.path.split('/').pop() || file.path;
              li.style.setProperty('--cg-tree-color', color(String(file.project_path || '.')));
              const button = text('button', name, 'cg-tree-file'); button.type = 'button'; button.dataset.filePath = file.path; button.dataset.mapped = String(mapped); button.setAttribute('aria-pressed', String(selected === file.path)); button.setAttribute('aria-label', `${file.path}, ${formatKloc(file.loc)} lines, ${mapped ? 'show module and calls' : 'not mapped; show file facts'}`);
              button.addEventListener('click', () => { if (mapped) selectMapped(byId.get(file.path)).catch(failed); else selectUnmapped(file); });
              li.append(button); if (!mapped) li.append(text('span', 'Not mapped', 'cg-tree-unmapped'));
            }
            list.append(li);
          }
          if (shown < entries.length) { const moreLi = document.createElement('li'), more = text('button', `Show next ${number(Math.min(TREE_PAGE, entries.length - shown))} entries (${number(entries.length - shown)} remaining)`, 'cg-tree-more'); more.type = 'button'; more.addEventListener('click', () => { const nextIndex = list.children.length - 1; moreLi.remove(); appendPage(); const next = list.children[nextIndex]?.querySelector('button,summary'); if (next) next.focus(); }); moreLi.append(more); list.append(moreLi); }
        };
        appendPage();
      };
      const list = document.createElement('ul'); list.style.setProperty('--cg-tree-color', branchColor(root)); fillBranch(root, list); treeBody.append(list);
    };
    treeSearch.addEventListener('input', () => { clearTimeout(treeTimer); treeTimer = setTimeout(() => renderTree().catch(() => { get('cg-tree-count').textContent = 'The file tree could not be shown; complete inventory remains in the evidence browser.'; }), 180); });
    get('cg-file-tree').open = window.matchMedia('(min-width:951px)').matches;
    renderTree().catch(() => { get('cg-tree-count').textContent = 'The file tree could not be shown; complete inventory remains in the evidence browser.'; });
    const mekko = createMekkoView({d,element:get('cg-mekko-canvas'),color,onSelect:node => selectMapped(node).catch(failed),stableCompare});
    const syncTreeToProject = async (scope = project.value) => {
      clearTimeout(treeTimer); treeRequest++; treeSearch.value = '';
      get('cg-file-tree').open = true;
      await renderTree({expandedProject:scope});
    };
    const changeView = async view => {
      const request = ++viewRequest;
      activeView = view; layoutRequest++;
      get('cg-node-view').hidden = view !== 'graph'; get('cg-graph-controls').hidden = view !== 'graph'; get('cg-mekko-view').hidden = view !== 'mekko';
      get('cg-view-toggle').textContent = view === 'graph' ? 'Show Mekko' : 'Show node graph';
      if (view === 'graph') await syncTreeToProject(project.value);
      if (request !== viewRequest) return;
      await renderCurrent();
    };
    get('cg-view-toggle').addEventListener('click', () => changeView(activeView === 'graph' ? 'mekko' : 'graph').catch(failed));
    let timer; search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(filter, 180); });
    const changeProject = async () => {
      const request = ++projectRequest, scope = project.value;
      clearTimeout(timer); layoutRequest++;
      await syncTreeToProject(scope);
      if (request !== projectRequest || scope !== project.value) return;
      await filter();
    };
    project.addEventListener('change', () => changeProject().catch(failed));
    get('cg-clear').addEventListener('click', () => { clearTimeout(timer); project.value = ''; search.value = ''; revealedId = null; changeProject().catch(failed); });
    get('cg-prev').addEventListener('click', () => { page--; renderTable(); }); get('cg-next').addEventListener('click', () => { page++; renderTable(); });
    get('cg-zoom-in').addEventListener('click', () => svg.call(zoom.scaleBy, 1.4)); get('cg-zoom-out').addEventListener('click', () => svg.call(zoom.scaleBy, 1 / 1.4)); get('cg-reset').addEventListener('click', () => { selected = null; highlightSelection(); get('cg-detail').hidden = true; get('cg-tree-body').querySelectorAll('button[data-file-path]').forEach(button => button.setAttribute('aria-pressed','false')); fitGraph(); });
    let resize, lastWidth = get('cg-canvas').clientWidth, lastHeight = get('cg-canvas').clientHeight;
    const relayout = () => { clearTimeout(resize); resize = setTimeout(() => renderCurrent().catch(failed),160); };
    window.addEventListener('resize',relayout);
    if (window.ResizeObserver) new ResizeObserver(() => { const canvas = get('cg-canvas'); if (activeView === 'graph' && canvas.clientWidth > 0 && (canvas.clientWidth !== lastWidth || canvas.clientHeight !== lastHeight)) { lastWidth = canvas.clientWidth; lastHeight = canvas.clientHeight; relayout(); } }).observe(get('cg-canvas'));
    renderTable(); renderCurrent().catch(failed);
  } catch (_) { status.textContent = 'The interactive map could not be loaded. Its module sizes and resolved call links remain available in the saved JSON.'; status.classList.add('cg-error'); }
})();
""".replace("/*MEKKO_CONTROLLER*/", MEKKO_CONTROLLER)


@lru_cache(maxsize=1)
def _d3_source() -> str:
    return files("codespyglass.renderers").joinpath("vendor/d3.v7.9.0.min.js").read_text("utf-8")


def _safe_json(payload: dict[str, Any]) -> str:
    return (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def render_composition_graph(
    payload: dict[str, Any] | None, *, escape: Callable[[object], str]
) -> str:
    """Render a self-contained code map without interpreting identifiers as HTML."""
    if payload is None:
        return (
            '<section class="code-map" id="composition-code-map" '
            'aria-labelledby="cg-heading"><h3 id="cg-heading">Functional code map</h3>'
            "<p>This saved scan predates code-map collection. Rerun CodeSpyglass to map source-file "
            "sizes and calls between files.</p></section>"
        )
    coverage = payload.get("coverage", {})
    nodes = payload.get("nodes", [])
    e = escape
    out = [
        '<section class="code-map" id="composition-code-map" aria-labelledby="cg-heading">',
        '<h3 id="cg-heading">Functional code map</h3>',
        (
            '<p class="cg-help"><strong>Application colors</strong></p>'
            '<div id="cg-colors" class="cg-color-key" role="group" aria-label="Node colors by application"></div>'
        ),
        (
            '<p class="cg-help">Each node represents a source file / module: a practical grouping '
            "of related functions. Colors identify applications. Larger nodes contain more code; "
            "thicker lines mean more resolved call sites between files, counting both directions. "
            "This is a static code map, not runtime traffic or a risk rating.</p>"
        ),
        (
            '<p class="cg-help">Node diameter is directly proportional to nonblank LOC, '
            "with a 32-pixel minimum at base zoom. Equal-sized modules have equal diameters. "
            "The full-map overview may shrink nodes to fit; zoom in or choose a file from the "
            "tree or table to inspect it at a selectable size. Size describes code volume "
            "rather than measured complexity.</p>"
        ),
        '<p class="cg-coverage">'
        + e(
            f"Call-map coverage: {coverage.get('parsed_files', 0)} of "
            f"{coverage.get('eligible_files', len(nodes))} eligible source files parsed; "
            f"{coverage.get('resolved_call_sites', 0)} of "
            f"{coverage.get('observed_call_sites', 0)} observed call sites resolved. "
            f"{coverage.get('unresolved_call_sites', 0)} remain unresolved. "
            f"Collection status: {payload.get('status', 'unavailable')}."
        )
        + "</p>",
    ]
    if "omitted_call_sites" in coverage and coverage["omitted_call_sites"] is None:
        out.append(
            '<p class="cg-help">Collection reached a safety limit. Additional call sites '
            "were not counted, so their number is unknown and this map is incomplete.</p>"
        )
    elif coverage.get("omitted_call_sites"):
        out.append(
            '<p class="cg-help">Collection limits omitted '
            + e(coverage["omitted_call_sites"])
            + " additional call sites. The map is incomplete.</p>"
        )
    limitations = [
        value
        for value in payload.get("limitations", [])
        if not str(value).startswith("Seven diameters use descending nonblank LOC ranks")
    ]
    if limitations:
        out.append("<details><summary>What this map can and cannot show</summary><ul>")
        out.extend("<li>" + e(value) + "</li>" for value in limitations)
        out.append("</ul></details>")
    if not nodes:
        out.append(
            '<p class="cg-help">No eligible source files were available for this map. '
            "Unsupported, excluded and generated code may still be present in the composition "
            "tables above.</p>"
        )
        if not payload.get("inventory_files"):
            out.append("</section>")
            return "\n".join(out)
    out.extend(
        [
            (
                "<noscript><p>Enable JavaScript for the interactive code map. File composition "
                'remains in the tables above; the full graph is in <a href="results.json">'
                "the saved JSON</a>.</p></noscript>"
            ),
            _MARKUP,
            '<script type="application/json" id="codespyglass-code-map-data">'
            + _safe_json(payload)
            + "</script>",
            "<script>" + _d3_source() + "</script>",
            "<script>" + _CONTROLLER + "</script>",
            "</section>",
        ]
    )
    return "\n".join(out)
