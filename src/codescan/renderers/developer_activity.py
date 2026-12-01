"""Pseudonymous contributor activity with offline SVG and complete native evidence."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable, Mapping, Sequence
from html import escape as escape_html
from typing import Any

STATIC_TABLE_ROWS = 1_000

DEVELOPER_STYLE = """
.dev-section{margin:1rem 0;padding:.85rem;border:1px solid #cbd5e1;border-radius:8px;background:#fff;min-width:0}.dev-section [hidden]{display:none!important}.dev-section h3{font-size:1.15rem;margin:.1rem 0 .5rem}.dev-section h4{font-size:1rem;margin:.3rem 0}.dev-help,.dev-status{font-size:.83rem;color:#40556a;overflow-wrap:anywhere}.dev-context{border-left:3px solid #075985;background:#eff6ff;padding:.55rem .7rem}.dev-kpis{display:flex;gap:.55rem;flex-wrap:wrap;margin:.7rem 0}.dev-kpis span{font-size:.85rem;border:1px solid #cbd5e1;border-radius:5px;padding:.4rem .6rem}.dev-controls{display:flex;flex-wrap:wrap;gap:.65rem;align-items:end;margin:.75rem 0}.dev-controls label{display:flex;flex-direction:column;gap:.25rem;font-size:.83rem;font-weight:650;min-width:0;flex:1 1 190px}.dev-controls select,.dev-section button{font:inherit;color:#10283f;padding:.4rem .5rem;border:1px solid #94a3b8;border-radius:4px;background:#fff;min-width:0;max-width:100%}.dev-controls select[multiple]{min-height:100px}.dev-section button{cursor:pointer;font-size:.82rem;background:#f1f5f9}.dev-section :is(button,select,[tabindex],summary):focus-visible{outline:3px solid #f1a82b;outline-offset:3px}.dev-chart-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.8rem}.dev-chart-panel{min-width:0;border:1px solid #cbd5e1;border-radius:6px;padding:.6rem;background:#f8fafc}.dev-chart{display:block;width:100%;height:300px}.dev-chart text{font:11px system-ui,sans-serif;fill:#34485b}.dev-legend{display:flex;flex-wrap:wrap;gap:.35rem .8rem;font-size:.8rem;margin:.55rem 0}.dev-legend span{display:inline-flex;align-items:center;gap:.3rem}.dev-swatch{display:inline-block;width:12px;height:12px;border-radius:3px;border:1px solid #34485b;flex-shrink:0}.dev-table-wrap{overflow:auto;max-width:100%;border:1px solid #cbd5e1;border-radius:5px;margin:.5rem 0}.dev-table{width:100%;min-width:570px;font-size:.8rem}.dev-table caption{text-align:left;font-weight:750;padding:.5rem}.dev-table th,.dev-table td{padding:.4rem .45rem;text-align:left;overflow-wrap:anywhere;vertical-align:top}.dev-table th{font-weight:700}.dev-complete{white-space:pre;overflow:auto;max-height:400px;padding:.65rem;border:1px solid #cbd5e1;background:#f8fafc;font-size:.78rem}.dev-section details{margin:.65rem 0!important}.dev-error{color:#991b1b;font-weight:650}
@media(max-width:950px){.dev-chart-grid{grid-template-columns:1fr}}@media(max-width:600px){.dev-section{padding:.6rem}.dev-controls label{flex-basis:100%}.dev-chart-panel{padding:.45rem}}
"""

_AGGREGATION = r"""
function buildDeveloperActivityView(report, product = '', selectedIds = null, mode = 'aggregate') {
  const list = value => Array.isArray(value) ? value : [], count = value => Number.isFinite(value) && value >= 0 ? value : 0;
  const compare = (a,b) => a < b ? -1 : a > b ? 1 : 0;
  const developers = list(report.developers), known = new Map(developers.map((developer,index) => [developer.id,{...developer,index,color:`hsl(${index * 137 % 360}, 62%, 36%)`}]));
  const selected = new Set(selectedIds === null ? developers.map(developer => developer.id) : selectedIds.filter(id => known.has(id)));
  const matches = record => !product || record.repository === product;
  const scopedRepositories = list(report.repositories).filter(repository => !product || repository.path === product);
  const measuredRepositories = scopedRepositories.filter(repository => Number.isFinite(repository.commits)).length;
  const measurementAvailable = Boolean(report.totals && Number.isFinite(report.totals.commits) && measuredRepositories);
  const unavailableRepositories = scopedRepositories.filter(repository => !Number.isFinite(repository.commits)).map(repository => ({path:repository.path,status:repository.status,reason:repository.reason || 'Repository history was not measured.'}));
  const repositoryRecords = list(report.repository_developers).filter(record => matches(record) && selected.has(record.developer_id));
  const productTimeline = list(report.timeline).filter(matches);
  const timeline = productTimeline.filter(record => selected.has(record.developer_id));
  const totals = {commits:0,file_change_entries:0,additions:0,deletions:0,binary_file_entries:0};
  const perDeveloper = new Map([...selected].map(id => [id,0]));
  repositoryRecords.forEach(record => { for (const key of Object.keys(totals)) totals[key] += count(record[key]); perDeveloper.set(record.developer_id,(perDeveloper.get(record.developer_id) || 0) + count(record.commits)); });
  if (!measurementAvailable) for (const key of Object.keys(totals)) totals[key] = null;
  const monthlyPerDeveloper = new Map(); timeline.forEach(record => monthlyPerDeveloper.set(record.developer_id,(monthlyPerDeveloper.get(record.developer_id) || 0) + count(record.commits)));
  const activityCount = id => Math.max(perDeveloper.get(id) || 0,monthlyPerDeveloper.get(id) || 0);
  const active = [...selected].filter(id => activityCount(id) > 0).sort((a,b) => activityCount(b) - activityCount(a) || known.get(a).index - known.get(b).index);
  const top = new Set(active.slice(0,8)), remainder = active.filter(id => !top.has(id));
  const series = mode === 'developer'
    ? developers.filter(developer => top.has(developer.id)).map(developer => ({id:developer.id,label:developer.label || developer.id,color:known.get(developer.id).color,ids:[developer.id]})).concat(remainder.length ? [{id:'activity-other',label:`Other ${remainder.length} contributors`,color:'#64748b',ids:remainder}] : [])
    : [{id:'activity-aggregate',label:'Selected contributors',color:'#075985',ids:[...selected]}];
  const segments = counts => series.map(group => ({id:group.id,label:group.label,color:group.color,commits:group.ids.reduce((total,id) => total + (counts.get(id) || 0),0)}));
  const monthIndex = value => { const match = /^(\d{4})-(0[1-9]|1[0-2])$/.exec(String(value || '').slice(0,7)); return match ? Number(match[1]) * 12 + Number(match[2]) - 1 : null; };
  const monthName = value => String(Math.floor(value / 12)).padStart(4,'0') + '-' + String(value % 12 + 1).padStart(2,'0');
  const observed = productTimeline.map(record => monthIndex(record.month)).filter(value => value !== null);
  const requestedStart = monthIndex(report.since), requestedEnd = monthIndex(report.until);
  let start = requestedStart === null ? observed.length ? observed.reduce((minimum,value) => Math.min(minimum,value),Infinity) : null : requestedStart;
  let end = requestedEnd === null ? observed.length ? observed.reduce((maximum,value) => Math.max(maximum,value),-Infinity) : null : requestedEnd;
  const originalStart = start;
  if (start !== null && end !== null && end - start + 1 > 1200) start = end - 1198;
  const byMonth = new Map();
  timeline.forEach(record => { if (!byMonth.has(record.month)) byMonth.set(record.month,new Map()); const values = byMonth.get(record.month); values.set(record.developer_id,(values.get(record.developer_id) || 0) + count(record.commits)); });
  const monthly = [];
  if (start !== null && end !== null && start <= end) for (let index = start; index <= end; index++) { const month = monthName(index), values = byMonth.get(month) || new Map(); monthly.push({month,display_month:month,total:measurementAvailable ? [...values.values()].reduce((a,b) => a+b,0) : null,segments:segments(values)}); }
  if (start !== originalStart) { const values = new Map(); timeline.forEach(record => { const index = monthIndex(record.month); if (index !== null && index >= originalStart && index < start) values.set(record.developer_id,(values.get(record.developer_id) || 0) + count(record.commits)); }); const period = `${monthName(originalStart)} to ${monthName(start-1)}`; monthly.unshift({month:'Earlier',display_month:`Earlier (${period})`,total:measurementAvailable ? [...values.values()].reduce((a,b) => a+b,0) : null,segments:segments(values)}); }
  const byRepository = new Map();
  repositoryRecords.forEach(record => { if (!byRepository.has(record.repository)) byRepository.set(record.repository,new Map()); const values = byRepository.get(record.repository); values.set(record.developer_id,(values.get(record.developer_id) || 0) + count(record.commits)); });
  const repositories = scopedRepositories.map(repository => { const values = byRepository.get(repository.path) || new Map(), available = measurementAvailable && Number.isFinite(repository.commits); return {repository:repository.path,label:repository.name || repository.path,total:available ? [...values.values()].reduce((a,b) => a+b,0) : null,status:repository.status,segments:segments(values)}; }).sort((a,b) => (b.total || 0) - (a.total || 0) || compare(a.repository,b.repository));
  let repositoryBars = repositories;
  if (repositories.length > 24) { const rest = repositories.slice(23), sums = new Map(series.map(group => [group.id,0])); rest.forEach(repository => repository.segments.forEach(segment => sums.set(segment.id,sums.get(segment.id) + segment.commits))); repositoryBars = repositories.slice(0,23).concat([{repository:'activity-other-repositories',label:`Other ${rest.length} repositories`,total:rest.reduce((total,repository) => total + (repository.total || 0),0),status:rest.some(repository => repository.total === null || repository.status !== 'completed') ? 'partial' : 'completed',segments:series.map(group => ({id:group.id,label:group.label,color:group.color,commits:sums.get(group.id)}))}]); }
  const areasByDeveloper = new Map();
  list(report.areas).filter(record => matches(record) && selected.has(record.developer_id)).forEach(record => { if (!areasByDeveloper.has(record.developer_id)) areasByDeveloper.set(record.developer_id,[]); areasByDeveloper.get(record.developer_id).push(record); });
  const areas = [];
  developers.filter(developer => selected.has(developer.id)).forEach(developer => { const entries = (areasByDeveloper.get(developer.id) || []).slice().sort((a,b) => count(b.file_change_entries) - count(a.file_change_entries) || count(b.additions) + count(b.deletions) - count(a.additions) - count(a.deletions) || compare(String(a.repository),String(b.repository)) || compare(String(a.area),String(b.area))); areas.push(...entries.slice(0,5)); });
  return {selected:[...selected],series,totals,monthly,repositories,repositoryBars,measurementAvailable,measuredRepositories,repositoriesTotal:scopedRepositories.length,unavailableRepositories,areas:areas.slice(0,1000),areasOmitted:Math.max(0,areas.length-1000),topContributors:top.size,otherContributors:remainder.length,range:{start:originalStart === null ? null : monthName(originalStart),end:end === null ? null : monthName(end),limited:start !== originalStart,requested:requestedStart !== null || requestedEnd !== null}};
}
"""

_CONTROLLER = r"""
(() => {
  'use strict';
  /*AGGREGATION*/
  const get = id => document.getElementById(id), host = get('developer-activity'), payload = get('codescan-developer-data');
  if (!host || !payload) return;
  try {
    const report = JSON.parse(payload.textContent), developers = Array.isArray(report.developers) ? report.developers : [], names = new Map(developers.map(developer => [developer.id,developer.label || developer.id]));
    const number = value => Number.isFinite(value) ? value.toLocaleString('en-US') : 'Not measured';
    const text = (tag,value) => { const element = document.createElement(tag); element.textContent = String(value); return element; };
    const svgElement = (tag,attributes={}) => { const element = document.createElementNS('http://www.w3.org/2000/svg',tag); for (const [key,value] of Object.entries(attributes)) element.setAttribute(key,String(value)); return element; };
    const product = get('dev-product'), selected = get('dev-contributors'), mode = get('dev-mode');
    const cellValue = (record,key) => key === 'developer_id' ? names.get(record[key]) || record[key] : record[key] === null || record[key] === undefined ? 'Not measured' : typeof record[key] === 'number' ? number(record[key]) : record[key];
    const table = (target,caption,columns,records) => {
      const container = get(target); container.replaceChildren(); const element = text('table',''); element.className = 'dev-table'; element.append(text('caption',caption));
      const head = document.createElement('thead'), heading = document.createElement('tr'); columns.forEach(([_,label]) => { const cell = text('th',label); cell.scope='col'; heading.append(cell); }); head.append(heading); element.append(head);
      const body = document.createElement('tbody'); records.slice(0,1000).forEach(record => { const row = document.createElement('tr'); columns.forEach(([key]) => row.append(text('td',cellValue(record,key)))); body.append(row); });
      if (!records.length) { const row = document.createElement('tr'), cell = text('td','No collected records match these filters.'); cell.colSpan=columns.length; row.append(cell); body.append(row); }
      element.append(body); container.append(element);
      if (records.length > 1000) container.append(text('p',`Showing 1,000 of ${number(records.length)} rows. Complete native evidence below retains every collected record.`));
    };
    const chartFrame = (id,label,height=300) => {
      const svg = get(id), width = Math.max(320,svg.clientWidth || 800); svg.replaceChildren(); svg.style.height=height+'px'; svg.setAttribute('viewBox',`0 0 ${width} ${height}`); svg.setAttribute('aria-label',label);
      return {svg,width,height};
    };
    const chartText = (svg,value,x,y,anchor='middle') => { const label = svgElement('text',{x,y,'text-anchor':anchor}); label.textContent=String(value); svg.append(label); return label; };
    const title = (element,value) => { const child = svgElement('title'); child.textContent=String(value); element.append(child); };
    const monthlyChart = view => {
      const {svg,width,height} = chartFrame('dev-month-chart','Monthly observed commits for the selected products and contributors');
      const left=48,top=18,bottom=50,plotWidth=width-left-16,plotHeight=height-top-bottom, maximum=Math.max(1,...view.monthly.map(row=>row.total));
      if (!view.measurementAvailable) { chartText(svg,'History was not measured for this selection.',width/2,height/2); return; }
      if (!view.monthly.length) { chartText(svg,'No observed monthly range is available.',width/2,height/2); return; }
      [0,.5,1].forEach(fraction => { const y=top+plotHeight*(1-fraction), line=svgElement('line',{x1:left,x2:width-16,y1:y,y2:y,stroke:'#cbd5e1'}); svg.append(line); chartText(svg,number(Math.round(maximum*fraction)),left-6,y+4,'end'); });
      const band=plotWidth/view.monthly.length, step=Math.max(1,Math.ceil(view.monthly.length/Math.max(2,Math.floor(plotWidth/70))));
      view.monthly.forEach((row,index) => { let y=top+plotHeight; row.segments.forEach(segment => { if (!segment.commits) return; const size=plotHeight*segment.commits/maximum; y-=size; const rectangle=svgElement('rect',{x:left+index*band+.5,y,width:Math.max(0,band-Math.min(2,band*.1)),height:size,fill:segment.color}); title(rectangle,`${row.display_month || row.month}: ${segment.label}: ${number(segment.commits)} observed commits; monthly total ${number(row.total)}`); svg.append(rectangle); }); if (index%step===0 || index===view.monthly.length-1) chartText(svg,row.month,left+(index+.5)*band,height-20,index===0?'start':index===view.monthly.length-1?'end':'middle'); });
    };
    const repositoryChart = view => {
      const height=Math.max(170,view.repositoryBars.length*29+38), {svg,width}=chartFrame('dev-repo-chart','Observed commits by repository and selected contributor',height);
      const left=Math.min(155,width*.42), right=44, plotWidth=width-left-right, maximum=Math.max(1,...view.repositoryBars.map(row=>row.total || 0));
      if (!view.measurementAvailable) { chartText(svg,'History was not measured for this selection.',width/2,80); return; }
      if (!view.repositoryBars.length) { chartText(svg,'No repository observations are available.',width/2,80); return; }
      view.repositoryBars.forEach((row,index) => { const y=20+index*29; const label=chartText(svg,String(row.label).length>23?String(row.label).slice(0,20)+'…':row.label,left-7,y+13,'end'); title(label,row.repository); let x=left; row.segments.forEach(segment=>{ if(!segment.commits)return; const size=plotWidth*segment.commits/maximum, rectangle=svgElement('rect',{x,y,width:size,height:18,fill:segment.color}); title(rectangle,`${row.label}: ${segment.label}: ${number(segment.commits)} observed commits${row.status!=='completed'?'; incomplete history coverage':''}`); svg.append(rectangle); x+=size; }); chartText(svg,row.total===null?'—':number(row.total),Math.min(width-4,x+6),y+13,'start'); });
    };
    const render = () => {
      const chosen = Array.from(selected.options).filter(option=>option.selected).map(option=>option.value), view=buildDeveloperActivityView(report,product.value,chosen,mode.value);
      get('dev-filtered-commits').textContent=number(view.totals.commits); get('dev-filtered-touches').textContent=view.totals.commits===null?'Not measured':number(view.totals.file_change_entries);
      const legend=get('dev-chart-legend'); legend.replaceChildren(); view.series.forEach(series=>{ const item=text('span',''), swatch=text('i',''); swatch.className='dev-swatch'; swatch.style.backgroundColor=series.color; swatch.setAttribute('aria-hidden','true'); item.append(swatch,document.createTextNode(series.label)); legend.append(item); });
      get('dev-status').textContent =  `Contributors selected: ${number(view.selected.length)}. Repository history measured: ${view.measuredRepositories}/${view.repositoriesTotal}. ${!view.measurementAvailable?'Contributor totals are not measured for this selection. ':''}${view.unavailableRepositories.slice(0,3).map(repository=>repository.path+': '+repository.reason).join(' ')} ${view.range.start?`Monthly range ${view.range.start} to ${view.range.end} (${view.range.requested?'requested bounds where supplied; otherwise observed history':'observed history'}). `:'No dated monthly range was collected. '}${mode.value==='developer'&&view.otherContributors?`Charts show the ${number(view.topContributors)} highest-commit selected contributors separately and combine ${number(view.otherContributors)} into Other; counts are preserved. `:''}${view.range.limited?'Earlier months are combined into the Earlier bar; the remaining bars show the last 1,199 months. Complete evidence below retains every original month. ':''}${view.measurementAvailable?'Zero means no collected commits for that month, not verified inactivity when history is partial.':'Unavailable history is kept separate from measured zero activity.'}`;
      monthlyChart(view); repositoryChart(view);
      table('dev-month-table','Monthly totals for these filters',[['display_month','Month / period (UTC)'],['total','Observed commits']],view.monthly);
      table('dev-repo-table','Repository totals for these filters',[['label','Repository / product'],['total','Observed commits'],['status','History coverage']],view.repositories);
      table('dev-area-table','Top five changed areas per selected contributor',[['developer_id','Contributor'],['repository','Repository / product'],['area','Code area'],['commits','Observed commits'],['file_change_entries','File touches'],['additions','Text lines added'],['deletions','Text lines removed']],view.areas);
      get('dev-area-count').textContent=view.areasOmitted?`${number(view.areasOmitted)} additional top-area rows are outside this preview; complete area evidence is below.`:'Areas are folder/path groupings. File touches may count repeated changes to the same file; line counts exclude binary changes.';
    };
    product.addEventListener('change',render); selected.addEventListener('change',render); mode.addEventListener('change',render);
    get('dev-all').addEventListener('click',()=>{ for(const option of selected.options)option.selected=true; render(); });
    get('dev-clear').addEventListener('click',()=>{ for(const option of selected.options)option.selected=false; render(); });
    get('dev-controls').hidden=false; render();
    let timer; const resize=()=>{clearTimeout(timer);timer=setTimeout(render,150);}; window.addEventListener('resize',resize); if(window.ResizeObserver)new ResizeObserver(resize).observe(get('dev-charts'));
  } catch (_) { const status=get('dev-status'); if(status){status.textContent='Interactive charts could not be loaded. The complete readable contributor evidence below is still available.';status.classList.add('dev-error');} }
})();
""".replace("/*AGGREGATION*/", _AGGREGATION)


def _number(value: Any) -> str:
    return (
        f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else "Not measured"
    )


def _color(index: int) -> str:
    return f"hsl({index * 137 % 360}, 62%, 36%)"


def _records(value: Any) -> list[dict[str, Any]]:
    return (
        [record for record in value if isinstance(record, dict)] if isinstance(value, list) else []
    )


def _safe_json(report: Mapping[str, Any]) -> str:
    return (
        json.dumps(report, ensure_ascii=False, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _native_table(
    caption: str,
    columns: Sequence[tuple[str, str]],
    records: Sequence[dict[str, Any]],
    escape: Callable[[object], str],
    names: Mapping[str, str],
    *,
    colors: Mapping[str, str] | None = None,
) -> str:
    def value(record: Mapping[str, Any], key: str) -> str:
        raw = record.get(key)
        if key in {"developer_id", "id"}:
            return names.get(str(raw), str(raw or "Not supplied"))
        if raw is None:
            return "Not measured"
        if isinstance(raw, bool):
            return "Yes" if raw else "No"
        return _number(raw) if isinstance(raw, int) and not isinstance(raw, bool) else str(raw)

    out = [
        f'<div class="dev-table-wrap" tabindex="0" role="group" aria-label="{escape(caption)}"><table class="dev-table"><caption>{escape(caption)}</caption><thead><tr>'
    ]
    out.extend(f'<th scope="col">{escape(label)}</th>' for _, label in columns)
    out.append("</tr></thead><tbody>")
    for record in records[:STATIC_TABLE_ROWS]:
        out.append("<tr>")
        for key, _ in columns:
            swatch = ""
            if colors is not None and key == "id" and str(record.get("id")) in colors:
                swatch = f'<span class="dev-swatch" aria-hidden="true" style="background:{colors[str(record["id"])]}"></span> '
            out.append(f"<td>{swatch}{escape(value(record, key))}</td>")
        out.append("</tr>")
    if not records:
        out.append(
            f'<tr><td colspan="{len(columns)}">No collected records in this dataset.</td></tr>'
        )
    out.append("</tbody></table></div>")
    if len(records) > STATIC_TABLE_ROWS:
        out.append(
            f'<p class="dev-help">Preview: {STATIC_TABLE_ROWS:,} of {len(records):,} rows. The compact text table below contains every collected row and can be copied into a spreadsheet.</p><details><summary>Read all {len(records):,} rows as a compact text table</summary>'
        )
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer, delimiter="\t", lineterminator="\n")
        writer.writerow([label for _, label in columns])
        writer.writerows([[value(record, key) for key, _ in columns] for record in records])
        # A single escaped text node keeps the complete no-JS evidence readable
        # without constructing hundreds of thousands of table cells.
        out.append(
            f'<pre class="dev-complete" tabindex="0" role="group" aria-label="{escape(caption + ": all records")}">{escape_html(buffer.getvalue(), quote=True)}</pre></details>'
        )
    return "\n".join(out)


def render_developer_activity(
    report: dict[str, Any] | None, *, escape: Callable[[object], str]
) -> str:
    """Render public pseudonyms and changes; never embed the private decoder."""
    out = [
        '<section class="dev-section" id="developer-activity" aria-labelledby="developer-activity-heading"><h3 id="developer-activity-heading">Contributor activity</h3>'
    ]
    if report is None:
        return (
            out[0]
            + '<p class="dev-help">Pseudonymous contributor activity was not collected for this scan. Run a scan with contributor activity enabled to show the roster, monthly history and changed areas.</p></section>'
        )
    developers = _records(report.get("developers"))
    repositories = _records(report.get("repositories"))
    names = {
        str(record.get("id")): str(record.get("label") or record.get("id")) for record in developers
    }
    colors = {str(record.get("id")): _color(index) for index, record in enumerate(developers)}
    raw_totals = report.get("totals")
    totals = raw_totals if isinstance(raw_totals, dict) else {}
    if report.get("collected_at"):
        out.append(
            f'<p class="dev-help">Contributor history collected: {escape(report["collected_at"])}.</p>'
        )

    out.extend(
        [
            '<p class="dev-help dev-context">Contributor aliases, such as dev 01, stay fixed within this report. Do not match dev numbers across separate child or overall reports. The author-to-alias decoder is a separate private CSV generated through the CLI; it is not embedded or downloadable here.</p>',
            f'<p class="dev-help">Collection status: {escape(report.get("status", "not supplied"))}. {escape(report.get("time_basis", "UTC committer timestamps; attributed to the commit author."))}</p>',
            f'<p class="dev-help">Requested UTC range: {escape(report.get("since") or "unbounded")} to {escape(report.get("until") or "unbounded")}. Observed commit dates: {escape(report.get("first_commit_at") or "none collected")} to {escape(report.get("last_commit_at") or "none collected")}.</p>',
            '<div class="dev-kpis">',
            f"<span><strong>{_number(totals.get('commits'))}</strong> observed commits across repositories</span>",
            f"<span><strong>{len(developers):,}</strong> contributor aliases</span>",
            f"<span><strong>{len(repositories):,}</strong> repositories in scope</span></div>",
            '<p class="dev-help">Counts describe recorded changes, not working hours, productivity, expertise or current ownership. Shared history can be counted in more than one repository. Shallow histories, collection limits and unavailable repositories can hide activity.</p>',
            '<div id="dev-controls" class="dev-controls" hidden><label for="dev-product">Product / repository<select id="dev-product"><option value="">All products / repositories</option>',
        ]
    )
    for repository in repositories:
        out.append(
            f'<option value="{escape(repository.get("path", "."))}">{escape(repository.get("name") or repository.get("path", "."))}</option>'
        )
    out.append(
        '</select></label><label for="dev-contributors">Contributors (select one or more)<select id="dev-contributors" multiple size="4" aria-describedby="dev-selection-help">'
    )
    for developer in developers:
        out.append(
            f'<option value="{escape(developer.get("id", ""))}" selected>{escape(developer.get("label") or developer.get("id", "Contributor"))}</option>'
        )
    out.extend(
        [
            '</select></label><label for="dev-mode">Chart display<select id="dev-mode"><option value="aggregate">Aggregate selected contributors</option><option value="developer">By contributor</option></select></label><button type="button" id="dev-all">Select all contributors</button><button type="button" id="dev-clear">Clear contributor selection</button></div>',
            '<p id="dev-selection-help" class="dev-help">Use the contributor list to select several aliases; your device may use Control/Command or Shift for multiple selections. Select all or clear the selection to start again. Filters keep each alias and color unchanged.</p>',
            '<noscript><p class="dev-help">Interactive charts need JavaScript. Every collected record remains readable in the complete native evidence disclosures below.</p></noscript>',
            '<p id="dev-status" class="dev-status" role="status" aria-live="polite"></p>',
            '<p class="dev-help">Filtered totals: <strong id="dev-filtered-commits">Not selected</strong> observed commits · <strong id="dev-filtered-touches">Not selected</strong> file touches.</p>',
            '<div id="dev-chart-legend" class="dev-legend" role="group" aria-label="Contributors in charts"></div>',
            '<div id="dev-charts" class="dev-chart-grid"><section class="dev-chart-panel" aria-labelledby="dev-month-heading"><h4 id="dev-month-heading">Monthly commits</h4><svg id="dev-month-chart" class="dev-chart" role="img" aria-label="Monthly contributor activity"></svg><p class="dev-help">Empty months have zero collected commits. Exact monthly totals are in the filtered table below.</p></section><section class="dev-chart-panel" aria-labelledby="dev-repo-heading"><h4 id="dev-repo-heading">Commits by repository</h4><svg id="dev-repo-chart" class="dev-chart" role="img" aria-label="Contributor activity by repository"></svg><p class="dev-help">Colors identify contributors in the By contributor view. Large repository lists combine the smallest repositories into Other; the filtered table retains every repository.</p></section></div>',
            '<details><summary>Exact monthly and repository totals for these filters</summary><div id="dev-month-table" class="dev-table-wrap" tabindex="0" role="group" aria-label="Filtered monthly commits"></div><div id="dev-repo-table" class="dev-table-wrap" tabindex="0" role="group" aria-label="Filtered repository commits"></div></details>',
            '<details><summary>Most changed code areas for the selected contributors</summary><p id="dev-area-count" class="dev-help"></p><div id="dev-area-table" class="dev-table-wrap" tabindex="0" role="group" aria-label="Filtered changed areas"></div></details>',
            "<details><summary>Complete contributor roster and collected activity evidence</summary>",
        ]
    )
    roster_columns = [
        ("id", "Contributor"),
        ("commits", "Observed commits"),
        ("repository_count", "Repositories"),
        ("file_change_entries", "File touches"),
        ("additions", "Text lines added"),
        ("deletions", "Text lines removed"),
        ("first_commit_at", "First observed commit (UTC)"),
        ("last_commit_at", "Last observed commit (UTC)"),
    ]
    datasets = [
        ("Contributor roster", roster_columns, developers),
        (
            "Repository collection coverage",
            [
                ("path", "Repository"),
                ("status", "Status"),
                ("commits", "Observed commits"),
                ("shallow", "Shallow history"),
                ("commit_limit_reached", "Commit cap reached"),
                ("reason", "Coverage detail"),
            ],
            repositories,
        ),
        (
            "Complete monthly commit records",
            [
                ("repository", "Repository"),
                ("developer_id", "Contributor"),
                ("month", "Month (UTC)"),
                ("commits", "Observed commits"),
            ],
            _records(report.get("timeline")),
        ),
        (
            "Complete repository / contributor records",
            [
                ("repository", "Repository"),
                ("developer_id", "Contributor"),
                ("commits", "Observed commits"),
                ("file_change_entries", "File touches"),
                ("additions", "Text lines added"),
                ("deletions", "Text lines removed"),
                ("binary_file_entries", "Binary file touches"),
            ],
            _records(report.get("repository_developers")),
        ),
        (
            "Complete changed-area records",
            [
                ("repository", "Repository"),
                ("developer_id", "Contributor"),
                ("area", "Code area / path group"),
                ("commits", "Observed commits"),
                ("file_change_entries", "File touches"),
                ("additions", "Text lines added"),
                ("deletions", "Text lines removed"),
                ("binary_file_entries", "Binary file touches"),
            ],
            _records(report.get("areas")),
        ),
    ]
    for caption, columns, records in datasets:
        out.append(f"<details><summary>{escape(caption)} ({len(records):,} records)</summary>")
        out.append(
            _native_table(
                caption,
                columns,
                records,
                escape,
                names,
                colors=colors if caption == "Contributor roster" else None,
            )
        )
        out.append("</details>")
    out.append("</details>")
    limitations = report.get("limitations", [])
    if isinstance(limitations, list) and limitations:
        out.append("<details><summary>Collection method and limits</summary><ul>")
        out.extend("<li>" + escape(value) + "</li>" for value in limitations)
        out.append("</ul></details>")
    out.extend(
        [
            '<script type="application/json" id="codescan-developer-data">'
            + _safe_json(report)
            + "</script>",
            "<script>" + _CONTROLLER + "</script>",
            "</section>",
        ]
    )
    return "\n".join(out)
