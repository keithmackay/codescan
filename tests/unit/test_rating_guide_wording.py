from codespyglass.renderers.html import render_html_report

ORIGINAL_SENTENCE = (
    "More information needed and context are kept separate from the scale. "
    "A best-practice rating applies only to that measured check. "
    "Improvement targets are conditional on meeting the stated criterion; "
    "no overall score or cost estimate is calculated."
)


def test_rating_guide_describes_heuristic_roll_up_when_brief_is_present(tmp_path):
    from codespyglass.scan import write_scan

    project = tmp_path / "project"
    project.mkdir()
    (project / "main.py").write_text("value = 1\n", encoding="utf-8")
    output = tmp_path / "output"
    write_scan(project, output, vulnerability_mode=None, include_package_licenses=False,
               analysis_profile="minimal")  # fmt: skip
    report = (output / "report.html").read_text(encoding="utf-8")

    assert 'id="brief"' in report
    assert "heuristic roll-up of these metric ratings" in report
    assert "1=F, 2=D, 3=C, 4=B, 5=A" in report
    assert "Unmeasured areas are excluded rather than assumed healthy" in report
    assert "no cost estimate is calculated" in report
    assert "no overall score" not in report
    assert "no combined overall score" not in report
    assert 'the area grades and overall grade in <a href="#brief">the opening brief</a>' in report


def test_rating_guide_keeps_original_sentence_without_brief():
    report = render_html_report("demo", [])

    assert ORIGINAL_SENTENCE in report
