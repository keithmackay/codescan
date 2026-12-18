"""Verified child reports remain intact under transactional assessment publication."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import stat
import uuid
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

from codespyglass.assessment_report import (
    ArtifactReference,
    AssessmentReportError,
    CollectionReference,
    UnavailablePart,
    publish_assessment_report,
)
from codespyglass.run_contact import RunContact


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _repository():
    return {
        "schema_version": "1.0",
        "started_at": "2025-01-02T03:00:00+00:00",
        "finished_at": "2025-01-02T03:04:00+00:00",
        "root_label": "/PRIVATE_ROOT_SENTINEL",
        "run_contact": {"name": "PRIVATE_CHILD_CONTACT", "email": "child@example.test"},
        "files": [
            {"path": "PRIVATE_SOURCE_PATH", "loc": 10, "language": "Python", "is_binary": False},
            {"path": "PRIVATE_OTHER_PATH", "loc": 7, "language": "SQL", "is_binary": False},
            {"path": "PRIVATE_BINARY_PATH", "loc": 0, "language": "Python", "is_binary": True},
        ],
        "analyzers": [{"name": "inventory", "status": "completed", "message": "PRIVATE_MESSAGE"}],
        "priority_assessments": [
            {
                "metric_id": "maintainability.branching",
                "level": 2,
                "title": "PRIVATE_TITLE<script>alert(1)</script>",
                "summary": "PRIVATE_SOURCE_SNIPPET",
                "examples": [{"path": "/PRIVATE_EXAMPLE_PATH", "detail": "PRIVATE_SOURCE"}],
            },
            {"metric_id": "security.source_patterns", "level": None, "title": "PRIVATE_UNKNOWN"},
        ],
        "findings": [{"summary": "PRIVATE_FINDING", "source": "PRIVATE_SOURCE"}],
        "target_dependencies": ["PRIVATE_DEPENDENCY"],
    }


def _website():
    return {
        "schema_version": "1.0",
        "target": {"url": "https://private-client.example.test/PRIVATE_URL"},
        "device": "mobile",
        "status": "completed",
        "started_at": "2025-02-03T04:00:00+00:00",
        "finished_at": "2025-02-03T04:01:00+00:00",
        "run_contact": {"name": "PRIVATE_WEB_CONTACT", "email": "web@example.test"},
        "runs": [
            {
                "tool_id": "lighthouse",
                "label": "PRIVATE_TOOL_LABEL",
                "mode": "local_lab",
                "status": "completed",
                "scores": {
                    "performance": 84,
                    "accessibility": 90,
                    "best-practices": 100,
                    "seo": 88,
                },
                "findings": [{"title": "PRIVATE_WEB_FINDING", "selector": "PRIVATE_SELECTOR"}],
            },
            {
                "tool_id": "axe",
                "mode": "local_lab",
                "status": "completed",
                "scores": {},
                "findings": [],
            },
        ],
        "raw_exception": "PRIVATE_EXCEPTION",
    }


def _child(root: Path, directory: str, payload: dict, *, provenance="recorded_child"):
    folder = root / directory
    folder.mkdir(parents=True)
    result_bytes = (json.dumps(payload, sort_keys=True) + "\n").encode()
    report_bytes = b'<!doctype html><html lang="en"><title>Original child</title><p>PRIVATE_CHILD_HTML</p></html>'
    (folder / "results.json").write_bytes(result_bytes)
    (folder / "report.html").write_bytes(report_bytes)
    return ArtifactReference(
        f"{directory}/results.json",
        f"{directory}/report.html",
        _sha(result_bytes),
        _sha(report_bytes),
        provenance=provenance,
    )


def _collection(root: Path, artifact_type: str = "codespyglass.collection"):
    folder = root / "code"
    folder.mkdir(parents=True, exist_ok=True)
    collection = {
        "artifact_type": artifact_type,
        "collection_contract_version": "1.0",
        "root_label": "Private nested project",
        "status": "partial",
        "analysis_coverage": "partial",
        "started_at": "2025-03-01T00:00:00+00:00",
        "finished_at": "2025-03-01T00:05:00+00:00",
        "composition": {"files": 8, "loc": 1234},
        "reports": [{"id": "app-1"}, {"id": "app-2"}],
    }
    json_bytes = (json.dumps(collection, sort_keys=True) + "\n").encode()
    report_bytes = b"<!doctype html><html lang='en'><title>Collection</title></html>"
    (folder / "collection.json").write_bytes(json_bytes)
    (folder / "report.html").write_bytes(report_bytes)
    return CollectionReference(
        "code/collection.json",
        "code/report.html",
        _sha(json_bytes),
        _sha(report_bytes),
    )


@pytest.fixture
def artifacts(tmp_path):
    root = tmp_path / "assessment"
    root.mkdir(mode=0o700)
    repository = _child(root, "code", _repository())
    website = _child(root, "websites/site-1/mobile", _website())
    return root, repository, website


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.ids = []
        self.tags = []
        self.resource_urls = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        self.tags.append(tag)
        if "id" in values:
            self.ids.append(values["id"])
        if tag == "a":
            self.links.append(values.get("href", ""))
        for name in ("src", "srcset"):
            if name in values:
                self.resource_urls.append(values[name])


def _shared_header(content: str) -> str:
    match = re.search(r"<header\b.*?</header>", content, re.DOTALL)
    assert match is not None
    return match.group().replace(' aria-current="page"', "")


def test_publish_links_verified_children_and_preserves_original_bytes(artifacts):
    root, repository, website = artifacts
    before = {
        path: (path.read_bytes(), path.stat().st_mode, path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file()
    }
    report = publish_assessment_report(root, repository=repository, websites=(website,))
    assert report.parent.parent == root / "assessment-generations"
    assert report.name == "report.html" and report.is_file()
    assert not (root / "report.html").exists()
    latest = json.loads((root / "assessment.json").read_text())
    assert latest == json.loads(report.with_name("assessment.json").read_text())
    assert latest["schema_version"] == "1.0"
    assert latest["collection_kind"] == "guided-assessment"
    assert latest["publication"]["report_html"] == report.relative_to(root).as_posix()
    assert latest["publication"]["report_sha256"] == _sha(report.read_bytes())
    evidence = report.with_name("evidence.html")
    assert latest["publication"]["evidence_html"] == evidence.relative_to(root).as_posix()
    assert latest["publication"]["evidence_sha256"] == _sha(evidence.read_bytes())
    assert _shared_header(report.read_text()) == _shared_header(evidence.read_text())
    assert latest["project_label"] == "Assessment"
    assert latest["coverage"] == {"selected": 2, "completed": 2, "with_gaps": 0}
    assert latest["repository"]["composition"] == {
        "files": 3,
        "loc": 17,
        "languages": 2,
        "binary_files": 1,
    }
    assert any(
        row["metric_id"] == "maintainability.branching" and row["level"] == 2
        for row in latest["repository"]["priorities"]
    )
    assert latest["websites"][0]["runs"][0]["scores"]["performance"] == 84
    for path, signature in before.items():
        assert (path.read_bytes(), path.stat().st_mode, path.stat().st_mtime_ns) == signature


def test_publish_nested_collection_without_inventing_combined_ratings(tmp_path):
    root = tmp_path / "nested-assessment"
    root.mkdir(mode=0o700)
    collection = _collection(root)
    report = publish_assessment_report(root, collection=collection)
    payload = json.loads((root / "assessment.json").read_text())
    assert payload["repository"] is None
    assert payload["collection"]["projects"] == 2
    assert payload["collection"]["composition"] == {"files": 8, "loc": 1234}
    assert payload["coverage"] == {"selected": 1, "completed": 0, "with_gaps": 1}
    rendered = report.read_text()
    assert "Open project collection" in rendered
    assert "no combined repository rating is calculated" in rendered
    assert "PRIVATE" not in rendered
    evidence = report.with_name("evidence.html").read_text()
    assert "Collection JSON" in evidence


def test_collection_written_before_the_rename_still_verifies_and_publishes(tmp_path):
    root = tmp_path / "nested-assessment"
    root.mkdir(mode=0o700)
    # The recorded digests cover the stored bytes, which keep the former artifact type.
    collection = _collection(root, artifact_type="codescan.collection")
    report = publish_assessment_report(root, collection=collection)
    assert json.loads((root / "assessment.json").read_text())["collection"]["projects"] == 2
    assert "Open project collection" in report.read_text()


def test_collection_digest_mismatch_prevents_publication(tmp_path):
    root = tmp_path / "nested-assessment"
    root.mkdir(mode=0o700)
    collection = _collection(root)
    (root / "code" / "report.html").write_text("changed")
    with pytest.raises(AssessmentReportError, match="changed or failed digest"):
        publish_assessment_report(root, collection=collection)


def test_both_layout_accepts_shared_root_report_as_one_repository_component(tmp_path):
    root = tmp_path / "nested-assessment"
    root.mkdir(mode=0o700)
    collection = _collection(root)
    folder = root / "code"
    data = (folder / "collection.json").read_text()
    payload = json.loads(data)
    payload["status"] = "completed"
    payload["analysis_coverage"] = "completed"
    (folder / "collection.json").write_text(json.dumps(payload, sort_keys=True) + "\n")
    collection_bytes = (folder / "collection.json").read_bytes()
    collection = CollectionReference(
        "code/collection.json",
        "code/report.html",
        _sha(collection_bytes),
        _sha((folder / "report.html").read_bytes()),
    )
    repo = _repository()
    (folder / "results.json").write_text(json.dumps(repo, sort_keys=True) + "\n")
    results_bytes = (folder / "results.json").read_bytes()
    repository = ArtifactReference(
        "code/results.json",
        "code/report.html",
        _sha(results_bytes),
        collection.report_sha256,
    )
    report = publish_assessment_report(root, repository=repository, collection=collection)
    payload = json.loads((root / "assessment.json").read_text())
    assert payload["coverage"] == {"selected": 1, "completed": 1, "with_gaps": 0}
    assert "Open project collection" in report.read_text()
    assert payload["repository"] is not None and payload["collection"] is not None


def test_invalid_collection_coverage_is_rejected(tmp_path):
    root = tmp_path / "nested-assessment"
    root.mkdir(mode=0o700)
    collection = _collection(root)
    path = root / collection.collection_json
    payload = json.loads(path.read_text())
    payload["analysis_coverage"] = "unknown"
    path.write_text(json.dumps(payload, sort_keys=True) + "\n")
    data = path.read_bytes()
    invalid = CollectionReference(
        collection.collection_json,
        collection.report_html,
        _sha(data),
        collection.report_sha256,
    )
    with pytest.raises(AssessmentReportError, match="malformed"):
        publish_assessment_report(root, collection=invalid)


def test_non_applicable_analyzer_skips_do_not_create_coverage_gaps(artifacts):
    root, repository, _ = artifacts
    payload = _repository()
    payload["analyzers"].extend(
        [
            {"name": "language.go", "status": "skipped", "message": "Parsed 0/0 file(s)."},
            {"name": "complexity", "status": "skipped", "message": "No Python files."},
            {
                "name": "developer_activity",
                "status": "skipped",
                "message": "Not requested for this scan.",
            },
            {
                "name": "vulnerability_lookup",
                "status": "skipped",
                "message": "No credentials were available.",
            },
        ]
    )
    folder = root / "code"
    (folder / "results.json").write_text(json.dumps(payload, sort_keys=True) + "\n")
    data = (folder / "results.json").read_bytes()
    repository = ArtifactReference(
        "code/results.json",
        "code/report.html",
        _sha(data),
        _sha((folder / "report.html").read_bytes()),
    )
    publish_assessment_report(root, repository=repository)
    result = json.loads((root / "assessment.json").read_text())["repository"]
    assert result["status"] == "partial"
    assert result["analyzer_counts"]["not_applicable"] == 2
    assert result["analyzer_counts"]["not_requested"] == 1
    assert result["analyzer_counts"]["skipped"] == 1


def test_public_summary_omits_child_pii_source_and_absolute_paths(artifacts):
    root, repository, website = artifacts
    report = publish_assessment_report(root, repository=repository, websites=(website,))
    manifest = (root / "assessment.json").read_text()
    page = report.read_text()
    for forbidden in (
        "PRIVATE_",
        "example.test",
        str(root),
        "run_contact",
        "root_label",
        "target_dependencies",
    ):
        assert forbidden not in manifest
        assert forbidden not in page
    assert "2025-01-02" in page and "2025-02-03" in page
    assert "Composition" in page and "Analysis" in page and "What is missing" in page
    assert "2" in page and "84" in page
    assert "overall_score" not in manifest and "blended_score" not in manifest


def test_explicit_validated_contact_is_the_only_contact_copied(artifacts):
    root, repository, website = artifacts
    contact = RunContact("Explicit & Reviewer", "explicit@example.test", "+1 202 555 0188")
    report = publish_assessment_report(
        root, repository=repository, websites=(website,), contact=contact
    )
    data = json.loads((root / "assessment.json").read_text())
    assert data["run_contact"] == {
        "name": contact.name,
        "email": contact.email,
        "phone": contact.phone,
    }
    assert html.escape(contact.name) in report.read_text()
    assert html.escape(contact.name) in report.with_name("evidence.html").read_text()
    assert _shared_header(report.read_text()) == _shared_header(
        report.with_name("evidence.html").read_text()
    )
    assert "PRIVATE_CHILD_CONTACT" not in report.read_text()
    with pytest.raises((AssessmentReportError, TypeError, ValueError)):
        publish_assessment_report(
            root,
            repository=repository,
            contact={"name": "PRIVATE_RAW", "email": "raw@example.test"},
            overwrite=True,
        )


def test_all_relative_links_resolve_inside_collection_without_auto_resources(artifacts):
    root, repository, website = artifacts
    report = publish_assessment_report(root, repository=repository, websites=(website,))
    destinations = set()
    for page in (report, report.with_name("evidence.html")):
        parser = _Page()
        parser.feed(page.read_text())
        assert parser.links
        assert len(parser.ids) == len(set(parser.ids))
        assert "iframe" not in parser.tags and "script" not in parser.tags
        assert parser.resource_urls == []
        for href in parser.links:
            parsed = urlsplit(href)
            assert not parsed.scheme and not parsed.netloc
            if parsed.path:
                target = (page.parent / unquote(parsed.path)).resolve()
                assert target.is_relative_to(root.resolve())
                assert target.is_file(), href
                destinations.add(target)
            elif parsed.fragment:
                assert unquote(parsed.fragment) in parser.ids
    assert (root / repository.report_html).resolve() in destinations
    assert (root / website.report_html).resolve() in destinations
    assert report.resolve() in destinations
    assert report.with_name("evidence.html").resolve() in destinations


@pytest.mark.parametrize("label", ["Example project", "Example & Co"])
def test_bounded_basename_project_label_is_preserved_and_escaped(tmp_path, label):
    root = tmp_path / "assessment"
    root.mkdir()
    payload = _repository()
    payload["root_label"] = label
    reference = _child(root, "code", payload)
    report = publish_assessment_report(root, repository=reference)
    data = json.loads((root / "assessment.json").read_text())
    assert data["project_label"] == label
    assert html.escape(label) in _shared_header(report.read_text())
    assert _shared_header(report.read_text()) == _shared_header(
        report.with_name("evidence.html").read_text()
    )


@pytest.mark.parametrize(
    "label",
    [
        "/private/project",
        r"C:\private\project",
        "https://private.example.test/project",
        "private\nproject",
        "x" * 3000,
    ],
)
def test_path_like_control_or_oversized_project_labels_use_generic_fallback(tmp_path, label):
    root = tmp_path / "assessment"
    root.mkdir()
    payload = _repository()
    payload["root_label"] = label
    reference = _child(root, "code", payload)
    report = publish_assessment_report(root, repository=reference)
    data = json.loads((root / "assessment.json").read_text())
    assert data["project_label"] == "Assessment"
    assert label not in _shared_header(report.read_text())


def test_partial_and_unavailable_components_do_not_create_good_scores(tmp_path):
    root = tmp_path / "assessment"
    root.mkdir()
    site = _website()
    site["status"] = "partial"
    site["runs"].append(
        {
            "tool_id": "pagespeed",
            "status": "unavailable",
            "mode": "hosted_lab",
            "scores": {},
            "findings": [],
            "reason": "PRIVATE_PROVIDER_ERROR",
        }
    )
    reference = _child(root, "websites/site/mobile", site)
    report = publish_assessment_report(
        root,
        websites=(reference,),
        unavailable=(UnavailablePart("repository", "component_unavailable"),),
    )
    data = json.loads((root / "assessment.json").read_text())
    assert data["repository"] is None
    assert data["coverage"] == {"selected": 2, "completed": 0, "with_gaps": 2}
    assert data["websites"][0]["status"] == "partial"
    assert data["websites"][0]["runs"][-1]["scores"] == {}
    assert data["unavailable"][0]["error_code"] == "component_unavailable"
    assert "PRIVATE_PROVIDER_ERROR" not in report.read_text()


def test_manual_website_reference_keeps_visible_ui_provenance(tmp_path):
    root = tmp_path / "assessment"
    root.mkdir()
    site = _website()
    site["runs"] = [
        {
            "tool_id": "pagespeed",
            "mode": "hosted_lab",
            "status": "completed",
            "scores": {"performance": 81},
            "findings": [],
        }
    ]
    reference = _child(root, "websites/manual/mobile", site, provenance="manual_visible_ui")
    report = publish_assessment_report(root, websites=(reference,))
    data = json.loads((root / "assessment.json").read_text())
    text = json.dumps(data["websites"][0])
    assert "manual_visible_ui" in text
    assert "pagespeed_api" not in text
    assert "manual" in report.read_text().lower()


@pytest.mark.parametrize("flag", ["input_changed", "input_unverified"])
@pytest.mark.parametrize("kind", ["repository", "collection"])
def test_repository_input_flags_remain_partial_and_disclosed_in_both_sections(tmp_path, flag, kind):
    root = tmp_path / "assessment"
    root.mkdir(mode=0o700)
    if kind == "repository":
        reference = _child(root, "code", _repository(), provenance=flag)
    else:
        reference = replace(_collection(root), provenance=flag)
    before = {
        path: (path.read_bytes(), path.stat().st_mode, path.stat().st_mtime_ns)
        for path in (root / "code").rglob("*")
        if path.is_file()
    }
    report = publish_assessment_report(root, **{kind: reference})
    manifest = json.loads((root / "assessment.json").read_text())
    assert manifest[kind]["status"] == "partial"
    assert manifest[kind]["artifacts"]["provenance"] == flag
    assert manifest["coverage"] == {"selected": 1, "completed": 0, "with_gaps": 1}
    if kind == "repository":
        assert (
            next(
                row["level"]
                for row in manifest[kind]["priorities"]
                if row["metric_id"] == "maintainability.branching"
            )
            == 2
        )
    notice = (
        "Repository inputs changed during the scan"
        if flag == "input_changed"
        else "Repository input identity could not be verified"
    )
    text = report.read_text()
    for section in ("analysis", "missing"):
        assert notice in text.split(f'id="{section}"', 1)[1].split("</section>", 1)[0]
    for path, signature in before.items():
        assert (path.read_bytes(), path.stat().st_mode, path.stat().st_mtime_ns) == signature


@pytest.mark.parametrize("flag", ["input_changed", "input_unverified"])
def test_repository_input_provenance_cannot_be_applied_to_website_observations(tmp_path, flag):
    root = tmp_path / "assessment"
    root.mkdir(mode=0o700)
    reference = _child(root, "websites/site/mobile", _website(), provenance=flag)
    with pytest.raises(AssessmentReportError):
        publish_assessment_report(root, websites=(reference,))
    assert not (root / "assessment.json").exists()


def test_collection_reference_provenance_is_a_closed_repository_allowlist():
    for flag in ("manual_visible_ui", "RAW_PRIVATE_INPUT_ERROR"):
        with pytest.raises(AssessmentReportError):
            CollectionReference(
                "code/collection.json", "code/report.html", "a" * 64, "b" * 64, provenance=flag
            )


@pytest.mark.parametrize("state", ["partial", "unavailable"])
def test_completed_website_with_incomplete_run_is_conservatively_partial(tmp_path, state):
    root = tmp_path / "assessment"
    root.mkdir()
    payload = _website()
    payload["runs"][0]["status"] = state
    reference = _child(root, "websites/site/mobile", payload)
    publish_assessment_report(root, websites=(reference,))
    data = json.loads((root / "assessment.json").read_text())
    assert data["websites"][0]["status"] == "partial"
    assert data["coverage"] == {"selected": 1, "completed": 0, "with_gaps": 1}


def test_completed_website_without_runs_is_unavailable(tmp_path):
    root = tmp_path / "assessment"
    root.mkdir()
    payload = _website()
    payload["runs"] = []
    reference = _child(root, "websites/site/mobile", payload)
    publish_assessment_report(root, websites=(reference,))
    data = json.loads((root / "assessment.json").read_text())
    assert data["websites"][0]["status"] == "unavailable"
    assert data["coverage"] == {"selected": 1, "completed": 0, "with_gaps": 1}


@pytest.mark.parametrize(
    "path",
    [
        "../results.json",
        "/absolute/results.json",
        "https://evil.test/results.json",
        r"code\results.json",
        "code/../results.json",
        "code//results.json",
        "code/./results.json",
        "code/secret\n.json",
        "results.json",
    ],
)
def test_reference_rejects_unsafe_noncanonical_paths(path):
    with pytest.raises((AssessmentReportError, TypeError, ValueError)):
        ArtifactReference(path, "code/report.html", "a" * 64, "b" * 64)


@pytest.mark.parametrize(
    "change",
    ["different_parent", "bad_results_hash", "uppercase_report_hash", "unknown_provenance"],
)
def test_reference_requires_coherent_child_bundle_and_known_digest_contract(change):
    values = {
        "results_json": "code/results.json",
        "report_html": "code/report.html",
        "results_sha256": "a" * 64,
        "report_sha256": "b" * 64,
    }
    values.update(
        {
            "different_parent": {"report_html": "other/report.html"},
            "bad_results_hash": {"results_sha256": "private-secret"},
            "uppercase_report_hash": {"report_sha256": "B" * 64},
            "unknown_provenance": {"provenance": "private-provider-response"},
        }[change]
    )
    with pytest.raises((AssessmentReportError, TypeError, ValueError)):
        ArtifactReference(**values)


@pytest.mark.parametrize("filename", ["results.json", "report.html"])
def test_digest_mismatch_never_publishes_a_manifest(artifacts, filename):
    root, repository, _ = artifacts
    (root / "code" / filename).write_text("PRIVATE_TAMPERED_CONTENT")
    with pytest.raises(AssessmentReportError) as caught:
        publish_assessment_report(root, repository=repository)
    assert "PRIVATE_" not in str(caught.value)
    assert not (root / "assessment.json").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlink/hardlink fixture")
@pytest.mark.parametrize("kind", ["leaf_symlink", "parent_symlink", "hardlink"])
def test_artifact_links_cannot_read_outside_or_alias_other_files(artifacts, tmp_path, kind):
    root, repository, _ = artifacts
    original = root / "code" / "results.json"
    content = original.read_bytes()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "results.json").write_bytes(content)
    if kind == "leaf_symlink":
        original.unlink()
        original.symlink_to(outside / "results.json")
    elif kind == "parent_symlink":
        (outside / "report.html").write_bytes((root / "code" / "report.html").read_bytes())
        original.unlink()
        (root / "code" / "report.html").unlink()
        (root / "code").rmdir()
        (root / "code").symlink_to(outside, target_is_directory=True)
    else:
        original.unlink()
        os.link(outside / "results.json", original)
    with pytest.raises(AssessmentReportError):
        publish_assessment_report(root, repository=repository)
    assert not (root / "assessment.json").exists()


def test_existing_manifest_requires_explicit_overwrite_and_preserves_prior_generation(artifacts):
    root, repository, website = artifacts
    first = publish_assessment_report(root, repository=repository)
    first_page = first.read_bytes()
    first_evidence = first.with_name("evidence.html").read_bytes()
    first_manifest = first.with_name("assessment.json").read_bytes()
    pointer = (root / "assessment.json").read_bytes()
    with pytest.raises(AssessmentReportError):
        publish_assessment_report(root, websites=(website,))
    assert (root / "assessment.json").read_bytes() == pointer
    second = publish_assessment_report(
        root, repository=repository, websites=(website,), overwrite=True
    )
    assert second != first
    assert first.read_bytes() == first_page
    assert first.with_name("evidence.html").read_bytes() == first_evidence
    assert first.with_name("assessment.json").read_bytes() == first_manifest
    assert (root / "assessment.json").read_bytes() == second.with_name(
        "assessment.json"
    ).read_bytes()


def test_pointer_publication_failure_leaves_prior_authoritative_generation(artifacts, monkeypatch):
    root, repository, website = artifacts
    first = publish_assessment_report(root, repository=repository)
    pointer_before = (root / "assessment.json").read_bytes()
    inode = root.stat().st_ino
    replace = os.replace
    intercepted = []

    def fail_pointer(source, destination, *args, **kwargs):
        path = Path(destination)
        directory = kwargs.get("dst_dir_fd")
        relative_pointer = (
            path == Path("assessment.json")
            and directory is not None
            and os.fstat(directory).st_ino == inode
        )
        if path == root / "assessment.json" or relative_pointer:
            intercepted.append(True)
            raise OSError("PRIVATE_PUBLISH_ERROR")
        return replace(source, destination, *args, **kwargs)

    monkeypatch.setattr("codespyglass.assessment_report.os.replace", fail_pointer)
    with pytest.raises(AssessmentReportError) as caught:
        publish_assessment_report(root, repository=repository, websites=(website,), overwrite=True)
    assert intercepted
    assert "PRIVATE_" not in str(caught.value)
    assert (root / "assessment.json").read_bytes() == pointer_before
    assert first.is_file()
    assert first.with_name("evidence.html").is_file()
    prior = json.loads(pointer_before)
    assert root / prior["publication"]["report_html"] == first


def test_cleanup_failure_cannot_replace_sanitized_publication_error(artifacts, monkeypatch):
    root, repository, _ = artifacts
    publish_assessment_report(root, repository=repository)
    pointer = (root / "assessment.json").read_bytes()
    inode = root.stat().st_ino
    replace = os.replace
    unlink = os.unlink
    path_unlink = Path.unlink

    def fail_pointer(source, destination, *args, **kwargs):
        path = Path(destination)
        directory = kwargs.get("dst_dir_fd")
        relative = (
            path == Path("assessment.json")
            and directory is not None
            and os.fstat(directory).st_ino == inode
        )
        if path == root / "assessment.json" or relative:
            raise OSError("PRIVATE_POINTER_ERROR")
        return replace(source, destination, *args, **kwargs)

    def fail_unlink(path, *args, **kwargs):
        if Path(path).name.startswith(".assessment-index-"):
            raise OSError("PRIVATE_CLEANUP_ERROR")
        return unlink(path, *args, **kwargs)

    def fail_path_unlink(path, *args, **kwargs):
        if path.name.startswith(".assessment-index-"):
            raise OSError("PRIVATE_CLEANUP_ERROR")
        return path_unlink(path, *args, **kwargs)

    monkeypatch.setattr("codespyglass.assessment_report.os.replace", fail_pointer)
    monkeypatch.setattr("codespyglass.assessment_report.os.unlink", fail_unlink)
    monkeypatch.setattr(Path, "unlink", fail_path_unlink)
    with pytest.raises(AssessmentReportError) as caught:
        publish_assessment_report(root, repository=repository, overwrite=True)
    assert "PRIVATE_" not in str(caught.value)
    assert (root / "assessment.json").read_bytes() == pointer


def test_existing_temporary_index_is_never_deleted_by_failed_exclusive_open(artifacts, monkeypatch):
    root, repository, _ = artifacts
    generation = uuid.UUID("01234567-89ab-4cde-8fab-0123456789ab")
    unrelated = root / (".assessment-index-" + str(generation))
    unrelated.write_bytes(b"FOREIGN_OWNERSHIP_SENTINEL")
    monkeypatch.setattr("codespyglass.assessment_report.uuid.uuid4", lambda: generation)
    with pytest.raises(AssessmentReportError):
        publish_assessment_report(root, repository=repository)
    assert unrelated.read_bytes() == b"FOREIGN_OWNERSHIP_SENTINEL"
    assert not (root / "assessment.json").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX staging-directory replacement boundary")
def test_failed_staging_open_never_traverses_replacement_symlink_during_cleanup(
    artifacts, tmp_path, monkeypatch
):
    root, repository, _ = artifacts
    outside = tmp_path / "outside-staging"
    outside.mkdir()
    names = ("assessment.json", "report.html", "evidence.html")
    for name in names:
        (outside / name).write_bytes(b"OUTSIDE_OWNERSHIP_SENTINEL")
    actual_open = os.open
    swapped = []

    def replace_before_open(path, flags, *args, **kwargs):
        if (
            not swapped
            and isinstance(path, str)
            and path.startswith(".staging-")
            and flags & os.O_DIRECTORY
        ):
            staging = root / "assessment-generations" / path
            staging.rmdir()
            staging.symlink_to(outside, target_is_directory=True)
            swapped.append(True)
        return actual_open(path, flags, *args, **kwargs)

    monkeypatch.setattr("codespyglass.assessment_report.os.open", replace_before_open)
    with pytest.raises(AssessmentReportError):
        publish_assessment_report(root, repository=repository)
    assert swapped
    assert all((outside / name).read_bytes() == b"OUTSIDE_OWNERSHIP_SENTINEL" for name in names)
    assert not (root / "assessment.json").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory fsync publication boundary")
def test_post_rename_directory_fsync_failure_preserves_ready_generation(artifacts, monkeypatch):
    root, repository, _ = artifacts
    actual_fsync = os.fsync
    intercepted = []

    def fail_ready_generation(directory):
        metadata = os.fstat(directory)
        generations = root / "assessment-generations"
        if (
            stat.S_ISDIR(metadata.st_mode)
            and generations.exists()
            and metadata.st_ino == generations.stat().st_ino
            and any(not child.name.startswith(".") for child in generations.iterdir())
        ):
            intercepted.append(True)
            raise OSError("PRIVATE_DIRECTORY_FSYNC_ERROR")
        return actual_fsync(directory)

    monkeypatch.setattr("codespyglass.assessment_report.os.fsync", fail_ready_generation)
    with pytest.raises(AssessmentReportError) as caught:
        publish_assessment_report(root, repository=repository)
    assert intercepted
    assert "PRIVATE_" not in str(caught.value)
    assert not (root / "assessment.json").exists()
    ready = [
        path
        for path in (root / "assessment-generations").iterdir()
        if not path.name.startswith(".")
    ]
    assert len(ready) == 1
    assert sorted(path.name for path in ready[0].iterdir()) == [
        "assessment.json",
        "evidence.html",
        "report.html",
    ]


@pytest.mark.parametrize("overwrite", [1, 0, "true", None])
def test_overwrite_authorization_requires_an_actual_boolean(artifacts, overwrite):
    root, repository, _ = artifacts
    with pytest.raises(AssessmentReportError):
        publish_assessment_report(root, repository=repository, overwrite=overwrite)
    assert not (root / "assessment.json").exists()


def test_duplicate_or_contradictory_parts_are_rejected(artifacts):
    root, repository, website = artifacts
    with pytest.raises(AssessmentReportError):
        publish_assessment_report(root, websites=(website, website))
    with pytest.raises(AssessmentReportError):
        publish_assessment_report(
            root,
            repository=repository,
            unavailable=(UnavailablePart("repository", "stage_failed"),),
        )
    assert not (root / "assessment.json").exists()


@pytest.mark.parametrize("field,value", [("level", True), ("level", 0), ("level", 6)])
def test_invalid_repository_priority_values_do_not_publish(tmp_path, field, value):
    root = tmp_path / "assessment"
    root.mkdir()
    payload = _repository()
    payload["priority_assessments"][0][field] = value
    reference = _child(root, "code", payload)
    with pytest.raises(AssessmentReportError):
        publish_assessment_report(root, repository=reference)
    assert not (root / "assessment.json").exists()


@pytest.mark.parametrize("score", [True, -1, 101, "PRIVATE_SCORE", float("nan")])
def test_invalid_website_scores_do_not_publish(tmp_path, score):
    root = tmp_path / "assessment"
    root.mkdir()
    payload = _website()
    payload["runs"][0]["scores"]["performance"] = score
    reference = _child(root, "websites/site/mobile", payload)
    with pytest.raises(AssessmentReportError) as caught:
        publish_assessment_report(root, websites=(reference,))
    assert "PRIVATE_" not in str(caught.value)
    assert not (root / "assessment.json").exists()
