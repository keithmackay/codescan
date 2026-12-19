"""Report tables for the secret and cryptography review.

Rows only ever contain rule IDs, relative paths, line numbers, flags and short keyed
fingerprints; the review never stores matched values, so none can be rendered.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

MAX_REPORT_ROWS = 50
_CATEGORY_LABELS = {
    "weak": "Weak or deprecated",
    "quantum_vulnerable": "Quantum-vulnerable (plan migration)",
    "post_quantum": "Post-quantum or hybrid",
    "inventory": "Inventory only",
}
_SOURCE_LABELS = {"working_tree": "Working tree", "history": "Git history only"}

SECRETS_CRYPTO_STYLE = (
    ".sc-table td{font-size:.92rem}.sc-flag{display:inline-block;border-radius:999px;"
    "padding:.1rem .5rem;font-size:.78rem;font-weight:700;background:#e9edf1;color:#34485b}"
    ".sc-flag--live{background:#fde8e6;color:#8e2b24}.sc-flag--weak{background:#fff4dc;"
    "color:#8a4b08}"
)


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _rows(part: Mapping[str, Any], key: str = "findings") -> list[Mapping[str, Any]]:
    value = part.get(key)
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def _location(row: Mapping[str, Any]) -> str:
    line = row.get("line")
    return f"{row.get('path')}:{line}" if isinstance(line, int) else str(row.get("path"))


def _secret_remedy(row: Mapping[str, Any], remediation: Mapping[str, Any]) -> str:
    if row.get("live_looking") is not True:
        return str(remediation.get("placeholder", ""))
    return str(remediation.get("history" if row.get("source") == "history" else "live", ""))


def _secret_where(row: Mapping[str, Any]) -> str:
    label = _SOURCE_LABELS.get(str(row.get("source")), "Unknown")
    return f"{label} (commit {row.get('commit')})" if row.get("commit") else label


def _catalogue_text(catalogue: Mapping[str, Any]) -> str:
    applicable = catalogue.get("applicable_rule_count")
    rules = (
        f"{applicable} of {catalogue.get('rule_count')}"
        if applicable is not None
        else str(catalogue.get("rule_count"))
    )
    return (
        f"Rule catalogue {catalogue.get('id')} version {catalogue.get('version')} "
        f"(reviewed {catalogue.get('reviewed')}), {rules} rule(s) applied."
    )


def _secret_state(part: Mapping[str, Any]) -> list[str]:
    working = _mapping(part.get("working_tree"))
    history = _mapping(part.get("history"))
    skipped = int(working.get("files_skipped_size") or 0) + int(
        working.get("files_unreadable") or 0
    )
    lines = [
        f"Working tree: {working.get('status', 'unknown')}; "
        f"{working.get('files_scanned', 0)} text file(s) checked"
        + (f", {skipped} oversized or unreadable file(s) not checked" if skipped else "")
        + (
            f", {working.get('files_not_reached')} not reached before the time limit"
            if working.get("files_not_reached")
            else ""
        )
        + ".",
        f"Git history: {history.get('message', 'state unknown.')}",
        _catalogue_text(_mapping(part.get("catalogue"))),
    ]
    return lines


def render_secrets_crypto_html(
    review: Mapping[str, Any] | None,
    *,
    escape: Callable[[object], str],
    finding_href: Callable[[str], str],
) -> str:
    """HTML section; empty when the review was not requested."""
    if not isinstance(review, Mapping) or review.get("reason") == "Not requested for this scan.":
        return ""
    out = [
        '<section class="section" id="secrets-crypto" aria-labelledby="secrets-crypto-heading">',
        '<h2 id="secrets-crypto-heading">Secrets and cryptography</h2>',
        (
            '<p class="section-intro">A local, rule-based review of file contents, recent Git history '
            "and cryptographic choices. A match shows a pattern, not that a credential is live or an "
            "algorithm is exploitable. Secret values are never recorded in any report file.</p>"
        ),
    ]
    secrets = review.get("secrets")
    crypto = review.get("cryptography")
    if not isinstance(secrets, Mapping) or not isinstance(crypto, Mapping):
        out.append(
            f'<p class="notice">Review {escape(review.get("status", "unavailable"))}: '
            f"{escape(review.get('reason') or 'no result is available.')} "
            "This is not a 'none found' result.</p></section>"
        )
        return "".join(out)
    out.append(_secrets_html(secrets, escape, finding_href))
    out.append(_crypto_html(crypto, escape, finding_href))
    out.append("</section>")
    return "".join(out)


def _secrets_html(
    part: Mapping[str, Any], escape: Callable[[object], str], href: Callable[[str], str]
) -> str:
    rows = _rows(part)
    counts = _mapping(part.get("counts"))
    remediation = _mapping(part.get("remediation"))
    out = ['<h3 id="secrets-table-heading">Exposed secrets</h3>', "<ul>"]
    out.extend(f"<li>{escape(line)}</li>" for line in _secret_state(part))
    out.append("</ul>")
    if not rows:
        out.append(
            '<p class="muted">No secret candidate matched the rules in the checked scope. '
            "This covers the named formats only; read the history state above before treating "
            "it as clean.</p>"
        )
        return "".join(out)
    out.append(
        f"<p>{counts.get('total', len(rows))} candidate(s): {counts.get('live_looking', 0)} "
        f"live-looking, {counts.get('placeholder_or_test', 0)} marked test, example or "
        f"placeholder; {counts.get('confirmed_pattern', 0)} confirmed pattern, "
        f"{counts.get('heuristic', 0)} heuristic.</p>"
    )
    out.append(
        '<div class="table-wrap" role="group" aria-labelledby="secrets-table-heading" tabindex="0">'
        '<table class="sc-table"><thead><tr><th scope="col">Location</th><th scope="col">Rule</th>'
        '<th scope="col">Confidence</th><th scope="col">Assessment</th><th scope="col">Found in</th>'
        '<th scope="col">Fingerprint</th><th scope="col">What to do</th></tr></thead><tbody>'
    )
    for row in rows[:MAX_REPORT_ROWS]:
        live = row.get("live_looking") is True
        flag = (
            '<span class="sc-flag sc-flag--live">Live-looking</span>'
            if live
            else '<span class="sc-flag">Test, example or placeholder</span>'
        )
        out.append(
            f'<tr><td><a class="path" href="{escape(href(str(row.get("rule_id"))))}">'
            f"{escape(_location(row))}</a></td>"
            f"<td>{escape(row.get('title'))}<br><code>{escape(row.get('rule_id'))}</code></td>"
            f"<td>{escape(str(row.get('confidence', '')).replace('_', ' '))}</td>"
            f"<td>{flag}</td><td>{escape(_secret_where(row))}</td>"
            f"<td><code>{escape(row.get('fingerprint') or 'n/a')}</code></td>"
            f"<td>{escape(_secret_remedy(row, remediation))}</td></tr>"
        )
    out.append("</tbody></table></div>")
    hidden = len(rows) - MAX_REPORT_ROWS + int(part.get("findings_truncated") or 0)
    if hidden > 0:
        out.append(
            f'<p class="muted">{hidden} more row(s) are listed in results.json '
            "(secrets_crypto_review) and the complete evidence page.</p>"
        )
    out.append(_limitations_html(part, escape))
    return "".join(out)


def _crypto_html(
    part: Mapping[str, Any], escape: Callable[[object], str], href: Callable[[str], str]
) -> str:
    types = _rows(part, "file_types_present")
    if not types and not part.get("key_material_total"):
        # Only file types the project uses are reported; nothing applies here.
        return ""
    rows = [row for row in _rows(part) if row.get("category") in {"weak", "quantum_vulnerable"}]
    rules = _mapping(part.get("rules"))
    counts = _mapping(part.get("counts"))
    out = [
        '<h3 id="crypto-table-heading">Cryptography</h3>',
        "<ul>",
        "<li>"
        + escape(
            f"Checked {part.get('files_scanned', 0)} file(s): "
            + ", ".join(f"{row.get('label')} ({row.get('files')})" for row in types)
            + "."
        )
        + "</li>",
        f"<li>{escape(_catalogue_text(_mapping(part.get('catalogue'))))}</li>",
        "<li>"
        + escape(
            f"{counts.get('weak', 0)} weak or deprecated use(s) "
            f"({counts.get('weak_outside_tests', 0)} outside tests and examples) and "
            f"{counts.get('quantum_vulnerable', 0)} quantum-vulnerable use(s); "
            f"{counts.get('post_quantum', 0)} post-quantum reference(s)."
        )
        + "</li>",
        "</ul>",
    ]
    if rows:
        out.append(
            '<div class="table-wrap" role="group" aria-labelledby="crypto-table-heading" '
            'tabindex="0"><table class="sc-table"><thead><tr><th scope="col">Location</th>'
            '<th scope="col">Algorithm or setting</th><th scope="col">Category</th>'
            '<th scope="col">Severity</th><th scope="col">Suggested replacement</th></tr></thead><tbody>'
        )
        for row in rows[:MAX_REPORT_ROWS]:
            rule = _mapping(rules.get(str(row.get("rule_id"))))
            category = str(row.get("category"))
            flag_class = "sc-flag sc-flag--weak" if category == "weak" else "sc-flag"
            algorithm = str(row.get("algorithm"))
            if row.get("key_bits"):
                algorithm += f" ({row.get('key_bits')} bits)"
            if row.get("test_or_example") is True:
                algorithm += "; test or example path"
            out.append(
                f'<tr><td><a class="path" href="{escape(href(str(row.get("rule_id"))))}">'
                f"{escape(_location(row))}</a></td><td>{escape(algorithm)}</td>"
                f'<td><span class="{flag_class}">{escape(_CATEGORY_LABELS.get(category, category))}</span></td>'
                f"<td>{escape(row.get('severity'))}</td>"
                f"<td>{escape(rule.get('replacement', ''))}</td></tr>"
            )
        out.append("</tbody></table></div>")
        hidden = len(rows) - MAX_REPORT_ROWS + int(part.get("findings_truncated") or 0)
        if hidden > 0:
            out.append(
                f'<p class="muted">{hidden} more row(s) are listed in results.json '
                "(secrets_crypto_review).</p>"
            )
    else:
        out.append(
            '<p class="muted">No weak or quantum-vulnerable use matched the catalogue in the '
            "checked files.</p>"
        )
    inventory = _rows(part, "inventory")
    if inventory:
        out.append(
            "<details><summary>Cryptographic inventory (algorithms seen)</summary>"
            '<div class="table-wrap"><table><thead><tr><th scope="col">Algorithm</th>'
            '<th scope="col">Category</th><th scope="col">Files</th><th scope="col">Occurrences</th>'
            "</tr></thead><tbody>"
        )
        for row in inventory:
            category = str(row.get("category"))
            out.append(
                f"<tr><td>{escape(row.get('algorithm'))}</td>"
                f"<td>{escape(_CATEGORY_LABELS.get(category, category))}</td>"
                f"<td>{escape(row.get('files'))}</td><td>{escape(row.get('occurrences'))}</td></tr>"
            )
        out.append("</tbody></table></div></details>")
    related = _rows(part, "related_existing_findings")
    if related:
        out.append(
            "<p>Also reported by the source-security rules and rated under Risky source "
            "patterns, so not counted again here: "
            + ", ".join(
                f'<a href="{escape(href(str(row.get("finding_id"))))}">'
                f"{escape(row.get('finding_id'))}</a> ({escape(row.get('occurrences'))})"
                for row in related
            )
            + ".</p>"
        )
    options = _rows(part, "post_quantum_options")
    if options:
        out.append(
            "<p>Post-quantum options for the languages that use quantum-vulnerable keys:</p><ul>"
        )
        out.extend(
            f"<li><strong>{escape(row.get('label'))}:</strong> {escape(row.get('text'))}</li>"
            for row in options
        )
        out.append("</ul>")
    key_files = _rows(part, "key_material_files")
    if key_files:
        out.append(
            f"<details><summary>{escape(part.get('key_material_total', len(key_files)))} key or "
            "certificate file(s) by name</summary><ul>"
        )
        out.extend(
            f'<li><span class="path">{escape(row.get("path"))}</span> ({escape(row.get("kind"))})</li>'
            for row in key_files[:MAX_REPORT_ROWS]
        )
        out.append("</ul></details>")
    out.append(_limitations_html(part, escape))
    return "".join(out)


def _limitations_html(part: Mapping[str, Any], escape: Callable[[object], str]) -> str:
    items = [item for item in part.get("limitations", []) if isinstance(item, str)]
    if not items:
        return ""
    return (
        "<details><summary>Limitations</summary><ul>"
        + "".join(f"<li>{escape(item)}</li>" for item in items)
        + "</ul></details>"
    )


def render_secrets_crypto_markdown(
    review: Mapping[str, Any] | None,
    *,
    cell: Callable[[str], str],
    code: Callable[[str], str],
) -> list[str]:
    if not isinstance(review, Mapping) or review.get("reason") == "Not requested for this scan.":
        return []
    lines = ["", "## Secrets and cryptography", ""]
    secrets = review.get("secrets")
    crypto = review.get("cryptography")
    if not isinstance(secrets, Mapping) or not isinstance(crypto, Mapping):
        lines.append(
            cell(
                f"Review {review.get('status', 'unavailable')}: "
                f"{review.get('reason') or 'no result is available.'} This is not a 'none found' result."
            )
        )
        return lines
    lines.append(
        cell(
            "A local, rule-based review. A match shows a pattern, not that a credential is live "
            "or an algorithm is exploitable. Secret values are never recorded."
        )
    )
    lines.extend(["", "### Exposed secrets", ""])
    lines.extend(f"- {cell(item)}" for item in _secret_state(secrets))
    rows = _rows(secrets)
    remediation = _mapping(secrets.get("remediation"))
    lines.append("")
    if rows:
        lines.extend(
            [
                "| Location | Rule | Confidence | Assessment | Found in | Fingerprint | What to do |",
                "|---|---|---|---|---|---|---|",
            ]
        )
        for row in rows[:MAX_REPORT_ROWS]:
            lines.append(
                "| "
                + " | ".join(
                    [
                        code(_location(row)),
                        code(str(row.get("rule_id"))),
                        cell(str(row.get("confidence", "")).replace("_", " ")),
                        cell(
                            "Live-looking"
                            if row.get("live_looking") is True
                            else "Test, example or placeholder"
                        ),
                        cell(_secret_where(row)),
                        code(str(row.get("fingerprint") or "n/a")),
                        cell(_secret_remedy(row, remediation)),
                    ]
                )
                + " |"
            )
        hidden = len(rows) - MAX_REPORT_ROWS + int(secrets.get("findings_truncated") or 0)
        if hidden > 0:
            lines.extend(["", f"{hidden} more row(s) are listed in results.json."])
    else:
        lines.append(cell("No secret candidate matched the rules in the checked scope."))
    lines.extend(_crypto_markdown(crypto, cell, code))
    return lines


def _crypto_markdown(
    part: Mapping[str, Any], cell: Callable[[str], str], code: Callable[[str], str]
) -> list[str]:
    types = _rows(part, "file_types_present")
    if not types and not part.get("key_material_total"):
        return []
    rules = _mapping(part.get("rules"))
    lines = ["", "### Cryptography", ""]
    lines.append(
        "- "
        + cell(
            f"Checked {part.get('files_scanned', 0)} file(s): "
            + ", ".join(f"{row.get('label')} ({row.get('files')})" for row in types)
            + "."
        )
    )
    lines.append("- " + cell(_catalogue_text(_mapping(part.get("catalogue")))))
    rows: Sequence[Mapping[str, Any]] = [
        row for row in _rows(part) if row.get("category") in {"weak", "quantum_vulnerable"}
    ]
    lines.append("")
    if rows:
        lines.extend(
            [
                "| Location | Algorithm or setting | Category | Severity | Suggested replacement |",
                "|---|---|---|---|---|",
            ]
        )
        for row in rows[:MAX_REPORT_ROWS]:
            category = str(row.get("category"))
            algorithm = str(row.get("algorithm"))
            if row.get("key_bits"):
                algorithm += f" ({row.get('key_bits')} bits)"
            if row.get("test_or_example") is True:
                algorithm += "; test or example path"
            lines.append(
                f"| {code(_location(row))} | {cell(algorithm)} | "
                f"{cell(_CATEGORY_LABELS.get(category, category))} | {cell(str(row.get('severity')))} | "
                f"{cell(str(_mapping(rules.get(str(row.get('rule_id')))).get('replacement', '')))} |"
            )
        hidden = len(rows) - MAX_REPORT_ROWS + int(part.get("findings_truncated") or 0)
        if hidden > 0:
            lines.extend(["", f"{hidden} more row(s) are listed in results.json."])
    else:
        lines.append(cell("No weak or quantum-vulnerable use matched the catalogue."))
    related = _rows(part, "related_existing_findings")
    if related:
        lines.extend(
            [
                "",
                cell(
                    "Also reported by source-security rules (rated under Risky source patterns, "
                    "not counted again): "
                    + ", ".join(
                        f"{row.get('finding_id')} ({row.get('occurrences')})" for row in related
                    )
                    + "."
                ),
            ]
        )
    options = _rows(part, "post_quantum_options")
    if options:
        lines.extend(["", "Post-quantum options:", ""])
        lines.extend(
            f"- {cell(str(row.get('label')) + ': ' + str(row.get('text')))}" for row in options
        )
    return lines
