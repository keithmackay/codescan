from codespyglass.models import Evidence, Finding
from codespyglass.renderers.markdown import render_report


def test_report_escapes_untrusted_markdown_without_changing_identity_tokens():
    finding = Finding(
        id="TEST-001",
        category="test",
        title="Input <script>alert(1)</script>\n## Forged heading",
        summary="Developer DEV-123 contributed; see [unsafe](javascript:alert(1)).",
        evidence=[Evidence(kind="file", path="folder/`name|file.py", detail="line 2\n# injected")],
        limitations=["Review <carefully> before sharing."],
    )

    report = render_report("sample`project", [], findings=[finding])

    assert "<script>" not in report
    assert "\n## Forged heading" not in report
    assert "### test" in report
    assert (
        "#### Input &lt;script&gt;alert\\(1\\)&lt;/script&gt; ## Forged heading (`TEST-001`)"
        in report
    )
    assert "Developer DEV-123 contributed; see \\[unsafe\\]" in report
    assert "- Evidence: ``folder/`name|file.py`` — line 2 # injected" in report
    assert "- Limitation: Review &lt;carefully&gt; before sharing." in report
    assert "DEV-123" in report
    assert "javascript:alert(1)" not in report
    assert "``folder/`name|file.py``" in report


def test_report_compacts_line_counts_without_changing_coordinates_or_file_names():
    from codespyglass.analyzers.inventory import FileInventory

    item = FileInventory("src/release 123 lines.py", "Python", 12_345, 1, 12_346, 30_000)
    finding = Finding(
        id="TEST-LOC",
        category="test",
        title="Recorded line count",
        summary="Observed 12,345 nonblank lines.",
        evidence=[Evidence(kind="file", path=item.path, detail="12,345 lines at line 42")],
    )
    report = render_report("sample", [item], findings=[finding])
    assert "Nonblank physical lines (LOC): 12k" in report
    assert "Observed 12k nonblank lines." in report
    assert "12k lines at line 42" in report
    assert "src/release 123 lines.py" in report
    assert item.loc == 12_345
