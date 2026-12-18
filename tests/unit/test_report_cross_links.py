"""Repository and website reports link to each other only when both exist on disk."""

from __future__ import annotations

import hashlib
import json
import shutil
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

import pytest
from test_assessment_runner import _plan, _repository_payload, backend  # noqa: F401  (shared composed-run fakes)

from codespyglass import assessment_runner as runner
from codespyglass.assessment_models import WebsiteTarget
from codespyglass.renderers.report_header import render_report_header
from codespyglass.renderers.website import render_website_report
from codespyglass.report_links import SiblingReportLink, render_sibling_links
from codespyglass.scan import write_scan as real_write_scan
from codespyglass.web_assessment import write_website_report


class _Nav(HTMLParser):
    """Collect (text, href, aria-current) from the first-screen header navigation."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str, str | None]] = []
        self._in_nav = False
        self._href: str | None = None
        self._current: str | None = None
        self._text = ""

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "nav" and (values.get("class") or "").startswith("report-header-pages"):
            self._in_nav = True
        elif tag == "a" and self._in_nav and values.get("href") is not None:
            self._href, self._current, self._text = values["href"], values.get("aria-current"), ""

    def handle_data(self, data):
        if self._href is not None:
            self._text += data

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._text, self._href, self._current))
            self._href = None
        elif tag == "nav":
            self._in_nav = False


def _nav(path: Path) -> list[tuple[str, str, str | None]]:
    parser = _Nav()
    parser.feed(path.read_text(encoding="utf-8"))
    return parser.links


def _resolved(page: Path, href: str) -> Path:
    return (page.parent / unquote(href)).resolve()


def _sibling_targets(page: Path) -> list[tuple[str, Path]]:
    """Resolved targets of header links that are not in-page, download or self links."""
    return [
        (text, _resolved(page, href))
        for text, href, _ in _nav(page)
        if "/" in href and not href.startswith("#")
    ]


@pytest.fixture
def real_scan(monkeypatch, backend):  # noqa: F811
    def scan(root, output, **kwargs):
        backend.calls.append(("scan", {"root": root, "output": output, **kwargs}))
        kwargs["vulnerability_mode"] = "offline"
        real_write_scan(root, output, **kwargs)

    monkeypatch.setattr(runner, "write_scan", scan)
    return backend


def _two_sites(plan):
    sites = (
        WebsiteTarget("main-site", "https://example.com/", ("mobile", "desktop"), ("lighthouse",)),
        WebsiteTarget("docs-site", "https://docs.example.org/", ("mobile",), ("lighthouse",)),
    )
    return plan.__class__(
        **{
            **plan.__dict__,
            "profile": plan.profile.__class__(**{**plan.profile.__dict__, "websites": sites}),
        }
    )


def test_default_renderers_have_no_sibling_links():
    header = render_report_header("Project", "Date", "Title")
    assert header.endswith(
        '<nav class="report-header-pages" aria-label="Report pages">'
        '<a href="report.html" aria-current="page">Assessment</a>'
        '<a href="evidence.html">Complete evidence</a></nav></div></header>'
    )
    assert render_report_header("Project", "Date", "Title", None, "report", ()) == header
    payload = {"target": {"url": "https://example.com/"}, "runs": [], "status": "unavailable"}
    assert render_website_report(payload) == render_website_report(payload, ())
    assert "../" not in render_website_report(payload)


@pytest.mark.parametrize(
    "href",
    [
        "https://evil.example/report.html",
        "javascript:alert(1).html",
        "/etc/report.html",
        "C:/report.html",
        "..\\x\\report.html",
        "report.html#frag",
        "report.html?x=1",
        "report.txt",
        "a\nb.html",
        "",
    ],
)
def test_links_reject_absolute_or_unsafe_targets(href):
    with pytest.raises(ValueError):
        SiblingReportLink("website", "Label", href)


def test_hostile_labels_are_escaped_everywhere():
    hostile = '<img src=x onerror=alert(1)>"&\x07'
    link = SiblingReportLink("website", hostile, "../w/a b/report.html")
    for markup in (
        render_sibling_links([link]),
        render_report_header("p", "d", "t", None, "report", [link]),
        render_website_report({"target": {"url": "https://example.com/"}, "runs": []}, [link]),
    ):
        assert "<img" not in markup and 'onerror=alert(1)>"' not in markup
        assert "&lt;img src=x onerror=alert(1)&gt;&quot;&amp;" in markup
        assert 'href="../w/a%20b/report.html"' in markup


def test_both_stages_link_in_each_direction_and_survive_moving(tmp_path, real_scan):
    plan = _two_sites(_plan(tmp_path, tools=("lighthouse",), devices=("mobile",)))
    runner.run_composed_assessment(plan)
    out = plan.output
    code_report, code_evidence = out / "code/report.html", out / "code/evidence.html"
    expected = {
        "Website report: example.com (mobile)": out / "websites/main-site/mobile/report.html",
        "Website report: example.com (desktop)": out / "websites/main-site/desktop/report.html",
        "Website report: docs.example.org (mobile)": out / "websites/docs-site/mobile/report.html",
    }
    for page in (code_report, code_evidence):
        found = {t: target for t, target in _sibling_targets(page) if t.startswith("Website")}
        assert found == {k: v.resolve() for k, v in expected.items()}
        assert all(target.is_file() for target in found.values())
    assert [c for _, _, c in _nav(code_report) if c] == ["page"]
    assert [t for t, _, c in _nav(code_evidence) if c] == ["Complete evidence"]
    for path in expected.values():
        found = {t.removesuffix(" (partial)"): v for t, v in _sibling_targets(path)}
        assert found == {
            "Repository assessment": code_report.resolve(),
            "Repository evidence": code_evidence.resolve(),
        }
    # Whole-folder moves keep every link working.
    moved = tmp_path / "moved copy"
    shutil.copytree(out, moved)
    for page in moved.rglob("report.html"):
        if "generations" in page.parts:
            continue
        for _, target in _sibling_targets(page):
            assert target.is_file() and moved.resolve() in target.parents
    # No absolute local path, run id or scheme appears in any added link.
    for page in (code_report, code_evidence, *expected.values()):
        for _, href, _ in _nav(page):
            assert not href.startswith("/") and ":" not in href and plan.run_id not in href
    # Publication verified every digest; recompute them from disk anyway.
    manifest = json.loads((out / "assessment.json").read_text())
    for item in [manifest["repository"], *manifest["websites"]]:
        artifacts = item["artifacts"]
        assert (
            hashlib.sha256((out / artifacts["report_html"]).read_bytes()).hexdigest()
            == artifacts["report_sha256"]
        )


def test_repository_only_run_has_no_website_links(tmp_path, real_scan):
    plan = _plan(tmp_path, sections=("composition",), saved_site=False)
    runner.run_composed_assessment(plan)
    for name in ("report.html", "evidence.html"):
        assert not [link for link in _sibling_targets(plan.output / "code" / name)]
    assert "websites/" not in (plan.output / "code/report.html").read_text()


def test_website_only_run_has_no_repository_links(tmp_path, real_scan):
    plan = _plan(tmp_path, sections=("website",), tools=("lighthouse",))
    runner.run_composed_assessment(plan)
    page = plan.output / "websites/public-site/mobile/report.html"
    assert _sibling_targets(page) == [] and "code/" not in page.read_text()


def test_failed_website_keeps_the_repository_link_valid(tmp_path, real_scan):
    real_scan.website_error = True
    plan = _plan(tmp_path, tools=("lighthouse",))
    runner.run_composed_assessment(plan)
    targets = dict(_sibling_targets(plan.output / "code/report.html"))
    stub = targets["Website report: example.com (mobile)"]
    assert stub.is_file() and "No results were produced" in stub.read_text()
    labels = {t.removesuffix(" (partial)") for t, _ in _sibling_targets(stub)}
    assert labels == {"Repository assessment", "Repository evidence"}
    manifest = json.loads((plan.output / "assessment.json").read_text())
    assert manifest["websites"] == [] and manifest["unavailable"][0]["kind"] == "website"
    assert not any(
        stub.samefile(plan.output / a["artifacts"]["report_html"]) for a in manifest["websites"]
    )


def test_failed_repository_leaves_website_without_dead_link(tmp_path, backend, monkeypatch):  # noqa: F811
    backend.scan_error = True
    plan = _plan(tmp_path, tools=("lighthouse",))
    runner.run_composed_assessment(plan)
    assert _sibling_targets(plan.output / "websites/public-site/mobile/report.html") == []


def test_partial_repository_is_linked_with_its_state(tmp_path, real_scan, monkeypatch):
    real_scan.collection_partial = True
    plan = _plan(tmp_path, tools=("lighthouse",))
    plan = plan.__class__(
        **{
            **plan.__dict__,
            "profile": plan.profile.__class__(**{**plan.profile.__dict__, "report_layout": "both"}),
        }
    )
    monkeypatch.setattr(
        runner, "write_scan", lambda root, output, **kw: _fake_both(real_scan, root, output, **kw)
    )
    runner.run_composed_assessment(plan)
    texts = [
        t for t, _ in _sibling_targets(plan.output / "websites/public-site/mobile/report.html")
    ]
    assert texts == ["Repository assessment (partial)", "Repository evidence (partial)"]


def _fake_both(state, root, output, **kwargs):
    """Delegate to the shared composed-run fake scan (writes a partial collection)."""
    kwargs.pop("sibling_links", None)
    state.calls.append(("scan", {"root": root, "output": output, **kwargs}))
    child = output / "subprojects" / "app"
    child.mkdir(parents=True)
    (child / "results.json").write_text(json.dumps(_repository_payload(root, kwargs)))
    (child / "report.html").write_text("<!doctype html><title>Application</title>")
    (output / "collection.json").write_text(
        json.dumps(
            {
                "artifact_type": "codespyglass.collection",
                "collection_contract_version": "1.0",
                "root_label": root.name,
                "report_layout": "both",
                "activity_view": "aggregate",
                "started_at": "2025-01-02T03:00:00+00:00",
                "finished_at": "2025-01-02T03:01:00+00:00",
                "status": "completed",
                "analysis_coverage": "partial",
                "composition": {"files": 1, "loc": 1},
                "reports": [],
                "failed_projects": [],
                "limitations": [],
            }
        )
    )
    (output / "results.json").write_text(json.dumps(_repository_payload(root, kwargs)))
    (output / "report.html").write_text("<!doctype html><title>Repository</title>")


def test_standalone_website_report_has_no_sibling_links(tmp_path):
    payload = {"target": {"url": "https://example.com/"}, "runs": [], "status": "unavailable"}
    report = write_website_report(payload, tmp_path / "out")
    assert _sibling_targets(report) == []
