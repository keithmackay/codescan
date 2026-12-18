"""The executive brief's "Work mix" section: an estimate from Git history, with file-type filters.

Python renders the complete all-types (or scan-time-filtered) view, so the page reads the same
without JavaScript and in print. The script below redraws the same markup from the embedded
aggregate matrix when file types are switched off; its arithmetic mirrors `compute`,
`tenths` and the donut geometry in work_mix.py step for step, and a test holds the two equal.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from codespyglass.insights.work_estimate import (
    BASES,
    PURPOSE_LABELS,
    PURPOSES,
    TOOL_GENERATED_TYPES,
    TYPES,
    VENDORED_TYPE,
    compute,
    default_included,
)
from codespyglass.renderers.work_mix import GEOMETRY, _e, donut_svg, tenths

SURFACE = "#ffffff"
# Okabe-Ito hues in the AI chart's order and colours, so a category means the same colour in
# both charts; "revert" adds Tol's wine next to "fix". Checked with the dataviz validator on
# the white report surface: lightness band, chroma floor, adjacent colour-blind separation
# (worst deutan dE 9.6) and normal-vision separation (worst 20.0) pass. Orange and sky blue
# sit below 3:1 against white, so the key always prints values and shares as text.
TYPE_COLORS: Mapping[str, str] = {
    "feature": "#0072B2",
    "fix": "#D55E00",
    "revert": "#882255",
    "refactor": "#009E73",
    "test": "#E69F00",
    "docs": "#56B4E9",
    "chore": "#CC79A7",
    "other": "#8A8A8A",
}
PURPOSE_COLORS: Mapping[str, str] = {
    "innovation": "#0072B2",
    "ktlo": "#D55E00",
    "maintenance": "#009E73",
    "tests": "#E69F00",
    "docs": "#56B4E9",
    "chores": "#CC79A7",
    "unclassified": "#8A8A8A",
}
TYPE_LABELS: Mapping[str, str] = {
    "feature": "Feature",
    "fix": "Fix",
    "revert": "Revert",
    "refactor": "Refactor",
    "test": "Test",
    "docs": "Docs",
    "chore": "Chore",
    "other": "Unclassified",
}
BASIS_WORDS: Mapping[str, str] = {
    "convention": "from the commit-message convention",
    "files": "from the files changed",
    "keyword": "from subject keywords",
    "unclassified": "unclassified",
}
NO_TYPES = "No file types are included. Select at least one to see the mix."
QUARTERS_SHOWN = 8


def commas(value: int) -> str:
    return f"{value:,}"


def compact(value: int) -> str:
    """Short integer label for the donut centre; integer arithmetic so the script agrees."""
    if value < 10_000:
        return commas(value)
    if value < 100_000:
        tenth = (value + 50) // 100
        return f"{tenth // 10}.{tenth % 10}k"
    if value < 999_500:
        return f"{(value + 500) // 1000}k"
    hundredth = (value + 5000) // 10_000
    return f"{hundredth // 100}.{hundredth % 100:02d}M"


def pct(value: int) -> str:
    return f"{value // 10}.{value % 10}%"


def _swatch(color: str, filled: bool) -> str:
    if filled:
        return f'<i class="wm-sw" style="background:{color}"></i>'
    return f'<i class="wm-sw wm-sw0" style="border-color:{color}"></i>'


def chart(kind: str, values: Mapping[str, int], included: int) -> str:
    """The donut for 'purpose' (changed lines) or 'type' (commits), or an empty-state line."""
    purpose = kind == "purpose"
    order = PURPOSES if purpose else TYPES
    labels = PURPOSE_LABELS if purpose else TYPE_LABELS
    total = sum(values[key] for key in order)
    if not included:
        return f'<p class="wm-empty">{NO_TYPES}</p>'
    if total <= 0:
        what = "changed lines" if purpose else "commits"
        return f'<p class="wm-empty">No {what} in the included file types.</p>'
    shares = tenths({key: values[key] for key in order})
    title = "Purpose of the work by changed lines" if purpose else "Commit type by commits"
    words = "; ".join(
        f"{labels[key]} {commas(values[key])} ({pct(shares[key])})" for key in order if values[key]
    )
    return donut_svg(
        {key: values[key] for key in order},
        title,
        f"{title}: {words}.",
        order=order,
        colors=PURPOSE_COLORS if purpose else TYPE_COLORS,
        labels=labels,
        center=compact(total) if purpose else commas(total),
        unit="changed lines" if purpose else "commits",
        surface=SURFACE,
    )


def key_rows(kind: str, now: Mapping[str, Any], recent: Mapping[str, Any] | None) -> str:
    """Key table rows: real text for every category, zero rows muted."""
    purpose = kind == "purpose"
    order = PURPOSES if purpose else TYPES
    labels = PURPOSE_LABELS if purpose else TYPE_LABELS
    colors = PURPOSE_COLORS if purpose else TYPE_COLORS
    values = now["lines"] if purpose else now["types"]
    shares = tenths({key: values[key] for key in order})
    recent_values = None if recent is None else (recent["lines"] if purpose else recent["types"])
    recent_shares = (
        None if recent_values is None else tenths({key: recent_values[key] for key in order})
    )
    rows = []
    for key in order:
        cells = [commas(values[key]), pct(shares[key])]
        if recent_shares is not None:
            cells.append(pct(recent_shares[key]))
        if purpose:
            cells.append(commas(now["commits"][key]))
        rows.append(
            ("<tr>" if values[key] else '<tr class="wm-zero">')
            + f"<td>{_swatch(colors[key], bool(values[key]))}</td>"
            + f"<th scope=row>{_e(labels[key])}</th>"
            + "".join(f'<td class="num">{cell}</td>' for cell in cells)
            + "</tr>"
        )
    return "".join(rows)


def status(now: Mapping[str, Any], full: Mapping[str, Any], included: int, slots: int) -> str:
    if not included:
        return NO_TYPES
    if included == slots:
        return (
            f"Counting all {slots} file types: {commas(now['total_lines'])} changed lines in "
            f"{commas(now['total_files'])} file changes across {commas(now['total_commits'])} "
            "commits."
        )
    return (
        f"Counting {included} of {slots} file types: {commas(now['total_lines'])} of "
        f"{commas(full['total_lines'])} changed lines, {commas(now['total_files'])} of "
        f"{commas(full['total_files'])} file changes, {commas(now['total_commits'])} of "
        f"{commas(full['total_commits'])} commits."
    )


def headline(now: Mapping[str, Any], included: int) -> str:
    lines = now["lines"]
    if not included or now["total_lines"] <= 0:
        return "By changed lines: nothing to show for the included file types."
    shares = tenths({key: lines[key] for key in PURPOSES})
    top = sorted(
        (key for key in PURPOSES if lines[key]), key=lambda key: (-lines[key], PURPOSES.index(key))
    )[:3]
    return "By changed lines: " + " · ".join(
        f"{PURPOSE_LABELS[key]} {pct(shares[key])}" for key in top
    )


def basis_line(now: Mapping[str, Any]) -> str:
    parts = [f"{commas(now['basis'][key])} {BASIS_WORDS[key]}" for key in BASES]
    return "How each commit type was decided: " + ", ".join(parts) + "."


def _inert(data: object) -> str:
    return (
        json.dumps(data, ensure_ascii=True, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def script_data(entry: Mapping[str, Any], show_types: bool, show_recent: bool) -> dict[str, Any]:
    """Everything the script needs: aggregate counts by category and file type, no text from
    the project beyond file-type names."""
    return {
        "fileTypes": [
            {"name": item.get("name"), "lines": item.get("lines"), "files": item.get("files")}
            for item in entry.get("file_types") or []
        ],
        "defaultExcluded": list(entry.get("default_excluded") or []),
        "windows": {
            name: {
                "matrix": window.get("matrix") or [],
                "commit_groups": window.get("commit_groups") or [],
            }
            for name, window in (entry.get("windows") or {}).items()
        },
        "types": list(TYPES),
        "purposes": list(PURPOSES),
        "bases": list(BASES),
        "typeLabels": dict(TYPE_LABELS),
        "purposeLabels": dict(PURPOSE_LABELS),
        "typeColors": dict(TYPE_COLORS),
        "purposeColors": dict(PURPOSE_COLORS),
        "basisWords": dict(BASIS_WORDS),
        "geometry": {**GEOMETRY, "surface": SURFACE},
        "preset": list(TOOL_GENERATED_TYPES),
        "showTypes": show_types,
        "showRecent": show_recent,
        "noTypes": NO_TYPES,
    }


def _members(members: object) -> str:
    """The formats folded into 'Other types', largest first, shortened to a few names."""
    if not isinstance(members, list) or not members:
        return ""
    names = [str(name) for name in members]
    more = f" and {len(names) - 5} more" if len(names) > 6 else ""
    return f"<small>{_e(', '.join(names[:5] if more else names) + more)}</small>"


def _filters(entry: Mapping[str, Any], included: Collection[int]) -> str:
    items = entry.get("file_types") or []
    boxes = "".join(
        f'<li><label><input type="checkbox" value="{slot}"'
        + (" checked" if slot in included else "")
        + f"> {_e(item.get('name'))} <span>{commas(int(item.get('lines') or 0))} lines · "
        f"{commas(int(item.get('files') or 0))} file changes</span></label>"
        + _members(item.get("members"))
        + "</li>"
        for slot, item in enumerate(items)
    )
    present = [name for name in TOOL_GENERATED_TYPES if any(i.get("name") == name for i in items)]
    preset = (
        "The preset unchecks " + ", ".join(present) + "."
        if present
        else "None of the preset's formats changed in this history."
    )
    return (
        '<details class="wm-filter" hidden><summary>Include file types '
        f'<span data-wm="count">({len(included)} of {len(items)})</span></summary>'
        "<fieldset><legend>File types counted in the charts below</legend>"
        '<div class="wm-actions"><button type="button" data-wm-action="all">Select all</button>'
        '<button type="button" data-wm-action="none">Clear</button>'
        '<button type="button" data-wm-action="preset">Hide vendored files and formats often '
        "generated by tools</button></div>"
        f'<p class="brief-note">{_e(preset)} Nothing is hidden unless you choose it. A commit '
        "counts when it changed at least one checked file type; its type and purpose still come "
        "from all of its files.</p>"
        f'<ul class="wm-types">{boxes}</ul></fieldset></details>'
    )


def _key_table(kind: str, recent_label: str | None, body: str) -> str:
    purpose = kind == "purpose"
    head = (
        "<th></th><th>Purpose</th><th class=num>Changed lines</th><th class=num>Share</th>"
        if purpose
        else "<th></th><th>Type</th><th class=num>Commits</th><th class=num>Share</th>"
    )
    if recent_label:
        head += f"<th class=num>{_e(recent_label)}</th>"
    if purpose:
        head += "<th class=num>Commits</th>"
    return (
        f'<div class="wm-keywrap"><table class="wm-key"><thead><tr>{head}</tr></thead>'
        f'<tbody data-wm="{kind}-key">{body}</tbody></table></div>'
    )


def _quarters(entry: Mapping[str, Any]) -> str:
    rows = list(entry.get("quarters") or [])[-QUARTERS_SHOWN:]
    if len(rows) < 2:
        return ""
    body = []
    for row in rows:
        lines = {key: int((row.get("purpose_lines") or {}).get(key) or 0) for key in PURPOSES}
        shares = tenths(lines)
        body.append(
            f"<tr><th scope=row>{_e(row.get('quarter'))}</th>"
            f"<td class=num>{commas(int(row.get('commits') or 0))}</td>"
            + "".join(f"<td class=num>{pct(shares[key])}</td>" for key in PURPOSES)
            + "</tr>"
        )
    head = "".join(f"<th class=num>{_e(PURPOSE_LABELS[key])}</th>" for key in PURPOSES)
    return (
        f"<details class=brief-more><summary>By quarter, last {len(rows)} (share of changed "
        "lines, all file types)</summary><div class=wm-scroll><table><thead><tr><th>Quarter</th>"
        f"<th class=num>Commits</th>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"
        "</div></details>"
    )


def _repositories(block: Mapping[str, Any]) -> str:
    repos = [row for row in block.get("repositories") or [] if isinstance(row, Mapping)]
    if len(repos) < 2:
        return ""
    body = []
    for repo in repos:
        if repo.get("status") != "completed":
            body.append(
                f"<tr><th scope=row><code>{_e(repo.get('path'))}</code></th>"
                f'<td colspan="{len(PURPOSES) + 1}">Not available</td></tr>'
            )
            continue
        now = compute(repo, set(range(len(repo.get("file_types") or []))))
        shares = tenths({key: now["lines"][key] for key in PURPOSES})
        body.append(
            f"<tr><th scope=row><code>{_e(repo.get('path'))}</code></th>"
            f"<td class=num>{commas(now['total_commits'])}</td>"
            + "".join(f"<td class=num>{pct(shares[key])}</td>" for key in PURPOSES)
            + "</tr>"
        )
    head = "".join(f"<th class=num>{_e(PURPOSE_LABELS[key])}</th>" for key in PURPOSES)
    return (
        "<details class=brief-more><summary>By repository (share of changed lines, all file "
        "types)</summary><div class=wm-scroll><table><thead><tr><th>Repository</th>"
        f"<th class=num>Commits</th>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"
        "</div></details>"
    )


def _vendored_note(entry: Mapping[str, Any], full: Mapping[str, Any]) -> str:
    vendored = sum(
        int(item.get("lines") or 0)
        for item in entry.get("file_types") or []
        if item.get("name") == VENDORED_TYPE
    )
    if not full["total_lines"] or vendored * 2 < full["total_lines"]:
        return ""
    share = tenths({"vendored": vendored, "rest": full["total_lines"] - vendored})["vendored"]
    return (
        f'<p class="brief-note">Vendored or generated files make up {pct(share)} of all changed '
        "lines. Uncheck them under Include file types, or use the preset, to see the mix of the "
        "team's own changes.</p>"
    )


def _how(block: Mapping[str, Any], entry: Mapping[str, Any]) -> str:
    items = [str(rule) for rule in block.get("rules") or []]
    reviewed = block.get("reviewed_labels")
    count = int(entry.get("reviewed_commits") or 0)
    items.append(
        f"{commas(count)} commits used a reviewed label from the private overlay."
        if reviewed == "used"
        else "The private reviewed-label overlay could not be read, so no reviewed labels were "
        "used."
        if reviewed == "unavailable"
        else "No reviewed labels exist for these repositories, so every purpose here is inferred."
    )
    issue = (block.get("issue_linkage") or {}).get("reason")
    if issue:
        items.append(str(issue))
    items.extend(str(item) for item in block.get("limitations") or [])
    return (
        "<details class=brief-more><summary>How this is decided</summary><ul>"
        + "".join(f"<li>{_e(item)}</li>" for item in items)
        + "</ul></details>"
    )


def render_work_estimate(block: Mapping[str, Any] | None, *, ai_types: bool = False) -> str:
    """The Work mix section, or '' when Git insights were not collected."""
    if not isinstance(block, Mapping) or not block.get("version"):
        return ""
    entry = block.get("aggregate") or {}
    intro = (
        '<section id="work-mix" class="wm-est" aria-labelledby="work-mix-heading">'
        '<h3 id="work-mix-heading">Work mix <span class="tag tag-heuristic">Inferred</span></h3>'
    )
    if entry.get("status") != "completed":
        return (
            intro + f'<p class="brief-note">Not available: {_e(entry.get("reason") or "")} '
            "The estimate needs non-merge commits that change files.</p></section>"
        )
    included = default_included(entry)
    slots = len(entry.get("file_types") or [])
    every = set(range(slots))
    windows = entry.get("windows") or {}
    show_recent = int((windows.get("recent") or {}).get("commits") or 0) < int(
        entry.get("commits_analysed") or 0
    )
    recent_label = f"Recent {commas(int(windows['recent']['commits']))}" if show_recent else None
    now = compute(entry, included)
    recent = compute(entry, included, "recent") if show_recent else None
    full = compute(entry, every)
    excluded = list(entry.get("default_excluded") or [])
    out = [
        intro,
        (
            f'<p class="brief-note">Estimated from {commas(int(entry["commits_analysed"]))} commits '
            f"({_e(entry.get('first_commit_at'))} to {_e(entry.get('last_commit_at'))}) by fixed "
            "rules on commit subjects, the kinds of files changed and line counts. It is not a "
            "reviewed classification; <code>codespyglass delivery</code> keeps reviewed quarterly "
            "labels separately.</p>"
        ),
        f'<p class="wm-headline" data-wm="headline">{_e(headline(now, len(included)))}</p>',
        _vendored_note(entry, full),
        "<details class=brief-more><summary>Open the estimated work mix</summary>",
        _filters(entry, included),
        (
            f'<p class="wm-status" aria-live="polite" data-wm="status">'
            f"{_e(status(now, full, len(included), slots))}</p>"
        ),
    ]
    if excluded:
        out.append(
            '<p class="brief-note">Excluded when the scan ran (<code>--work-mix-exclude</code>): '
            f"{_e(', '.join(excluded))}.</p>"
        )
    out.append(
        "<h4>Purpose of the work, by changed lines</h4>"
        f'<div class="wm-wrap"><div class="wm-chart" data-wm="purpose-chart">'
        f"{chart('purpose', now['lines'], len(included))}</div>"
        + _key_table("purpose", recent_label, key_rows("purpose", now, recent))
        + "</div>"
        '<p class="brief-note">KTLO and Maintenance together are what is often called '
        "maintenance: KTLO keeps current behaviour working (fixes and reverts); Maintenance "
        "refactors or replaces existing code. Tests, Docs and Chores &amp; tooling are counted "
        "by the files changed, whatever the commit says.</p>"
    )
    if ai_types:
        out.append(
            '<p class="brief-note">Commit types for recent work are in the AI review above, so '
            "the rule-based commit-type chart is not repeated here.</p>"
        )
    else:
        out.append(
            "<h4>Commit type, by commits</h4>"
            f'<div class="wm-wrap"><div class="wm-chart" data-wm="type-chart">'
            f"{chart('type', now['types'], len(included))}</div>"
            + _key_table("type", recent_label, key_rows("type", now, recent))
            + "</div>"
            f'<p class="brief-note"><span data-wm="basis">{_e(basis_line(now))}</span> The “Fixes versus new '
            "work” tile uses subject wording only, so its fix share can differ.</p>"
        )
    out.append(_how(block, entry))
    out.append(_quarters(entry))
    out.append(_repositories(block))
    out.append(
        '<script type="application/json" id="codespyglass-work-mix-data">'
        f"{_inert(script_data(entry, not ai_types, show_recent))}</script>"
    )
    out.append("</details></section>")
    return "".join(out)


def work_estimate_markdown(block: Mapping[str, Any] | None) -> list[str]:
    """Plain tables for report.md, honouring scan-time file-type exclusions."""
    if not isinstance(block, Mapping) or not block.get("version"):
        return []
    entry = block.get("aggregate") or {}
    lines = ["", "### Estimated work mix (inferred from Git history)", ""]
    if entry.get("status") != "completed":
        return [*lines, f"Not available: {entry.get('reason') or 'no history'}", ""]
    included = default_included(entry)
    now = compute(entry, included)
    shares = tenths({key: now["lines"][key] for key in PURPOSES})
    type_shares = tenths({key: now["types"][key] for key in TYPES})
    lines.append(
        "An estimate by fixed rules on commit subjects, the kinds of files changed and line "
        f"counts, over {commas(int(entry['commits_analysed']))} commits "
        f"({entry.get('first_commit_at')} to {entry.get('last_commit_at')}). Not a reviewed "
        "classification; see report.html (How this is decided) for the rules."
    )
    excluded: Sequence[str] = entry.get("default_excluded") or []
    if excluded:
        lines.append(f"File types excluded at scan time: {', '.join(excluded)}.")
    lines.extend(["", "| Purpose | Changed lines | Share | Commits |", "|---|---:|---:|---:|"])
    for key in PURPOSES:
        lines.append(
            f"| {PURPOSE_LABELS[key]} | {commas(now['lines'][key])} | {pct(shares[key])} | "
            f"{commas(now['commits'][key])} |"
        )
    lines.extend(["", "| Commit type | Commits | Share |", "|---|---:|---:|"])
    for key in TYPES:
        lines.append(
            f"| {TYPE_LABELS[key]} | {commas(now['types'][key])} | {pct(type_shares[key])} |"
        )
    lines.extend(["", basis_line(now), ""])
    return lines


WORK_ESTIMATE_STYLE = """
.wm-headline{margin:.3rem 0 0;font-weight:600}
.wm-est h4{margin:1rem 0 .2rem;font-size:.98rem}
.wm-chart{flex:0 0 auto;max-width:100%}.wm-empty{margin:.6rem 0;padding:.8rem 1rem;border:1px dashed var(--line);border-radius:8px;color:var(--muted)}
.wm-filter{margin:.4rem 0;padding:.3rem .8rem .6rem;background:var(--wash);border:1px solid var(--line);border-radius:10px}
.wm-filter>summary{cursor:pointer;color:var(--blue);font-weight:600;padding:.3rem 0}
.wm-filter fieldset{border:0;margin:0;padding:0;min-width:0}.wm-filter legend{font-size:.86rem;color:var(--muted);padding:0}
.wm-actions{display:flex;flex-wrap:wrap;gap:.4rem;margin:.4rem 0}
.wm-actions button{font:inherit;font-size:.82rem;padding:.3rem .7rem;border:1px solid var(--line);border-radius:999px;background:var(--paper);color:var(--ink);cursor:pointer}
.wm-actions button:focus-visible,.wm-types input:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
.wm-types{list-style:none;margin:.5rem 0 0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(14rem,1fr));gap:.25rem .8rem;font-size:.86rem}
.wm-types label{cursor:pointer}.wm-types span,.wm-types small{display:block;color:var(--muted);margin-left:1.55rem;font-size:.76rem}
.wm-status{margin:.3rem 0;font-size:.86rem;color:var(--muted)}
.wm-scroll{overflow-x:auto;max-width:100%}
.wm-keywrap{flex:1 1 15rem;min-width:0;max-width:30rem;overflow-x:auto}.wm-keywrap .wm-key{max-width:none;width:100%}
@media(max-width:480px){.wm-key td,.wm-key th{padding:.3rem .2rem}.wm-key{font-size:.78rem}.wm-key td:first-child{width:1rem}}
@media print{.wm-filter{display:none}}
"""


ESTIMATE_JS = r"""
var CodespyglassWorkMix=(function(){
  function commas(n){return String(n).replace(/\B(?=(\d{3})+(?!\d))/g,',');}
  function compact(n){
    if(n<10000) return commas(n);
    if(n<100000){var t=Math.floor((n+50)/100); return Math.floor(t/10)+'.'+(t%10)+'k';}
    if(n<999500) return Math.floor((n+500)/1000)+'k';
    var h=Math.floor((n+5000)/10000), r=h%100; return Math.floor(h/100)+'.'+(r<10?'0':'')+r+'M';
  }
  function pct(v){return Math.floor(v/10)+'.'+(v%10)+'%';}
  function esc(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#x27;');}
  function tenths(counts,keys){
    var total=0,out={},exact={},spare=1000;
    keys.forEach(function(k){total+=counts[k];});
    if(total<=0){keys.forEach(function(k){out[k]=0;}); return out;}
    keys.forEach(function(k){exact[k]=counts[k]*1000/total; out[k]=Math.floor(exact[k]); spare-=out[k];});
    keys.slice().sort(function(a,b){var d=(out[a]-exact[a])-(out[b]-exact[b]); return d!==0?d:(a<b?-1:a>b?1:0);})
      .slice(0,spare).forEach(function(k){out[k]+=1;});
    return out;
  }
  function compute(data,included,name){
    var w=data.windows[name]||{matrix:[],commit_groups:[]}, r={lines:{},files:{},commits:{},types:{},basis:{}};
    data.purposes.forEach(function(p){r.lines[p]=0;r.files[p]=0;r.commits[p]=0;});
    data.types.forEach(function(t){r.types[t]=0;}); data.bases.forEach(function(b){r.basis[b]=0;});
    w.matrix.forEach(function(c){if(included[c[1]]){r.lines[data.purposes[c[0]]]+=c[2]; r.files[data.purposes[c[0]]]+=c[3];}});
    w.commit_groups.forEach(function(g){
      if(g[3].some(function(s){return included[s];})){r.types[data.types[g[0]]]+=g[4]; r.commits[data.purposes[g[1]]]+=g[4]; r.basis[data.bases[g[2]]]+=g[4];}
    });
    r.total_lines=0;r.total_files=0;r.total_commits=0;
    data.purposes.forEach(function(p){r.total_lines+=r.lines[p]; r.total_files+=r.files[p];});
    data.types.forEach(function(t){r.total_commits+=r.types[t];});
    return r;
  }
  function donut(g,counts,keys,colors,labels,title,desc,center,unit){
    var sh=tenths(counts,keys);
    function hover(k){
      return 'data-kind="'+k+'" data-label="'+esc(labels[k])+'" data-share="'+pct(sh[k])+'" tabindex="0"';}
    function tip(k){return '<title>'+esc(labels[k]+': '+commas(counts[k])+' '+unit+' ('+pct(sh[k])+')')+'</title>';}
    var total=0,raw={},rawKeys=[],small={},nSmall=0,big=0,fr={},frKeys=[],body='';
    keys.forEach(function(k){total+=counts[k];});
    keys.forEach(function(k){if(counts[k]>0){raw[k]=counts[k]/total; rawKeys.push(k);}});
    rawKeys.forEach(function(k){if(raw[k]<g.min_slice){small[k]=true; nSmall+=1;}});
    var room=1-g.min_slice*nSmall;
    rawKeys.forEach(function(k){if(!small[k]) big+=raw[k];});
    rawKeys.forEach(function(k){fr[k]=small[k]?g.min_slice:raw[k]*room/big; frKeys.push(k);});
    function pt(rad,turn){var a=2*Math.PI*turn; return (g.center+rad*Math.sin(a)).toFixed(2)+','+(g.center-rad*Math.cos(a)).toFixed(2);}
    if(frKeys.length===1){
      var only=frKeys[0];
      body='<circle class="wm-seg wm-full" '+hover(only)+' cx="'+g.center+'" cy="'+g.center+'" r="'+((g.outer+g.inner)/2)+'" fill="none" stroke="'+colors[only]+'" stroke-width="'+(g.outer-g.inner)+'">'+tip(only)+'</circle>';
    } else {
      var turn=0;
      keys.forEach(function(k){
        if(!(k in fr)) return;
        var end=turn+fr[k], large=end-turn>0.5?1:0;
        body+='<path class="wm-seg" '+hover(k)+' d="M'+pt(g.outer,turn)+'A'+g.outer+','+g.outer+' 0 '+large+' 1 '+pt(g.outer,end)+'L'+pt(g.inner,end)+'A'+g.inner+','+g.inner+' 0 '+large+' 0 '+pt(g.inner,turn)+'Z" fill="'+colors[k]+'" stroke="'+g.surface+'" stroke-width="2" stroke-linejoin="round">'+tip(k)+'</path>';
        turn+=fr[k];
      });
    }
    return '<svg class="wm-donut" role="img" viewBox="0 0 '+g.size+' '+g.size+'" width="'+g.size+'" height="'+g.size+'" aria-label="'+esc(title)+'"><title>'+esc(title)+'</title><desc>'+esc(desc)+'</desc>'+body+
      '<text class="wm-c1" x="'+g.center+'" y="'+(g.center-2)+'" text-anchor="middle" font-size="26" font-weight="700" fill="#1f2430">'+esc(center)+'</text>'+
      '<text class="wm-c2" x="'+g.center+'" y="'+(g.center+16)+'" text-anchor="middle" font-size="12" fill="#4a5060">'+esc(unit)+'</text></svg>';
  }
  function chart(data,kind,values,included){
    var purpose=kind==='purpose', keys=purpose?data.purposes:data.types, labels=purpose?data.purposeLabels:data.typeLabels, total=0;
    keys.forEach(function(k){total+=values[k];});
    if(!included) return '<p class="wm-empty">'+data.noTypes+'</p>';
    if(total<=0) return '<p class="wm-empty">No '+(purpose?'changed lines':'commits')+' in the included file types.</p>';
    var shares=tenths(values,keys), title=purpose?'Purpose of the work by changed lines':'Commit type by commits';
    var words=keys.filter(function(k){return values[k];}).map(function(k){return labels[k]+' '+commas(values[k])+' ('+pct(shares[k])+')';}).join('; ');
    return donut(data.geometry,values,keys,purpose?data.purposeColors:data.typeColors,labels,title,title+': '+words+'.',purpose?compact(total):commas(total),purpose?'changed lines':'commits');
  }
  function keyRows(data,kind,now,recent){
    var purpose=kind==='purpose', keys=purpose?data.purposes:data.types, labels=purpose?data.purposeLabels:data.typeLabels;
    var colors=purpose?data.purposeColors:data.typeColors, values=purpose?now.lines:now.types, shares=tenths(values,keys);
    var rshares=recent?tenths(purpose?recent.lines:recent.types,keys):null;
    return keys.map(function(k){
      var cells=[commas(values[k]),pct(shares[k])];
      if(rshares) cells.push(pct(rshares[k]));
      if(purpose) cells.push(commas(now.commits[k]));
      var sw=values[k]?'<i class="wm-sw" style="background:'+colors[k]+'"></i>':'<i class="wm-sw wm-sw0" style="border-color:'+colors[k]+'"></i>';
      return (values[k]?'<tr>':'<tr class="wm-zero">')+'<td>'+sw+'</td><th scope=row>'+esc(labels[k])+'</th>'+
        cells.map(function(c){return '<td class="num">'+c+'</td>';}).join('')+'</tr>';
    }).join('');
  }
  function status(data,now,full,included,slots){
    if(!included) return data.noTypes;
    if(included===slots) return 'Counting all '+slots+' file types: '+commas(now.total_lines)+' changed lines in '+commas(now.total_files)+' file changes across '+commas(now.total_commits)+' commits.';
    return 'Counting '+included+' of '+slots+' file types: '+commas(now.total_lines)+' of '+commas(full.total_lines)+' changed lines, '+commas(now.total_files)+' of '+commas(full.total_files)+' file changes, '+commas(now.total_commits)+' of '+commas(full.total_commits)+' commits.';
  }
  function headline(data,now,included){
    if(!included||now.total_lines<=0) return 'By changed lines: nothing to show for the included file types.';
    var shares=tenths(now.lines,data.purposes);
    var top=data.purposes.filter(function(k){return now.lines[k];}).sort(function(a,b){return (now.lines[b]-now.lines[a])||(data.purposes.indexOf(a)-data.purposes.indexOf(b));}).slice(0,3);
    return 'By changed lines: '+top.map(function(k){return data.purposeLabels[k]+' '+pct(shares[k]);}).join(' · ');
  }
  function basisLine(data,now){
    return 'How each commit type was decided: '+data.bases.map(function(b){return commas(now.basis[b])+' '+data.basisWords[b];}).join(', ')+'.';
  }
  function view(data,included){
    var count=0,slots=data.fileTypes.length,every={};
    for(var i=0;i<slots;i++){every[i]=true; if(included[i]) count+=1;}
    var now=compute(data,included,'all'), recent=data.showRecent?compute(data,included,'recent'):null, full=compute(data,every,'all');
    return {count:count,slots:slots,now:now,
      purposeChart:chart(data,'purpose',now.lines,count), purposeKey:keyRows(data,'purpose',now,recent),
      typeChart:chart(data,'type',now.types,count), typeKey:keyRows(data,'type',now,recent),
      status:status(data,now,full,count,slots), headline:headline(data,now,count), basis:basisLine(data,now)};
  }
  return {compute:compute,tenths:tenths,compact:compact,view:view};
})();
(function(){
  if(typeof document==='undefined') return;
  var node=document.getElementById('codespyglass-work-mix-data'), section=document.getElementById('work-mix');
  if(!node||!section) return;
  var data=JSON.parse(node.textContent), filter=section.querySelector('.wm-filter');
  if(!filter) return;
  var boxes=Array.prototype.slice.call(filter.querySelectorAll('input[type=checkbox]'));
  function part(name){return section.querySelector('[data-wm="'+name+'"]');}
  function set(name,html,text){var el=part(name); if(!el) return; if(text) el.textContent=html; else el.innerHTML=html;}
  function update(){
    var included={}; boxes.forEach(function(b){if(b.checked) included[Number(b.value)]=true;});
    var v=CodespyglassWorkMix.view(data,included);
    set('purpose-chart',v.purposeChart); set('purpose-key',v.purposeKey);
    if(data.showTypes){set('type-chart',v.typeChart); set('type-key',v.typeKey);}
    set('status',v.status,true); set('headline',v.headline,true);
    set('basis',v.basis,true);
    set('count','('+v.count+' of '+v.slots+')',true);
  }
  filter.hidden=false;
  boxes.forEach(function(b){b.addEventListener('change',update);});
  filter.addEventListener('click',function(event){
    var action=event.target&&event.target.getAttribute&&event.target.getAttribute('data-wm-action');
    if(!action) return;
    boxes.forEach(function(b){
      var name=data.fileTypes[Number(b.value)].name;
      b.checked=action==='all'?true:action==='none'?false:data.preset.indexOf(name)<0;
    });
    update();
  });
})();
"""

ESTIMATE_SCRIPT = f'<script id="codespyglass-work-mix-controller">{ESTIMATE_JS}</script>'
