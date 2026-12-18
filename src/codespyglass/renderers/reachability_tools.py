"""Optional "tools that go further" section for the action plan and evidence pages."""

from __future__ import annotations

import html
from collections.abc import Sequence

from codespyglass.reachability_tools import (
    GROUPS,
    RelevantTool,
    ToolFlag,
    catalog_verified_on,
    display_language,
)

SECTION_ID = "tools-that-go-further"
REACHABILITY_STYLE = (
    ".tools pre{overflow:auto;background:#eef2f5;border:1px solid #cbd5df;"
    "border-radius:6px;padding:12px}.tools table{font-size:.92rem}.tools details{margin:8px 0}"
    ".tools .tag{margin:2px 6px 2px 0}.tools td ul{margin:.3em 0;padding-left:1.2em}"
)
_CAUTION_FLAGS = {"experimental", "research-tool", "unmaintained-since"}
_COMMERCIAL_NOTE = (
    "These are commercial or hosted services. Using them sends project data to a third party; "
    "check each vendor's data handling first. Facts below are per the vendor's documentation."
)


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)


def _link(label: str, url: str | None) -> str:
    if not url:
        return _e(label)
    return f'<a rel="noopener noreferrer" target="_blank" href="{_e(url)}">{_e(label)}</a>'


def _flag(flag: ToolFlag) -> str:
    if flag.flag == "reachability":
        tone = "none"
    elif flag.flag in _CAUTION_FLAGS:
        tone = "next"
    else:
        tone = ""
    return f'<span class="tag {tone}">{_link(flag.label, flag.source_url)}</span>'


def _details(item: RelevantTool) -> str:
    tool = item.tool
    notes = [
        f"{display_language(language)}: {text}"
        for language, texts in tool.language_notes
        if language in item.language_ids
        for text in texts
    ]
    parts = [
        "<ul>" + "".join(f"<li>{_e(text)}</li>" for text in (*tool.involves, *notes)) + "</ul>"
    ]
    if tool.commands:
        parts.append(
            "<p>Commands from its documentation:</p>"
            f"<pre><code>{_e(chr(10).join(tool.commands))}</code></pre>"
        )
    links = " · ".join(
        link
        for link in (
            _link("Source", tool.source_url) if tool.source_url else "",
            _link("Privacy statement", tool.privacy_url) if tool.privacy_url else "",
        )
        if link
    )
    if links:
        parts.append(f"<p>{links}</p>")
    parts.append(f'<p class="note">Checked {_e(tool.checked_on)}.</p>')
    return "<details><summary>What running it involves</summary>" + "".join(parts) + "</details>"


def _row(item: RelevantTool) -> str:
    tool = item.tool
    adds = "<ul>" + "".join(f"<li>{_e(text)}</li>" for text in tool.adds) + "</ul>"
    return (
        f'<tr id="tool-{_e(tool.id)}"><td><strong>{_link(tool.name, tool.docs_url)}</strong>'
        f"{adds}{_details(item)}</td>"
        f"<td>{_e(', '.join(item.covers))}</td>"
        f"<td>{_link(tool.license, tool.license_url)}</td>"
        f"<td>{''.join(_flag(flag) for flag in tool.flags)}</td></tr>"
    )


def _group(name: str, items: Sequence[RelevantTool], *, opened: bool) -> str:
    note = f'<p class="note">{_e(_COMMERCIAL_NOTE)}</p>' if name == "commercial" else ""
    return (
        f'<details class="tool-group" data-group="{_e(name)}"{" open" if opened else ""}>'
        f"<summary><h3>{_e(GROUPS[name])} ({len(items)})</h3></summary>{note}"
        '<div class="table"><table><thead><tr><th scope="col">Tool</th>'
        '<th scope="col">Covers here</th><th scope="col">Licence</th>'
        '<th scope="col">Caveats</th></tr></thead><tbody>'
        + "".join(_row(item) for item in items)
        + "</tbody></table></div></details>"
    )


def render_reachability_section(tools: Sequence[RelevantTool]) -> str:
    """Render the relevant entries; no entries means no section and no heading."""
    if not tools:
        return ""
    checked = catalog_verified_on()
    when = f"on {_e(checked)} " if checked else ""
    out = [
        f'<section class="tools" id="{SECTION_ID}"><h2>Tools that go further</h2>',
        (
            "<p>CodeSpyglass lists advisories that match the exact package versions it found. It does "
            "not determine whether your code calls the vulnerable code, so a match is not proof "
            "of exposure. The tools below apply to the languages in this project; you can run "
            "them yourself.</p>"
        ),
        (
            '<p class="note"><strong>Not evaluated by CodeSpyglass — your mileage may vary.</strong> '
            "CodeSpyglass has not run any of these tools, and listing one is not a recommendation. "
            f"Details were checked {when}against each tool's own documentation and can go out of "
            "date. Tools that build or load your project are not run by CodeSpyglass, which never "
            "runs project code or build tools.</p>"
        ),
    ]
    first = True
    for name in GROUPS:
        members = [item for item in tools if item.tool.group == name]
        if members:
            out.append(_group(name, members, opened=first))
            first = False
    out.append("</section>")
    return "".join(out)


def render_reachability_pointer(tools: Sequence[RelevantTool], *, remediation: bool) -> str:
    """One short line for the advisory list; empty when nothing useful applies."""
    if not tools:
        return ""
    if remediation:
        return (
            "<p>A match is not proof the vulnerable code is called. Tools that check this for "
            f'your languages are listed in the <a href="remediation.html#{SECTION_ID}">action '
            "plan</a>.</p>"
        )
    top = [item.tool.name for item in tools if item.tool.group == "reachability"]
    if not top:
        return ""
    return (
        "<p>A match is not proof the vulnerable code is called. Open-source tools that check "
        f"this for your languages: {_e(', '.join(top))}.</p>"
    )
