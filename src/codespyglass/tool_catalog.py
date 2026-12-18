"""Read and present optional analyzer bundle metadata without executing tools."""

from __future__ import annotations

import json
import re
from importlib.resources import files as package_files
from pathlib import Path
from typing import Any

_MAX_CATALOG_BYTES = 5_000_000
_TOOL_ID = re.compile(r"^[a-z][a-z0-9-]{1,47}$")
_PINNED_IMAGE = re.compile(r"^[^\s@]+@sha256:[a-f0-9]{64}$")


class ToolCatalogError(ValueError):
    """Raised when an analyzer catalog cannot be read or summarized."""


def _read_catalog(path: Path | None) -> dict[str, Any]:
    try:
        if path is None:
            source = package_files("codespyglass").joinpath("data", "diligence-proposal.json")
            content = source.read_bytes()
        else:
            with path.open("rb") as stream:
                content = stream.read(_MAX_CATALOG_BYTES + 1)
        if len(content) > _MAX_CATALOG_BYTES:
            raise ToolCatalogError("analyzer catalog exceeds the 5 MB size limit")
        catalog = json.loads(content.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ToolCatalogError("unable to read analyzer catalog") from exc

    if not isinstance(catalog, dict):
        raise ToolCatalogError("analyzer catalog must be a JSON object")
    if catalog.get("schema_version") != "1.0":
        raise ToolCatalogError("analyzer catalog schema_version must be '1.0'")
    if (
        not isinstance(catalog.get("bundle_id"), str)
        or not re.fullmatch(r"[a-z][a-z0-9-]{1,47}", catalog["bundle_id"])
        or not isinstance(catalog.get("status"), str)
        or catalog.get("status") not in {"proposal", "ready", "deprecated"}
    ):
        raise ToolCatalogError("analyzer catalog is missing bundle identity or status")
    tools = catalog.get("tools")
    if (
        not isinstance(tools, list)
        or not tools
        or len(tools) > 1000
        or any(not isinstance(tool, dict) for tool in tools)
    ):
        raise ToolCatalogError("analyzer catalog tools must be an array of objects")
    for tool in tools:
        if (
            not isinstance(tool.get("tool_id"), str)
            or not _TOOL_ID.fullmatch(tool["tool_id"])
            or not isinstance(tool.get("status"), str)
            or tool.get("status") not in {"candidate", "approved", "disabled", "deprecated"}
            or not isinstance(tool.get("purpose"), str)
        ):
            raise ToolCatalogError("each catalog tool must include string ID, status, and purpose")
    if catalog["status"] == "ready":
        policy = catalog.get("network_policy")
        if (
            not isinstance(policy, dict)
            or policy.get("scan_default") != "disabled"
            or policy.get("prepare_default") != "registry-only"
        ):
            raise ToolCatalogError(
                "ready catalogs must declare scanning network disabled by default"
            )
        for tool in tools:
            license_review = tool.get("license_review")
            image = tool.get("image")
            if (
                tool["status"] != "approved"
                or not isinstance(tool.get("version"), str)
                or not isinstance(license_review, dict)
                or license_review.get("review_status") != "approved"
                or not isinstance(image, dict)
                or not isinstance(image.get("reference"), str)
                or not _PINNED_IMAGE.fullmatch(image["reference"])
            ):
                raise ToolCatalogError(
                    "ready catalogs require approved tools with reviewed licenses "
                    "and digest-pinned images"
                )
    return catalog


def _clean_text(value: Any, *, limit: int = 1000) -> str:
    if not isinstance(value, str):
        return ""
    return "".join(character for character in value if character.isprintable())[:limit]


def _clean_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [_clean_text(item, limit=512) for item in value[:100] if isinstance(item, str)]


def create_tool_list(catalog_path: Path | None = None) -> dict[str, Any]:
    """Return display-safe bundle metadata; this never authorizes execution."""
    catalog = _read_catalog(catalog_path)
    tools: list[dict[str, Any]] = []
    for tool in catalog["tools"]:
        license_review = tool.get("license_review")
        applicability = tool.get("applicability")
        image = tool.get("image")
        tools.append(
            {
                "tool_id": tool["tool_id"],
                "status": tool["status"],
                "purpose": _clean_text(tool["purpose"]),
                "version": (
                    _clean_text(tool["version"]) if isinstance(tool.get("version"), str) else None
                ),
                "image_digest_pinned": bool(
                    isinstance(image, dict)
                    and isinstance(image.get("reference"), str)
                    and _PINNED_IMAGE.fullmatch(image["reference"])
                ),
                "license_review_status": (
                    _clean_text(license_review.get("review_status"))
                    if isinstance(license_review, dict)
                    else "not-reviewed"
                ),
                "applicability": {
                    key: _clean_list(applicability.get(key))
                    for key in ("trigger_paths", "languages", "assets")
                }
                if isinstance(applicability, dict)
                else {},
            }
        )
    return {
        "schema_version": "1.0",
        "execution_available": False,
        "execution_note": (
            "Catalog listing only; analyzer preparation and execution are not implemented."
        ),
        "bundles": [
            {
                "bundle_id": catalog["bundle_id"],
                "status": catalog["status"],
                "description": _clean_text(catalog.get("description", "")),
                "platforms": _clean_list(catalog.get("platforms", [])),
                "tools": tools,
            }
        ],
    }


def render_tool_list_text(result: dict[str, Any]) -> str:
    """Render the catalog for a human without suggesting that tools can run."""
    lines = [
        "Optional analyzer catalogs (listing only; execution is not implemented).",
        "",
    ]
    for bundle in result["bundles"]:
        lines.append(f"Bundle {bundle['bundle_id']} [{bundle['status']}]: {bundle['description']}")
        platforms = bundle.get("platforms", [])
        if platforms:
            lines.append(f"  Platforms declared: {', '.join(platforms)}")
        for tool in bundle["tools"]:
            version = tool.get("version") or "unversioned"
            digest = "digest pinned" if tool["image_digest_pinned"] else "not digest pinned"
            lines.append(
                f"  - {tool['tool_id']} [{tool['status']}; {version}; {digest}; "
                f"license review: {tool['license_review_status']}]"
            )
            lines.append(f"    {tool['purpose']}")
    lines.extend(
        [
            "",
            (
                "Declared approval status does not enable execution. "
                "No tools were checked, installed, or run."
            ),
        ]
    )
    return "\n".join(lines)
