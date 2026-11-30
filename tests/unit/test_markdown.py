from codescan.models import Evidence, Finding
from codescan.renderers.markdown import render_report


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
