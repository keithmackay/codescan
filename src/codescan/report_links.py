"""Typed, relative-only links between sibling reports of one guided assessment.

Renderers stay pure: the component that knows the on-disk layout (the composed
runner) builds these records and passes them in. Nothing here touches the
filesystem, and nothing absolute or scheme-qualified can be represented.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from html import escape
from typing import Literal
from urllib.parse import quote

LinkKind = Literal["repository", "evidence", "collection", "website"]
_KINDS = ("repository", "evidence", "collection", "website")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


@dataclass(frozen=True)
class SiblingReportLink:
    """One link to a sibling report: accessible label, relative href, kind."""

    kind: LinkKind
    label: str
    href: str
    state: Literal["partial"] | None = None

    def __post_init__(self) -> None:
        if (
            self.kind not in _KINDS
            or not isinstance(self.label, str)
            or not self.label.strip()
            or len(self.label) > 300
            or not isinstance(self.href, str)
            or not self.href
            or len(self.href) > 1000
            or _CONTROL.search(self.href)
            or self.href.startswith(("/", "\\", "#", "?"))
            or "\\" in self.href
            or ":" in self.href
            or "?" in self.href
            or "#" in self.href
            or not self.href.endswith(".html")
            or self.state not in {None, "partial"}
        ):
            raise ValueError("Sibling report links require a safe relative HTML path.")


def render_sibling_links(links: Sequence[SiblingReportLink]) -> str:
    """Return escaped anchors; empty input renders nothing."""
    parts = []
    for link in links:
        text = _CONTROL.sub("�", link.label) + (" (partial)" if link.state else "")
        parts.append(
            '<a href="'
            + escape(quote(link.href, safe="/"), quote=True)
            + '">'
            + escape(text, quote=True)
            + "</a>"
        )
    return "".join(parts)
