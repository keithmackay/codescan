"""The tools section shows only entries relevant to the scanned languages, with sourced caveats."""

import copy
import html.parser
import json
import re
from importlib import resources

import pytest

from codespyglass.reachability_tools import (
    GROUPS,
    MIN_LANGUAGE_SHARE_PERCENT,
    load_reachability_catalog,
    normalize_ecosystem,
    parse_reachability_catalog,
    relevant_reachability_tools,
    scan_signals,
)
from codespyglass.remediation import apply_remediation_review, build_remediation_plan
from codespyglass.renderers.reachability_tools import (
    render_reachability_pointer,
    render_reachability_section,
)
from codespyglass.renderers.remediation import render_remediation_report
from codespyglass.renderers.vulnerability_evidence import render_vulnerability_evidence


def _raw():
    text = resources.files("codespyglass").joinpath("data/reachability-tools-v1.json").read_text()
    return json.loads(text)


_DEFAULT_MANIFEST = {
    "crates.io": "Cargo.lock",
    "npm": "package-lock.json",
    "pypi": "requirements.txt",
    "nuget": "App.csproj",
    "rubygems": "Gemfile.lock",
    "composer": "composer.lock",
    "go": "go.mod",
    "maven": "pom.xml",
}


def _scan(*, languages=(), ecosystems=(), vulnerability_ecosystems=(), padding=0):
    """languages: names or (name, loc, category); ecosystems: names or (name, manifest path)."""
    files = []
    for index, item in enumerate(languages):
        name, loc, category = (item, 100, "source_code") if isinstance(item, str) else item
        files.append({"path": f"f{index}", "language": name, "loc": loc, "file_category": category})
    if padding:
        files.append({"path": "docs.md", "language": "unknown", "loc": padding})
    files.append({"path": "x.bin", "language": "Go", "is_binary": True, "loc": 999})
    dependencies = []
    for item in ecosystems:
        name, path = (
            (item, _DEFAULT_MANIFEST.get(item.casefold(), "m.lock"))
            if isinstance(item, str)
            else item
        )
        dependencies.append(
            {
                "ecosystem": name,
                "name": "n",
                "version": "1",
                "source_path": path,
                "source_paths": [path],
            }
        )
    return {
        "files": files,
        "dependencies": dependencies,
        "vulnerabilities": [{"ecosystem": e, "package": "n"} for e in vulnerability_ecosystems],
    }


def _ids(results):
    return [item.tool.id for item in relevant_reachability_tools(results)]


def _plan():
    plan = build_remediation_plan(
        {
            "scan_id": "s",
            "root_label": "Example",
            "finished_at": "2026-12-18T00:00:00Z",
            "vulnerabilities": [
                {"advisory_id": "A", "package": "p", "version": "1", "severity": "CRITICAL"}
            ],
        }
    )
    assert plan is not None
    return plan


def _page(**kwargs):
    return render_reachability_section(relevant_reachability_tools(_scan(**kwargs)))


def test_go_project_shows_govulncheck_first_with_licence_links_and_verbatim_commands():
    items = relevant_reachability_tools(_scan(languages=["Go"], ecosystems=["go"]))
    assert items[0].tool.id == "govulncheck" and items[0].tool.group == "reachability"
    assert items[0].tool.license == "BSD-3-Clause"
    page = render_reachability_section(items)
    assert "Tools that go further" in page
    assert "go install golang.org/x/vuln/cmd/govulncheck@latest\ngovulncheck ./..." in page
    for tool in (items[0].tool,):
        for url in (tool.docs_url, tool.source_url, tool.license_url, tool.privacy_url):
            assert f'rel="noopener noreferrer" target="_blank" href="{url}"' in page
    assert "Not evaluated by CodeSpyglass — your mileage may vary." in page
    assert page.count("Not evaluated by CodeSpyglass") == 1


def test_project_without_go_never_mentions_go_or_govulncheck():
    page = _page(languages=["TypeScript", "C#", "Python"], ecosystems=["npm", "nuget", "pypi"])
    assert "govulncheck" not in page.casefold()
    assert not re.search(r"\bGo\b", page.replace("Go to", ""))


def test_flags_render_as_plain_labels_with_dates_and_sources():
    page = _page(languages=["Java"], ecosystems=["maven"])
    assert "unmaintained since 2023-12" in page
    assert "last commit; last release 2022-09" in page
    page = _page(languages=["Rust"], ecosystems=["crates.io"])
    assert "experimental (per its own README)" in page
    assert "advisory list only" in page and "checks whether vulnerable code is used" in page
    assert "builds or runs your project&#x27;s tooling" in page
    assert "research tool" in _page(languages=["JavaScript"])
    assert "needs an account" in _page(languages=["Python"])
    assert "reachability not verified" in _page(languages=["Python"])


def test_groups_are_ordered_reachability_advisory_caution_commercial():
    items = relevant_reachability_tools(_scan(languages=["Rust"], ecosystems=["crates.io"]))
    groups = [item.tool.group for item in items]
    assert groups == sorted(groups, key=list(GROUPS).index)
    assert groups[0] == "reachability" and groups[-1] == "commercial"
    assert "advisory-list" in groups and "caution" in groups
    page = render_reachability_section(items)
    assert [m for m in re.findall(r'data-group="([a-z-]+)"', page)] == list(GROUPS)
    assert page.count("send") and "sends project data to a third party" in page
    assert page.count('data-group="commercial"') == 1


def test_rust_ruby_go_and_polyglot_cases():
    assert _ids(_scan(languages=["Rust"], ecosystems=["crates.io"]))[:2] == [
        "owasp-dep-scan",
        "cargo-audit",
    ]
    ruby = _ids(_scan(languages=["Ruby"], ecosystems=["rubygems"]))
    assert ruby[0] == "bundler-audit" and "govulncheck" not in ruby
    mixed = _ids(
        _scan(languages=["TypeScript", "C#", "Python"], ecosystems=["npm", "nuget", "pypi"])
    )
    assert mixed.count("owasp-dep-scan") == 1 and mixed[0] == "owasp-dep-scan"
    assert {"npm-audit", "pip-audit", "dotnet-list-vulnerable", "snyk"} <= set(mixed)
    assert "cargo-audit" not in mixed and "bundler-audit" not in mixed


def test_multi_language_tool_is_described_once_and_covers_only_scanned_languages():
    items = relevant_reachability_tools(_scan(languages=["Python", "C#"]))
    dep_scan = [item for item in items if item.tool.id == "owasp-dep-scan"]
    assert len(dep_scan) == 1 and dep_scan[0].covers == ("C#", "Python")
    page = render_reachability_section(items)
    assert page.count('id="tool-owasp-dep-scan"') == 1
    assert "PHP" not in page.split('id="tool-owasp-dep-scan"')[1].split("</tr>")[0].split("<td>")[2]


def test_relevance_from_language_alone_ecosystem_alone_and_advisories():
    assert "govulncheck" in _ids(_scan(languages=["Go"]))
    assert "govulncheck" in _ids(_scan(ecosystems=["go"]))
    assert "govulncheck" in _ids(_scan(vulnerability_ecosystems=["Go"]))
    assert "govulncheck" in _ids(_scan(ecosystems=["gomod"]))
    assert "dotnet-list-vulnerable" not in _ids(_scan(languages=["C#"]))  # needs a manifest
    assert "owasp-dep-scan" in _ids(_scan(languages=["C#"]))
    assert "dotnet-list-vulnerable" in _ids(_scan(ecosystems=["NuGet"]))


def test_projects_with_no_applicable_entry_get_no_section_or_pointer():
    results = _scan(languages=["SQL", "Bash / POSIX shell"], ecosystems=["hex"])
    assert relevant_reachability_tools(results) == ()
    assert render_reachability_section(()) == ""
    assert render_reachability_pointer((), remediation=True) == ""
    assert render_reachability_pointer((), remediation=False) == ""
    assert relevant_reachability_tools({"files": [{"language": "Go", "is_binary": True}]}) == ()
    assert scan_signals({}).languages == frozenset() == scan_signals({}).manifests
    assert normalize_ecosystem("Packagist") == "composer"
    page = render_remediation_report(_plan(), relevant_reachability_tools(results))
    assert "Tools that go further" not in page and "tools-that-go-further" not in page


def test_hostile_catalog_data_is_escaped_and_cannot_inject_markup():
    raw = _raw()
    hostile = '<script>alert(1)</script>"><img src=x onerror=alert(2)>'
    entry = raw["tools"][0]
    for key in ("name", "ecosystem_label", "maintainer", "license"):
        entry[key] = hostile
    entry["adds"] = entry["involves"] = entry["commands"] = [hostile]
    entry["flags"][0]["note"] = hostile
    tools = parse_reachability_catalog(raw)
    items = relevant_reachability_tools(_scan(languages=["Go"]), tools)
    page = render_reachability_section(items) + render_reachability_pointer(
        items, remediation=False
    )
    assert "<script" not in page and "<img" not in page
    assert "&lt;script&gt;" in page


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update(schema_version="1.0"),
        lambda r: r.pop("verified_on"),
        lambda r: r.update(verified_on="yesterday"),
        lambda r: r.update(tools=[]),
        lambda r: r.update(tools=["x"]),
        lambda r: r["tools"][0].update(docs_url="http://example.com/"),
        lambda r: r["tools"][0].update(source_url="javascript:alert(1)"),
        lambda r: r["tools"][0].update(license_url="https://u:p@example.com/"),
        lambda r: r["tools"][0].update(privacy_url="https://example.com/?q=1"),
        lambda r: r["tools"][0].pop("docs_url"),
        lambda r: r["tools"][0].pop("license"),
        lambda r: r["tools"][0].pop("checked_on"),
        lambda r: r["tools"][0].update(checked_on="2026-13-40"),
        lambda r: r["tools"][0].pop("languages"),
        lambda r: r["tools"][0].update(languages=[]),
        lambda r: r["tools"][0].update(distribution="free"),
        lambda r: r["tools"][0].update(commands="go"),
        lambda r: r["tools"][0].update(commands=["ok\x00bad"]),
        lambda r: r["tools"][0].update(flags=[]),
        lambda r: r["tools"][0]["flags"].append({"flag": "advisory-list-only", **_prov()}),
        lambda r: r["tools"][0]["flags"].append({"flag": "made-up", **_prov()}),
        lambda r: r["tools"][0]["flags"][0].pop("source_url"),
        lambda r: r["tools"][0]["flags"][0].pop("checked_on"),
        lambda r: r["tools"][0]["flags"][0].update(source_url="http://example.com/"),
        lambda r: r["tools"][0]["flags"][0].update(value="2023-12"),
        lambda r: r["tools"].append(copy.deepcopy(r["tools"][0])),
        lambda r: r["tools"][0].update(ecosystems="go"),
        lambda r: r["tools"][0].update(requires_manifests=["dir/go.mod"]),
        lambda r: r["tools"][0].update(requires_manifests="go.mod"),
        lambda r: r["tools"][0].update(language_notes=["x"]),
        lambda r: r["tools"][0].update(language_notes={"go": []}),
    ],
)
def test_catalog_validation_fails_closed(mutate):
    raw = _raw()
    mutate(raw)
    with pytest.raises(ValueError, match="Invalid reachability tool catalog"):
        parse_reachability_catalog(raw)


def _prov():
    return {"source_url": "https://example.com/", "checked_on": "2026-12-18"}


def test_unmaintained_flag_requires_a_month_value():
    raw = _raw()
    steady = next(t for t in raw["tools"] if t["id"] == "eclipse-steady")
    flag = next(f for f in steady["flags"] if f["flag"] == "unmaintained-since")
    flag["value"] = "sometime"
    with pytest.raises(ValueError, match="Invalid reachability tool catalog"):
        parse_reachability_catalog(raw)
    del flag["value"]
    with pytest.raises(ValueError, match="Invalid reachability tool catalog"):
        parse_reachability_catalog(raw)


def test_every_shipped_flag_and_entry_carries_provenance():
    raw = _raw()
    assert raw["verified_on"] == "2026-12-18"
    tools = load_reachability_catalog()
    assert len(tools) == len(raw["tools"])
    for tool in tools:
        assert tool.license and tool.adds and tool.involves and tool.checked_on
        assert tool.flags
        for flag in tool.flags:
            assert flag.source_url.startswith("https://") and flag.checked_on


def test_invalid_catalog_yields_no_tools_and_so_no_section(monkeypatch):
    def broken():
        raise ValueError("Invalid reachability tool catalog")

    monkeypatch.setattr("codespyglass.reachability_tools.load_reachability_catalog", broken)
    assert relevant_reachability_tools(_scan(languages=["Go"])) == ()


class _Parser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []

    def handle_starttag(self, tag, attrs):
        self.ids += [value for key, value in attrs if key == "id"]


def test_remediation_page_includes_section_parses_and_keeps_plan_contract():
    plan = _plan()
    before = copy.deepcopy(plan)
    items = relevant_reachability_tools(_scan(languages=["Go"]))
    page = render_remediation_report(plan, items)
    parser = _Parser()
    parser.feed(page)
    assert "tools-that-go-further" in parser.ids
    assert len(parser.ids) == len(set(parser.ids))
    assert 'src="http' not in page and '<link rel="stylesheet"' not in page
    assert plan == before and "reachab" not in json.dumps(plan).casefold()
    reviewed = apply_remediation_review(plan, {"scan_id": "s", "findings": []})
    assert "Tools that go further" in render_remediation_report(reviewed, items)


def test_evidence_pointer_links_to_action_plan_or_names_top_open_source_tools():
    advisory = {"advisory_id": "A-1", "package": "p", "version": "1", "ecosystem": "Go"}
    base = _scan(languages=["Go"]) | {"vulnerabilities": [advisory]}
    page = render_vulnerability_evidence(base)
    assert "govulncheck" in page and "remediation.html#tools-that-go-further" not in page
    linked = render_vulnerability_evidence(base | {"remediation_plan": {"x": 1}})
    assert 'href="remediation.html#tools-that-go-further"' in linked
    ruby = _scan(languages=["Ruby"]) | {"vulnerabilities": [advisory | {"ecosystem": "RubyGems"}]}
    assert "Open-source tools that check" not in render_vulnerability_evidence(ruby)
    none = _scan(languages=["SQL"]) | {"vulnerabilities": [advisory | {"ecosystem": "hex"}]}
    assert "not proof the vulnerable code is called" not in render_vulnerability_evidence(
        none | {"remediation_plan": {"x": 1}}
    )


def test_rust_service_with_stray_js_and_python_shows_no_npm_pip_or_js_tools():
    results = _scan(
        languages=[
            ("Rust", 7500, "source_code"),
            ("JavaScript", 40, "generated_build"),  # vendored/minified, not project source
            ("JavaScript", 600, "generated_build"),
            ("Python", 40, "source_code"),  # six helper scripts, under the 1% threshold
        ],
        ecosystems=[("crates.io", "Cargo.lock")],
        padding=2000,
    )
    ids = _ids(results)
    assert not {"npm-audit", "pnpm-audit", "yarn-npm-audit", "pip-audit", "jelly"} & set(ids)
    assert {"cargo-audit", "cargo-deny", "owasp-dep-scan"} <= set(ids)
    covers = {item.tool.id: item.covers for item in relevant_reachability_tools(results)}
    assert covers["owasp-dep-scan"] == ("Rust",) and covers["trivy"] == ("Rust",)
    page = render_reachability_section(relevant_reachability_tools(results))
    assert "Python:" not in page and "JavaScript" not in page
    assert "Rust: Needs Rust and Cargo" in page


def test_package_manager_tools_need_their_own_lockfile():
    ts = {"languages": ["TypeScript"]}
    assert {"pnpm-audit"} == set(_ids(_scan(**ts, ecosystems=[("npm", "web/pnpm-lock.yaml")]))) & {
        "npm-audit",
        "pnpm-audit",
        "yarn-npm-audit",
    }
    assert {"yarn-npm-audit"} == set(_ids(_scan(**ts, ecosystems=[("npm", "yarn.lock")]))) & {
        "npm-audit",
        "pnpm-audit",
        "yarn-npm-audit",
    }
    both = _ids(_scan(**ts, ecosystems=[("npm", "package-lock.json"), ("npm", "pnpm-lock.yaml")]))
    assert "npm-audit" in both and "pnpm-audit" in both and "yarn-npm-audit" not in both
    assert "npm-audit" not in _ids(_scan(languages=["TypeScript"]))
    assert "jelly" in _ids(_scan(**ts))


def test_other_manifest_bound_tools_match_exact_names_case_insensitively():
    assert "pip-audit" in _ids(_scan(ecosystems=[("pypi", "svc/PyProject.toml")]))
    assert "pip-audit" not in _ids(_scan(languages=["Python"]))
    assert "composer-audit" in _ids(_scan(ecosystems=[("composer", "composer.lock")]))
    assert "bundler-audit" in _ids(_scan(ecosystems=[("rubygems", "Gemfile.lock")]))
    assert "dotnet-list-vulnerable" in _ids(_scan(ecosystems=[("nuget", "src/Api.CSPROJ")]))
    assert "cargo-audit" not in _ids(_scan(languages=["Rust"]))


def test_vendored_or_minified_only_language_gets_no_tools():
    results = _scan(
        languages=[("JavaScript", 5000, "generated_build"), ("Rust", 500, "source_code")],
        ecosystems=[("crates.io", "Cargo.lock")],
    )
    covers = [c for item in relevant_reachability_tools(results) for c in item.covers]
    assert "JavaScript" not in covers
    only_js = _scan(languages=[("JavaScript", 300, "generated_build")])
    assert relevant_reachability_tools(only_js) == ()
    origin = _scan(languages=["Python"])
    origin["files"][0]["source_origin"] = "vendor"
    assert relevant_reachability_tools(origin) == ()


def test_small_but_real_second_language_above_the_threshold_gets_its_tools():
    results = _scan(
        languages=[("Rust", 9000, "source_code"), ("Python", 100, "source_code")],
        ecosystems=[("crates.io", "Cargo.lock"), ("pypi", "requirements.txt")],
    )
    ids = _ids(results)
    assert "pip-audit" in ids
    covers = {item.tool.id: item.covers for item in relevant_reachability_tools(results)}
    assert covers["owasp-dep-scan"] == ("Python", "Rust")
    assert MIN_LANGUAGE_SHARE_PERCENT == 1.0
    just_under = _scan(languages=[("Rust", 9901, "source_code"), ("Python", 99, "source_code")])
    assert "Python" not in [c for i in relevant_reachability_tools(just_under) for c in i.covers]


def test_govulncheck_appears_with_go_mod_alone_or_go_source_alone():
    assert "govulncheck" in _ids(_scan(ecosystems=[("go", "go.mod")]))
    assert "govulncheck" in _ids(_scan(languages=[("Go", 400, "source_code")]))
    assert "govulncheck" not in _ids(_scan(languages=[("Go", 400, "generated_build")]))


def test_multi_ecosystem_tools_cover_only_relevant_languages():
    results = _scan(
        languages=["TypeScript", ("Python", 1, "source_code")],
        ecosystems=[("npm", "package-lock.json")],
        padding=5000,
    )
    covers = {item.tool.id: item.covers for item in relevant_reachability_tools(results)}
    assert covers["trivy"] == ("TypeScript",) and covers["snyk"] == ("TypeScript",)


def test_evidence_pointer_uses_the_tightened_rule():
    advisory = {"advisory_id": "A-1", "package": "p", "version": "1", "ecosystem": "crates.io"}
    rust = _scan(
        languages=[("Rust", 9000, "source_code"), ("JavaScript", 50, "generated_build")],
        ecosystems=[("crates.io", "Cargo.lock")],
    ) | {"vulnerabilities": [advisory]}
    page = render_vulnerability_evidence(rust)
    assert "OWASP dep-scan" in page and "Jelly" not in page and "npm" not in page
