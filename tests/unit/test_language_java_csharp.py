"""Grammar-backed behavior beyond the portable language-pack conformance fixtures."""

import importlib
import json
from dataclasses import asdict
from pathlib import Path

import pytest

from codespyglass.languages.treesitter import parse_source

FIXTURES = Path(__file__).parents[1] / "fixtures" / "languages"


def _measure(language, source):
    data = source.encode()
    root = parse_source(language, data)
    module = importlib.import_module(f"codespyglass.languages.{language}.complexity")
    return module.measure_functions(root, data)


@pytest.mark.parametrize("language", ["java", "csharp"])
def test_conformance_cases_have_exact_locations_and_private_evidence(language):
    folder = FIXTURES / language
    cases = json.loads((folder / "conformance.json").read_text())["cases"]
    complexity = importlib.import_module(f"codespyglass.languages.{language}.complexity")
    security = importlib.import_module(f"codespyglass.languages.{language}.security")
    for case in cases:
        source = (folder / case["path"]).read_bytes()
        if case["status"] == "partial":
            with pytest.raises(ValueError):
                parse_source(language, source)
            continue
        root = parse_source(language, source)
        functions = [asdict(value) for value in complexity.measure_functions(root, source)]
        signals = [asdict(value) for value in security.find_signals(root, source)]
        assert functions == case["functions"], case["name"]
        assert signals == case["security"], case["name"]
        assert "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE" not in repr((functions, signals))


@pytest.mark.parametrize("language", ["java", "csharp"])
def test_else_if_chain_stays_at_same_nesting_and_boolean_only_uses_short_circuit(language):
    source = "class S { int F(int x) { if(x>0 && x<10) return 1; else if(x==0 || x==11) return 2; return x & 2; } }"
    metrics = _measure(language, source)
    assert len(metrics) == 1
    assert metrics[0].cyclomatic == 5
    assert metrics[0].nesting == 1


@pytest.mark.parametrize(
    ("language", "source"),
    [
        ("java", "class S { S() {if(true){}} void F(){ Runnable r = () -> {if(true){}}; } }"),
        (
            "csharp",
            "class S { S() {if(true){}} void F(){ System.Action r = () => {if(true){}}; } }",
        ),
    ],
)
def test_constructor_and_nested_callable_scopes_are_measured_independently(language, source):
    metrics = _measure(language, source)
    assert [(m.cyclomatic, m.nesting) for m in metrics] == [(2, 1), (1, 0), (2, 1)]


@pytest.mark.parametrize(
    ("language", "source"),
    [
        (
            "java",
            "class S { int F(int x){switch(x){case 1: return 1; case 2,3: return 2; default:return 0;}} }",
        ),
        (
            "csharp",
            "class S { int F(int x){switch(x){case 1: return 1; case 2: return 2; default:return 0;}} }",
        ),
        ("csharp", "class S { int F(int x) => x switch {1 => 1, 2 => 2, _ => 0}; }"),
    ],
)
def test_switch_default_does_not_count_as_a_decision(language, source):
    metrics = _measure(language, source)
    assert [(m.cyclomatic, m.nesting) for m in metrics] == [(3, 1)]


def test_java_record_compact_constructor_and_method_scopes():
    source = "record S(int x) { S {if(x<0) throw new IllegalArgumentException();} int F(){return x>0 ? 1 : 0;} }"
    assert [(m.cyclomatic, m.nesting) for m in _measure("java", source)] == [(2, 1), (2, 1)]


def test_csharp_local_functions_accessors_and_null_coalescing():
    source = "class S { int F() {int Local(int x) => x>0 ? 1 : 0; return 0;} int P {get {if(true) return 1; return 0;}} string G(string x) => x ?? string.Empty; }"
    assert [(m.cyclomatic, m.nesting) for m in _measure("csharp", source)] == [
        (1, 0),
        (2, 1),
        (2, 1),
        (1, 0),
    ]


@pytest.mark.parametrize(
    ("language", "source", "expected"),
    [
        (
            "java",
            'class S { void F(){java.security.MessageDigest.getInstance("sHa-1"); java.lang.Runtime.getRuntime().exec(command); new java.io.ObjectInputStream(input);}}',
            {
                "SEC-JAVA-HASH-WEAK-001",
                "SEC-JAVA-RUNTIME-EXEC-001",
                "SEC-JAVA-OBJECTINPUTSTREAM-001",
            },
        ),
        (
            "csharp",
            "class S {void F(){global::System.Security.Cryptography.SHA1.HashData(input); System.Diagnostics.Process.Start(command); new System.Runtime.Serialization.Formatters.Binary.BinaryFormatter();}}",
            {
                "SEC-CSHARP-HASH-WEAK-001",
                "SEC-CSHARP-PROCESS-START-001",
                "SEC-CSHARP-BINARYFORMATTER-001",
            },
        ),
    ],
)
def test_security_recognizes_fully_qualified_shapes_without_emitting_arguments(
    language, source, expected
):
    data = source.encode()
    root = parse_source(language, data)
    module = importlib.import_module(f"codespyglass.languages.{language}.security")
    signals = module.find_signals(root, data)
    assert {signal.rule_id for signal in signals} == expected
    assert "command" not in repr(signals)
    assert "input" not in repr(signals)
