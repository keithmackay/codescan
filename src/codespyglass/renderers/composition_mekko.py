"""Proportional application/module Mekko view for the offline Composition map."""

from codespyglass.renderers.line_units import KLOC_JS

MEKKO_STYLE = """
.cg-mekko-view[hidden]{display:none}.cg-mekko-view{min-width:0}
.cg-mekko-canvas{width:100%;height:480px;border:1px solid #cbd5e1;border-radius:7px;background:#f8fafc;display:block}
.cg-mekko-segment{cursor:pointer;stroke:#fff;stroke-width:.75px;vector-effect:non-scaling-stroke}
.cg-mekko-segment.is-selected{stroke:#0f172a;stroke-width:3px}
.cg-mekko-segment:focus{outline:none;stroke:#0f172a;stroke-width:4px}
.cg-mekko-aggregate{fill-opacity:.7}
.cg-mekko-count{font-size:.83rem;color:#34485b;overflow-wrap:anywhere}
@media(max-width:600px){.cg-mekko-canvas{height:370px}}
"""

MEKKO_MARKUP = """
<div id="cg-mekko-view" class="cg-mekko-view" hidden>
<p id="cg-mekko-help" class="cg-help">Each vertical column is an application; its width shows its share of the matching mapped source code. Within a column, each module's height shows its share of that application's lines. Rectangle area shows the module's share of all matching mapped lines. Colors match the graph and file tree. Select a rectangle for the same module details. Arrow keys move between rectangles; Enter or Space opens details. Tiny or zero-line modules remain accessible in the file tree and table.</p>
<p id="cg-mekko-count" class="cg-mekko-count" role="status" aria-live="polite"></p>
<svg id="cg-mekko-canvas" class="cg-mekko-canvas" role="group" aria-labelledby="cg-mekko-title cg-mekko-desc" aria-describedby="cg-mekko-help" tabindex="-1"><title id="cg-mekko-title">Application and module size Mekko chart</title><desc id="cg-mekko-desc">Application widths and module heights are proportional to nonblank lines of code. Rectangle areas preserve each module's share of the matching mapped source code. No minimum rectangle area is imposed. Use the complete file tree or table to select tiny and zero-line modules.</desc></svg>
</div>
"""

MEKKO_CONTROLLER = (
    KLOC_JS
    + r"""
function buildMekkoSeries(input, stableCompare, maximumModules = 2000) {
  const compare = stableCompare || ((a,b) => a < b ? -1 : a > b ? 1 : 0);
  const source = input.map(node => ({node, loc: Math.max(0, Number(node.loc) || 0), scope: String(node.project_path || '.')}));
  const positive = source.filter(record => Number.isFinite(record.loc) && record.loc > 0);
  const totalLoc = positive.reduce((total, record) => total + record.loc, 0);
  const ranked = positive.slice().sort((a,b) => b.loc - a.loc || compare(String(a.node.id), String(b.node.id)));
  const retained = new Set(ranked.slice(0, Math.max(0, maximumModules)).map(record => record.node.id));
  const grouped = new Map();
  positive.forEach(record => {
    if (!grouped.has(record.scope)) grouped.set(record.scope, []);
    grouped.get(record.scope).push(record);
  });
  let x = 0, renderedFiles = 0, aggregatedFiles = 0;
  const groups = [...grouped].sort((a,b) => compare(a[0],b[0])).map(([scope, records]) => {
    const loc = records.reduce((total, record) => total + record.loc, 0);
    const group = {scope, loc, share: loc / totalLoc, x0: x / totalLoc, x1: (x + loc) / totalLoc, segments: []};
    x += loc;
    const shown = records.filter(record => retained.has(record.node.id)).sort((a,b) => b.loc - a.loc || compare(String(a.node.id),String(b.node.id)));
    const remainder = records.filter(record => !retained.has(record.node.id));
    let y = 0;
    shown.forEach(record => {
      group.segments.push({id: record.node.id, node: record.node, scope, loc: record.loc, aggregate: false, moduleCount: 1, shareOfApplication: record.loc / loc, shareOfTotal: record.loc / totalLoc, y0: y / loc, y1: (y + record.loc) / loc});
      y += record.loc;
      renderedFiles++;
    });
    if (remainder.length) {
      const remainingLoc = remainder.reduce((total, record) => total + record.loc, 0);
      group.segments.push({id: 'mekko-aggregate:' + scope, node: null, scope, loc: remainingLoc, aggregate: true, moduleCount: remainder.length, shareOfApplication: remainingLoc / loc, shareOfTotal: remainingLoc / totalLoc, y0: y / loc, y1: 1});
      aggregatedFiles += remainder.length;
    }
    return group;
  });
  return {groups, totalLoc, positiveFiles: positive.length, zeroLocFiles: input.length - positive.length, renderedFiles, aggregatedFiles};
}

function createMekkoView({d, element, color, onSelect, stableCompare}) {
  const svg = d.select(element), status = document.getElementById('cg-mekko-count');
  const number = value => value.toLocaleString('en-US');
  const percent = value => (value * 100).toLocaleString('en-US', {maximumFractionDigits: 2}) + '%';
  const layer = svg.append('g');
  let selected = null, segments = [];
  const label = segment => {
    const app = segment.scope === '.' ? 'Shared / root' : segment.scope;
    const name = segment.aggregate ? `Other ${number(segment.moduleCount)} modules in ${app}` : String(segment.node.path || segment.node.id);
    return `${name}: ${formatKloc(segment.loc)} nonblank lines; ${percent(segment.shareOfApplication)} of ${app}; ${percent(segment.shareOfTotal)} of matching mapped source code.${segment.aggregate ? ' Combined for readability; filter this application or use the file tree to inspect its modules.' : ' Open module details.'}`;
  };
  const select = id => {
    selected = id;
    layer.selectAll('rect').classed('is-selected', segment => !segment.aggregate && segment.id === selected);
  };
  const focus = id => {
    const rectangles = layer.selectAll('rect').nodes(), index = segments.findIndex(segment => !segment.aggregate && segment.id === id);
    if (index < 0) return false;
    rectangles.forEach((rectangle, i) => rectangle.setAttribute('tabindex', i === index ? '0' : '-1'));
    rectangles[index].focus();
    return true;
  };
  const activate = segment => {
    if (segment.aggregate) {
      if (status) status.textContent = label(segment);
      return;
    }
    select(segment.id);
    onSelect(segment.node);
  };
  const render = nodes => {
    const focusedId = element.contains(document.activeElement) ? document.activeElement.getAttribute('data-file-id') : null;
    const series = buildMekkoSeries(nodes, stableCompare);
    const width = Math.max(1, element.clientWidth || 800), height = Math.max(1, element.clientHeight || 480);
    svg.attr('viewBox', `0 0 ${width} ${height}`);
    segments = series.groups.flatMap(group => group.segments.map(segment => ({...segment, x0: group.x0, x1: group.x1})));
    layer.selectAll('*').remove();
    if (status) {
      status.textContent = series.totalLoc
        ? `${formatKloc(series.totalLoc)} mapped nonblank lines across ${number(series.groups.length)} applications and ${number(series.positiveFiles)} positive-line modules. ${number(series.renderedFiles)} modules shown individually.${series.aggregatedFiles ? ` ${number(series.aggregatedFiles)} additional modules are combined into Other segments within their own applications; all their lines remain included.` : ''}${series.zeroLocFiles ? ` ${number(series.zeroLocFiles)} zero-line modules have no area; select them in the file tree or table.` : ''} Widths and areas use only matching mapped source files; other inventoried files remain in the file tree.`
        : `No positive-line mapped modules match this view.${series.zeroLocFiles ? ` ${number(series.zeroLocFiles)} zero-line modules remain in the file tree and table.` : ''} No rectangle area or application share can be calculated.`;
    }
    const focusSegment = segments.find(segment => !segment.aggregate && segment.id === selected) || segments[0];
    layer.selectAll('rect').data(segments).join('rect')
      .attr('class', segment => 'cg-mekko-segment' + (segment.aggregate ? ' cg-mekko-aggregate' : '') + (!segment.aggregate && segment.id === selected ? ' is-selected' : ''))
      .attr('x', segment => segment.x0 * width).attr('width', segment => (segment.x1 - segment.x0) * width)
      .attr('y', segment => segment.y0 * height).attr('height', segment => (segment.y1 - segment.y0) * height)
      .attr('fill', segment => color(segment.scope))
      .attr('role', 'button').attr('tabindex', segment => segment === focusSegment ? '0' : '-1')
      .attr('aria-label', label).attr('data-file-id', segment => segment.aggregate ? null : segment.id)
      .attr('data-project-path', segment => segment.scope).attr('data-loc', segment => segment.loc)
      .attr('data-app-share', segment => segment.shareOfApplication).attr('data-total-share', segment => segment.shareOfTotal)
      .attr('data-aggregate', segment => String(segment.aggregate))
      .on('click', (_, segment) => activate(segment))
      .on('keydown', (event, segment) => {
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); activate(segment); return; }
        if (!['ArrowRight','ArrowDown','ArrowLeft','ArrowUp','Home','End'].includes(event.key)) return;
        event.preventDefault();
        const rectangles = layer.selectAll('rect').nodes(), index = rectangles.indexOf(event.currentTarget);
        const next = event.key === 'Home' ? 0 : event.key === 'End' ? rectangles.length - 1 : (index + (event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : -1) + rectangles.length) % rectangles.length;
        rectangles.forEach((rectangle, i) => rectangle.setAttribute('tabindex', i === next ? '0' : '-1'));
        rectangles[next].focus();
      })
      .append('title').text(label);
    if (focusedId) focus(focusedId);
    return series;
  };
  return {render, select, focus};
}
"""
)
