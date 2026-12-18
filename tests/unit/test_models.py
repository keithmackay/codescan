import json
from datetime import UTC, datetime, timedelta, timezone

import pytest

from codespyglass.models import AnalyzerStatus, Evidence, Finding, ScanResult, serialize_result


def test_result_serializes_versioned_contract():
    result = ScanResult(
        scan_id="scan-1",
        codespyglass_version="0.1.0",
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        root_label="sample-project",
        finished_at=datetime(2026, 1, 1, 0, 1, tzinfo=UTC),
        analyzers=[AnalyzerStatus(name="inventory", status="completed")],
        findings=[
            Finding(
                id="INV-001",
                category="inventory",
                title="Example",
                summary="Example finding",
                evidence=[Evidence(kind="file", path="src/main.py")],
            )
        ],
    )

    payload = json.loads(serialize_result(result))
    assert payload["schema_version"] == "1.0"
    assert payload["scan_id"] == "scan-1"
    assert payload["started_at"] == "2026-01-01T00:00:00Z"
    assert payload["finished_at"] == "2026-01-01T00:01:00Z"
    assert payload["scope"]["history_since"] is None
    assert payload["analyzers"][0]["status"] == "completed"
    assert payload["findings"][0]["evidence"][0]["path"] == "src/main.py"


def test_analyzer_status_rejects_unknown_state():
    try:
        AnalyzerStatus(name="inventory", status="unknown")
    except ValueError:
        pass
    else:
        raise AssertionError("unknown analyzer status must be rejected")


def test_result_normalizes_offsets_and_validates_run_metadata():
    result = ScanResult(
        scan_id="scan-2",
        codespyglass_version="0.1.0",
        started_at=datetime(2026, 1, 1, 1, tzinfo=timezone(timedelta(hours=1))),
        finished_at=datetime(2026, 1, 1, 2, tzinfo=timezone(timedelta(hours=1))),
        root_label="sample-project",
    )
    payload = json.loads(serialize_result(result))
    assert payload["started_at"] == "2026-01-01T00:00:00Z"
    assert payload["finished_at"] == "2026-01-01T01:00:00Z"


def test_result_rejects_unknown_schema_and_invalid_timestamps():
    base = {
        "scan_id": "scan-3",
        "codespyglass_version": "0.1.0",
        "started_at": datetime(2026, 1, 1, tzinfo=UTC),
        "root_label": "sample-project",
    }
    with pytest.raises(ValueError, match="unsupported schema"):
        ScanResult(**base, schema_version="2.0")
    with pytest.raises(ValueError, match="timezone-aware"):
        ScanResult(**{**base, "started_at": datetime(2026, 1, 1)})
    with pytest.raises(ValueError, match="on or after"):
        ScanResult(**base, finished_at=datetime(2025, 12, 31, tzinfo=UTC))
