"""Static infrastructure semantics and non-execution boundaries."""

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from codespyglass.languages.infrastructure.detection import detect_pack
from codespyglass.languages.infrastructure.metrics import measure_document
from codespyglass.languages.infrastructure.parser import parse_document, parse_yaml
from codespyglass.languages.infrastructure.security import find_document_signals
from codespyglass.languages.runner import analyze_source

PACKS = ("terraform", "kubernetes", "helm", "dockerfile", "cloudformation", "bicep", "ci")
FIXTURES = Path(__file__).parents[1] / "fixtures" / "languages"


@pytest.mark.parametrize("pack", PACKS)
def test_infrastructure_exact_conformance_and_privacy(pack):
    folder = FIXTURES / pack
    for case in json.loads((folder / "conformance.json").read_text())["cases"]:
        data = (folder / case["path"]).read_bytes()
        result = analyze_source(pack, data, Path(case["path"]).suffix, case["path"])
        assert result.status == case["status"], (pack, case["kind"], result.reason)
        assert result.functions is None
        assert [asdict(value) for value in result.metrics] == case["metrics"]
        assert [asdict(value) for value in result.security or []] == case["security"]
        assert "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE" not in json.dumps(asdict(result))
        callable_values = [
            value for value in result.metrics if value.metric_id.startswith("complexity.")
        ]
        assert callable_values and all(
            value.status == "not_applicable" and value.value is None for value in callable_values
        )


@pytest.mark.parametrize(
    ("path", "source", "expected"),
    [
        ("app/main.tf", b"", "terraform"),
        ("app/main.tf.json", b"{}", "terraform"),
        ("terragrunt.hcl", b"", "terraform"),
        ("nomad/job.hcl", b'job "sample" {}', None),
        ("app/main.bicep", b"", "bicep"),
        ("Dockerfile.prod", b"", "dockerfile"),
        ("app.Dockerfile", b"", "dockerfile"),
        ("charts/sample/templates/pod.yaml", b"{{ template }}", "helm"),
        ("Chart.yaml", b"", "helm"),
        ("values.yaml", b"message: unrelated", None),
        (".github/workflows/test.yml", b"", "ci"),
        (".github/workflows/README.md", b"text", None),
        (".gitlab-ci.yml", b"", "ci"),
        ("Jenkinsfile", b"pipeline {}", "ci"),
        ("template.json", b'{"message":"unrelated"}', None),
        ("config.yaml", b"message: unrelated\n", None),
        ("config.yaml", b"apiVersion: v1\nkind: Pod\n", "kubernetes"),
        ("template.yaml", b"Resources:\n  Example:\n    Type: AWS::S3::Bucket\n", "cloudformation"),
        ("cfn/broken.yaml", b"Resources: [", "cloudformation"),
    ],
)
def test_detection_needs_truthful_path_or_schema_context(path, source, expected):
    assert detect_pack(path, source) == expected


@pytest.mark.parametrize(
    "source",
    [
        b"one: 1\none: 2\n",
        b"one: &alias value\ntwo: *alias\n",
        b"one: &alias [*alias]\n",
        b"one: !!python/object/apply:os.system [echo, synthetic]\n",
        b"one: !Unknown synthetic\n",
        b"<<: {merged: value}\n",
        b"nested: " + b"[" * 110 + b"0" + b"]" * 110,
        b"invalid: \xff\n",
    ],
)
def test_yaml_unknown_alias_duplicate_depth_encoding_and_object_tags_are_rejected(source):
    with pytest.raises(ValueError, match="configuration syntax is unavailable") as error:
        parse_yaml(source)
    assert "synthetic" not in str(error.value)


@pytest.mark.parametrize("source", [b'{"one":1,"one":2}', b'{"one":NaN}', b"one: 1", b"{}\n{}"])
def test_json_is_validated_as_json_before_node_composition(source):
    with pytest.raises(ValueError):
        parse_yaml(source, json_only=True)


def test_cloudformation_intrinsics_are_inert_and_do_not_become_literal_cidr_findings():
    source = b"Resources:\n  Example:\n    Type: AWS::EC2::SecurityGroupIngress\n    Properties:\n      CidrIp: !Ref 0.0.0.0/0\nDescription: !Sub 'private ${name}'\n"
    document = parse_document("cloudformation", source, ".yaml", "cfn/template.yaml")
    assert find_document_signals(document, source) == []
    assert "private" not in repr(document)


def test_kubernetes_boolean_tags_and_documented_container_fields():
    source = b'apiVersion: v1\nkind: Pod\nspec:\n  containers:\n    - name: one\n      securityContext: {privileged: "true"}\n    - name: two\n      securityContext: {privileged: True}\n'
    document = parse_document("kubernetes", source)
    signals = find_document_signals(document, source)
    assert [(value.rule_id, value.line) for value in signals] == [
        ("SEC-KUBERNETES-PRIVILEGED-001", 8)
    ]


def test_kubernetes_list_and_multi_document_counts_are_distinct():
    source = b"apiVersion: v1\nkind: List\nitems:\n  - apiVersion: v1\n    kind: Pod\n    spec:\n      containers: [{name: one, image: sample:1}]\n  - apiVersion: v1\n    kind: ConfigMap\n"
    document = parse_document("kubernetes", source)
    counts = {value.metric_id: value.value for value in measure_document(document, source)}
    assert counts == {
        "infrastructure.documents.count": 1,
        "infrastructure.resources.count": 2,
        "infrastructure.dependencies.count": 1,
    }


def test_helm_values_are_not_chart_dependencies_and_templates_are_not_rendered():
    source = b"dependencies:\n  - repository: http://example.invalid/unused\n"
    document = parse_document("helm", source, ".yaml", "values.yaml")
    assert find_document_signals(document, source) == []
    dependencies = next(
        value
        for value in measure_document(document, source)
        if value.metric_id == "infrastructure.dependencies.count"
    )
    assert dependencies.status == "not_applicable" and dependencies.value is None
    with pytest.raises(ValueError, match="not rendered"):
        parse_document("helm", b"{{ lookup secret }}", ".yaml", "templates/secret.yaml")


def test_terraform_json_counts_resource_instances_and_literal_ranges_without_execution():
    source = b'{"resource":{"aws_security_group":{"one":{"ingress":[{"cidr_blocks":["::/0"]}]}},"synthetic":{"two":{}}},"module":{"one":{"source":"./module"}}}'
    document = parse_document("terraform", source, ".json", "main.tf.json")
    counts = {value.metric_id: value.value for value in measure_document(document, source)}
    assert counts == {
        "infrastructure.documents.count": 1,
        "infrastructure.resources.count": 2,
        "infrastructure.dependencies.count": 1,
    }
    assert [value.rule_id for value in find_document_signals(document, source)] == [
        "SEC-TERRAFORM-PUBLIC-CIDR-001"
    ]


def test_bicep_only_reviews_recognized_network_resource_source_literals():
    source = b"resource sample 'Microsoft.Storage/storageAccounts@2023-01-01' = { properties: { sourceAddressPrefix: '0.0.0.0/0' } }\n"
    document = parse_document("bicep", source)
    assert find_document_signals(document, source) == []


@pytest.mark.parametrize(
    ("pack", "source"),
    [
        ("terraform", 'resource "r" "sample" { cidr_blocks = concat(["0.0.0.0/0"], var.ranges) }'),
        ("terraform", 'resource "r" "sample" { cidr_blocks = {"0.0.0.0/0" = "unused"} }'),
        ("terraform", 'resource "r" "sample" { cidr_blocks = var.enabled ? ["0.0.0.0/0"] : [] }'),
        (
            "bicep",
            "resource r 'Microsoft.Network/networkSecurityGroups@2023-09-01' = { properties: { sourceAddressPrefixes: concat(['0.0.0.0/0'], ranges) } }",
        ),
        (
            "bicep",
            "resource r 'Microsoft.Network/networkSecurityGroups@2023-09-01' = { properties: { sourceAddressPrefixes: { '0.0.0.0/0': 'unused' } } }",
        ),
        (
            "bicep",
            "resource r 'Microsoft.Network/networkSecurityGroups@2023-09-01' = { properties: { sourceAddressPrefixes: enabled ? ['0.0.0.0/0'] : [] } }",
        ),
    ],
)
def test_network_rules_do_not_inspect_descendants_of_computed_settings(pack, source):
    data = source.encode()
    document = parse_document(pack, data)
    assert find_document_signals(document, data) == []


@pytest.mark.parametrize(
    ("pack", "source", "rule_id"),
    [
        (
            "terraform",
            'resource "r" "sample" { cidr_blocks = ["::/0", "10.0.0.0/8"] }',
            "SEC-TERRAFORM-PUBLIC-CIDR-001",
        ),
        (
            "bicep",
            "resource r 'Microsoft.Network/networkSecurityGroups@2023-09-01' = { properties: { sourceAddressPrefixes: ['::/0', '10.0.0.0/8'] } }",
            "SEC-BICEP-PUBLIC-SOURCE-001",
        ),
    ],
)
def test_network_rules_accept_direct_literal_collections(pack, source, rule_id):
    data = source.encode()
    assert [value.rule_id for value in find_document_signals(parse_document(pack, data), data)] == [
        rule_id
    ]


def test_docker_pinned_digest_skips_latest_but_root_in_build_stage_remains_a_candidate():
    source = (
        b"FROM sample:latest@sha256:"
        + b"a" * 64
        + b" AS build\nUSER 0:0\nFROM sample:1\nUSER 10001\n"
    )
    document = parse_document("dockerfile", source)
    assert [(value.rule_id, value.line) for value in find_document_signals(document, source)] == [
        ("SEC-DOCKERFILE-ROOT-001", 2)
    ]


def test_ci_script_counts_do_not_execute_yaml_commands(tmp_path):
    target = tmp_path / "must-not-exist"
    source = f"steps:\n  - script: touch {target}\n  - powershell: Write-Host synthetic\n".encode()
    document = parse_document("ci", source, ".yaml", "azure-pipelines.yaml")
    counts = {value.metric_id: value.value for value in measure_document(document, source)}
    assert counts["infrastructure.commands.count"] == 2
    assert not target.exists()
    assert find_document_signals(document, source) == []


@pytest.mark.parametrize("line_ending", [b"\n", b"\r\n"])
def test_dockerfile_terminal_newline_is_optional_and_preserves_metrics_and_rule_lines(line_ending):
    source = line_ending.join(
        [
            b"# syntax=docker/dockerfile:1",
            b"FROM sample:latest AS build",
            b"USER root",
            b'RUN echo "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE"',
            b"FROM sample:1 AS final",
            b'COPY --from=build ["/artifact", "/app/artifact"]',
            b'ENTRYPOINT ["/app/artifact"]',
        ]
    )
    for data in (source, source + line_ending):
        document = parse_document("dockerfile", data, path="Dockerfile")
        assert {value.metric_id: value.value for value in measure_document(document, data)} == {
            "infrastructure.documents.count": 1,
            "infrastructure.commands.count": 2,
            "infrastructure.dependencies.count": 2,
        }
        assert [(value.rule_id, value.line) for value in find_document_signals(document, data)] == [
            ("SEC-DOCKERFILE-LATEST-001", 2),
            ("SEC-DOCKERFILE-ROOT-001", 3),
        ]
        result = analyze_source("dockerfile", data, path="Dockerfile")
        assert result.status == "completed"
        assert "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE" not in json.dumps(asdict(result))


@pytest.mark.parametrize("terminal", [b"", b"\n", b"\r\n"])
def test_dockerfile_eof_normalization_does_not_hide_malformed_source(terminal, capsys, caplog):
    source = b"FROM sample:latest\nCOPY [PRIVATE_DOCKER_FIXTURE_MARKER" + terminal
    result = analyze_source("dockerfile", source, path="Dockerfile")
    assert result.status == "partial"
    assert result.security is None
    assert all(value.value is None for value in result.metrics if value.status != "not_applicable")
    output = capsys.readouterr()
    assert "PRIVATE_DOCKER_FIXTURE_MARKER" not in (
        json.dumps(asdict(result)) + output.out + output.err + caplog.text
    )
