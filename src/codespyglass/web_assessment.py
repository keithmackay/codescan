"""Independent public website assessment; repository ratings are not reused."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from codespyglass.report_links import SiblingReportLink
from codespyglass.run_contact import RunContact, run_contact_to_dict
from codespyglass.web_runtime import WebRuntimeError, run_browser_tools
from codespyglass.web_targets import PublicWebProxy, normalize_public_url, resolve_public_target
from codespyglass.web_why import finding_detail_statement, strip_evidence

LABELS = {
    "lighthouse": "Local Lighthouse",
    "axe": "axe-core accessibility",
    "pagespeed": "Google PageSpeed Insights",
}
COMMON_LIMITATIONS = [
    "One unauthenticated public page and device profile; results can vary between runs.",
    "Automated checks cannot establish accessibility conformance or whether people can complete their tasks. Human review remains necessary.",
    "Local Lighthouse and hosted PageSpeed are separate lab measurements. Scores are never averaged or counted twice.",
]


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _failed(tool: str, reason: str) -> dict[str, Any]:
    return {
        "tool_id": tool,
        "label": LABELS[tool],
        "status": "unavailable",
        "reason": reason,
        "scores": {},
        "metrics": {},
        "findings": [],
        "manual_checks": [],
        "coverage": {},
        "limitations": [],
    }


def assess_website(
    url: str,
    tools: list[str],
    *,
    device: str = "mobile",
    contact: RunContact | None = None,
    pagespeed_key: str | None = None,
    browser: Path | None = None,
    finding_detail: bool = False,
) -> dict[str, Any]:
    if type(finding_detail) is not bool:
        raise ValueError("finding_detail must be true or false.")
    if not tools or any(tool not in LABELS for tool in tools) or len(set(tools)) != len(tools):
        raise ValueError("Choose lighthouse, axe and/or pagespeed once each.")
    if device not in {"mobile", "desktop"}:
        raise ValueError("Choose mobile or desktop.")
    url = normalize_public_url(url)
    resolve_public_target(url)
    started = _now()
    runs: list[dict[str, Any]] = []
    local = [tool for tool in tools if tool != "pagespeed"]
    if local:
        try:
            with PublicWebProxy() as proxy:
                raw = run_browser_tools(
                    url,
                    local,
                    device,
                    proxy.url,
                    browser=browser,
                    finding_detail=finding_detail,
                )
                statistics = proxy.stats()
            for tool in local:
                item = next(
                    (
                        row
                        for row in raw["tools"]
                        if isinstance(row, dict) and row.get("id") == tool
                    ),
                    None,
                )
                if item is None:
                    runs.append(_failed(tool, "The selected tool returned no result."))
                    continue
                row = dict(item)
                row.pop("id", None)
                row.pop("finding_detail", None)
                if not finding_detail:
                    strip_evidence(row)
                row.update(
                    tool_id=tool,
                    label=LABELS[tool],
                    mode="local_lab",
                    environment={"device": device, "browser": row.pop("browser", {})},
                )
                row["coverage"] = {**row.get("coverage", {}), "public_proxy": statistics}
                row["limitations"] = [*row.get("limitations", []), *raw.get("limitations", [])]
                if statistics.get("blocked") or statistics.get("deadline_reached"):
                    if row.get("status") == "completed":
                        row["status"] = "partial"
                    row["limitations"].append(
                        "The public-target proxy blocked or limited traffic during this run. Missing resources can change measurements."
                    )
                runs.append(row)
        except (WebRuntimeError, OSError) as exc:
            reason = (
                str(exc) if isinstance(exc, WebRuntimeError) else "Website runtime is unavailable."
            )
            runs.extend(_failed(tool, reason) for tool in local)
    if "pagespeed" in tools:
        from codespyglass.web_pagespeed import run_pagespeed

        row = run_pagespeed(url, device=device, api_key=pagespeed_key)
        row = dict(row)
        row.pop("id", None)
        row.update(tool_id="pagespeed", label=LABELS["pagespeed"])
        runs.append(row)
    completed = sum(row.get("status") == "completed" for row in runs)
    usable = any(row.get("status") in {"completed", "partial"} for row in runs)
    return {
        "schema_version": "1.0",
        "target": {"url": url},
        "started_at": started,
        "finished_at": _now(),
        "run_contact": run_contact_to_dict(contact),
        "status": "completed" if completed == len(runs) else "partial" if usable else "unavailable",
        "device": device,
        "finding_detail": finding_detail_statement(finding_detail),
        "runs": runs,
        "limitations": COMMON_LIMITATIONS,
    }


def write_website_report(
    payload: dict[str, Any],
    output: Path,
    sibling_links: Sequence[SiblingReportLink] = (),
) -> Path:
    from codespyglass.renderers.website import render_website_report
    from codespyglass.renderers.website_markdown import render_website_markdown

    output = output.expanduser().absolute()
    if output.is_symlink():
        raise ValueError("Output directory must not be a symbolic link.")
    output.mkdir(parents=True, exist_ok=True)
    artifacts = {
        "results.json": json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        "report.html": render_website_report(payload, sibling_links),
        "report.md": render_website_markdown(payload),
    }
    for name in artifacts:
        destination = output / name
        if destination.is_symlink() or destination.exists() and not destination.is_file():
            raise ValueError("Report destinations must be regular files.")
    for name, content in artifacts.items():
        descriptor, temporary = tempfile.mkstemp(prefix=".codespyglass-web-", dir=output)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(content)
            os.replace(temporary, output / name)
        finally:
            Path(temporary).unlink(missing_ok=True)
    return output / "report.html"
