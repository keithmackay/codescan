"""Contact metadata survives real artifact writing and scoped child scans."""

import json
from html.parser import HTMLParser

import pytest

from codespyglass.run_contact import RunContact, mailto_href, run_contact_to_dict
from codespyglass.scan import write_scan
from codespyglass.subprojects import Subproject, SubprojectDiscovery


class _Header(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.depth = 0
        self.text = []
        self.links = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "header":
            self.depth += 1
        if self.depth and tag == "a":
            self.links.append(dict(attrs)["href"])

    def handle_endtag(self, tag):
        if tag == "header":
            self.depth -= 1

    def handle_data(self, value):
        if self.depth:
            self.text.append(value)


@pytest.mark.parametrize("layout", ["overall", "both", "subprojects"])
def test_run_contact_reaches_both_headers_json_markdown_and_nested_scans(tmp_path, layout):
    root = tmp_path / "target"
    app = root / "app"
    app.mkdir(parents=True)
    (root / "README.md").write_text("Fixture\n")
    (app / "main.py").write_text("print('static fixture')\n")
    discovery = SubprojectDiscovery(
        [
            Subproject(
                id="app",
                path="app",
                name="Example app",
                detection="package_manifest",
                is_git_repository=False,
            )
        ],
        "completed",
        [],
        False,
        2,
    )
    contact = RunContact("Example & Owner", "Owner+review@EXAMPLE.invalid", "+1 (555) 123-4567")
    output = tmp_path / "output"
    write_scan(
        root,
        output,
        vulnerability_mode=None,
        include_package_licenses=False,
        report_layout=layout,
        subproject_discovery=discovery,
        run_contact=contact,
    )
    bundles = list(output.rglob("results.json"))
    assert bundles and (len(bundles) > 1 if layout != "overall" else len(bundles) == 1)
    for result_file in bundles:
        payload = json.loads(result_file.read_text())
        assert payload["run_contact"] == run_contact_to_dict(contact)
        report = _Header(result_file.with_name("report.html").read_text())
        evidence = _Header(result_file.with_name("evidence.html").read_text())
        for header in (report, evidence):
            assert contact.name in "".join(header.text)
            assert contact.email in "".join(header.text)
            assert contact.phone in "".join(header.text)
            assert mailto_href(contact.email) in header.links
            assert "report.html" in header.links and "evidence.html" in header.links
        assert "Contact email:" in result_file.with_name("report.md").read_text()


def test_legacy_contact_omission_stays_omitted_and_invalid_api_input_writes_nothing(tmp_path):
    root = tmp_path / "target"
    root.mkdir()
    (root / "main.py").write_text("pass\n")
    output = tmp_path / "output"
    with pytest.raises(ValueError, match="validated RunContact"):
        write_scan(root, output, run_contact={"name": "bad API input"})
    assert not output.exists()
    write_scan(root, output, vulnerability_mode=None, include_package_licenses=False)
    assert "run_contact" not in json.loads((output / "results.json").read_text())
