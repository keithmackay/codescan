import json

from codespyglass.analyzers.application_layers import (
    application_layer_summary,
    classify_application_layers,
)
from codespyglass.analyzers.inventory import FileInventory
from codespyglass.renderers.json import render_results
from codespyglass.renderers.markdown import render_report


def _item(path: str, language: str = "Python", loc: int = 10, binary: bool = False):
    return FileInventory(path, language, loc, 0, loc, 100, binary)


def test_layer_classifier_uses_strong_signals_and_keeps_ambiguous_files_unknown():
    items = [
        _item("src/components/Button.tsx", "TypeScript"),
        _item("migrations/001_create.sql", "SQL"),
        _item("src/domain/order.py"),
        _item("src/repositories/orders.py"),
        _item("src/frontend/data/view.tsx", "TypeScript"),
        _item("notes/overview.md", "unknown"),
        _item("assets/image.png", "unknown", binary=True),
        _item("deploy/main.tf", "unknown"),
    ]

    classified, status, message = classify_application_layers(items)
    by_path = {item.path: item for item in classified}

    assert status == "completed"
    assert "5/8" in message
    assert by_path["src/components/Button.tsx"].layer == "frontend"
    assert by_path["src/components/Button.tsx"].confidence == "high"
    assert by_path["migrations/001_create.sql"].layer == "data_access"
    assert by_path["src/domain/order.py"].layer == "business_logic"
    assert by_path["src/domain/order.py"].confidence == "medium"
    assert by_path["src/repositories/orders.py"].layer == "data_access"
    assert by_path["src/frontend/data/view.tsx"].layer == "unknown"
    assert "conflicting" in by_path["src/frontend/data/view.tsx"].basis
    assert by_path["notes/overview.md"].layer == "unknown"
    assert by_path["assets/image.png"].layer == "unknown"
    assert by_path["deploy/main.tf"].layer == "infrastructure"


def test_layer_summary_and_report_disclose_denominator_and_unknown(tmp_path):
    items = [_item("ui/Panel.tsx", "TypeScript", loc=20), _item("README.md", "unknown", loc=8)]
    classified, _, _ = classify_application_layers(items)

    summary = application_layer_summary(items, classified)
    report = render_report("sample", items, application_layers=classified)
    output = json.loads(render_results("sample", items, "scan-id", application_layers=classified))

    assert summary["frontend"] == {"files": 1, "loc": 20}
    assert summary["unknown"] == {"files": 1, "loc": 8}
    assert "Classified **1/2** inventoried files" in report
    assert "| unknown | 1 | &lt;1k |" in report
    assert output["application_layers"][0] == {
        "path": "ui/Panel.tsx",
        "layer": "frontend",
        "rule_id": "codespyglass.application_layer.path_rules.frontend.v1.0",
        "confidence": "high",
        "basis": "recognized file extension or deployment manifest",
    }


def test_layer_classifier_marks_empty_inventory_skipped():
    classified, status, _ = classify_application_layers([])

    assert classified == []
    assert status == "skipped"
