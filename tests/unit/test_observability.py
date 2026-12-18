from codespyglass.analyzers.dependencies import Dependency
from codespyglass.analyzers.observability import analyze_observability_standards


def test_observability_and_standards_report_distinct_evidence_kinds(tmp_path):
    (tmp_path / "app.py").write_text(
        "import logging\n"
        "import opentelemetry.trace as trace\n"
        "import posthog\n"
        "logging.basicConfig()\n"
        "logger = logging.getLogger(__name__)\n"
        "logger.info('event payload omitted')\n"
        "tracer = trace.get_tracer(__name__)\n"
        "tracer.start_as_current_span('operation')\n"
        "posthog.capture('event', {'private': 'never copied'})\n"
        "record_audit_event('actor', 'action', 'sensitive-audit-value')\n",
        encoding="utf-8",
    )
    (tmp_path / "logging.yaml").write_text("version: 1\n", encoding="utf-8")
    (tmp_path / "otel-collector.yaml").write_text("receivers: {}\n", encoding="utf-8")
    (tmp_path / "openapi.yaml").write_text("openapi: 3.1.0\n", encoding="utf-8")
    (tmp_path / "oauth2.yaml").write_text("issuer: placeholder\n", encoding="utf-8")
    well_known = tmp_path / ".well-known"
    well_known.mkdir()
    (well_known / "openid-configuration").write_text("{}\n", encoding="utf-8")
    (tmp_path / "events.proto").write_text('syntax = "proto3";\n', encoding="utf-8")
    (tmp_path / "saml-metadata.xml").write_text("<EntityDescriptor />\n", encoding="utf-8")
    (tmp_path / "saml-settings.json").write_text("{}\n", encoding="utf-8")
    dependencies = [
        Dependency("pypi", "structlog", "24.0", "requirements.txt"),
        Dependency("pypi", "opentelemetry-api", "1.0", "requirements.txt"),
        Dependency("pypi", "posthog", "3.0", "requirements.txt"),
        Dependency("pypi", "protobuf", "4.0", "requirements.txt"),
        Dependency("pypi", "authlib", "1.0", "requirements.txt"),
        Dependency("npm", "oidc-client-ts", "2.0", "package-lock.json"),
        Dependency("pypi", "python3-saml", "1.0", "requirements.txt"),
    ]

    findings, status, message = analyze_observability_standards(tmp_path, dependencies)

    by_id = {finding.id: finding for finding in findings}
    observability = by_id["OBSERVABILITY-EVIDENCE-001"]
    standards = by_id["STANDARDS-EVIDENCE-001"]
    assert status == "completed"
    assert "1 Python source file(s)" in message
    assert {item.kind for item in observability.evidence} >= {
        "logging_dependency",
        "tracing_dependency",
        "usage_tracking_dependency",
        "logging_configuration_artifact",
        "tracing_configuration_artifact",
        "logging_configuration_call",
        "logging_call",
        "tracing_call",
        "usage_tracking_call",
        "audit_event_call_candidate",
    }
    assert {item.kind for item in standards.evidence} == {
        "standard_dependency",
        "standard_artifact",
    }
    assert any("OpenID Connect" in (item.detail or "") for item in standards.evidence)
    assert any(item.path == ".well-known/openid-configuration" for item in standards.evidence)
    assert any(item.path == "saml-metadata.xml" for item in standards.evidence)
    assert any("SAML 2.0" in (item.detail or "") for item in standards.evidence)
    assert "private" not in str(findings)
    assert "sensitive-audit-value" not in str(findings)
    assert "conformant" in " ".join(standards.limitations)


def test_observability_absence_is_not_a_negative_finding(tmp_path):
    (tmp_path / "app.py").write_text("value = 1\n", encoding="utf-8")

    findings, status, message = analyze_observability_standards(tmp_path, [])

    assert findings == []
    assert status == "completed"
    assert "found 0 observability and 0 standards" in message


def test_observability_python_parse_failure_is_partial_and_artifact_survives(tmp_path):
    (tmp_path / "broken.py").write_text("def broken(:\n", encoding="utf-8")
    (tmp_path / "openapi.json").write_text("{}", encoding="utf-8")

    findings, status, _ = analyze_observability_standards(tmp_path, [])

    by_id = {finding.id: finding for finding in findings}
    assert status == "partial"
    assert by_id["STANDARDS-EVIDENCE-001"].evidence[0].path == "openapi.json"
    assert by_id["OBSERVABILITY-PY-PARSE-001"].evidence[0].path == "broken.py"


def test_observability_honors_excludes(tmp_path):
    (tmp_path / "excluded.py").write_text(
        "import logging\nlogging.warning('x')\n", encoding="utf-8"
    )
    (tmp_path / "logging.conf").write_text("", encoding="utf-8")

    findings, status, _ = analyze_observability_standards(tmp_path, [], excludes=("*.py",))

    assert status == "completed"
    assert len(findings) == 1
    assert findings[0].evidence[0].kind == "logging_configuration_artifact"
