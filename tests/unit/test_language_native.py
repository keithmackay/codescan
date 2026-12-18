"""Independent native-language semantics beyond exact contributor fixtures."""

import importlib
import json
from dataclasses import asdict
from pathlib import Path

import pytest

from codespyglass.languages.treesitter import parse_source

_LANGUAGES = ("go", "rust", "c", "cpp")
_FIXTURES = Path(__file__).parents[1] / "fixtures" / "languages"


def _analysis(language, source):
    data = source.encode()
    root = parse_source(language, data)
    complexity = importlib.import_module(f"codespyglass.languages.{language}.complexity")
    security = importlib.import_module(f"codespyglass.languages.{language}.security")
    return complexity.measure_functions(root, data), security.find_signals(root, data)


@pytest.mark.parametrize("language", _LANGUAGES)
def test_native_conformance_locations_outputs_and_private_literals(language):
    folder = _FIXTURES / language
    cases = json.loads((folder / "conformance.json").read_text())["cases"]
    for case in cases:
        source = (folder / case["path"]).read_text()
        if case["status"] == "partial":
            with pytest.raises(ValueError):
                _analysis(language, source)
            continue
        functions, signals = _analysis(language, source)
        assert [asdict(item) for item in functions] == case["functions"]
        assert [asdict(item) for item in signals] == case["security"]
        assert "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE" not in repr((functions, signals))


@pytest.mark.parametrize(
    ("language", "source"),
    [
        (
            "c",
            "int f(int x) {if(x>0 && x<10) return 1; else if(x==0 || x==11) return 2; return x & 2;}",
        ),
        (
            "cpp",
            "int f(int x) {if(x>0 and x<10) return 1; else if(x==0 or x==11) return 2; return x & 2;}",
        ),
        (
            "go",
            "package sample\nfunc f(x int) int {if x>0 && x<10 {return 1} else if x==0 || x==11 {return 2};return x & 2}",
        ),
        ("rust", "fn f(x:i32)->i32 {if x>0 && x<10 {1} else if x==0 || x==11 {2} else {x & 2}}"),
    ],
)
def test_else_if_is_not_extra_nesting_and_bitwise_is_not_boolean(language, source):
    functions, _ = _analysis(language, source)
    assert [(item.cyclomatic, item.nesting) for item in functions] == [(5, 1)]


@pytest.mark.parametrize(
    ("language", "source"),
    [
        ("c", "int f(int x){switch(x){case 1:return 1;case 2:return 2;default:return 0;}}"),
        ("cpp", "int f(int x){switch(x){case 1:return 1;case 2:return 2;default:return 0;}}"),
        (
            "go",
            "package sample\nfunc f(x int) int {switch x {case 1:return 1;case 2,3:return 2;default:return 0}}",
        ),
        ("rust", "fn f(x:i32)->i32 {match x {1=>1,2|3=>2,_=>0}}"),
    ],
)
def test_switch_match_default_and_grouped_alternatives(language, source):
    functions, _ = _analysis(language, source)
    assert [(item.cyclomatic, item.nesting) for item in functions] == [(3, 1)]


@pytest.mark.parametrize(
    ("language", "source"),
    [
        ("cpp", "void f(){auto inner=[](bool a){if(a) return 1;return 0;};}"),
        (
            "go",
            "package sample\nfunc f(){inner:=func(a bool) int {if a {return 1};return 0};_ = inner}",
        ),
        ("rust", "fn f(){let inner=|a:bool| {if a {1} else {0}};}"),
    ],
)
def test_nested_lambda_is_independent_of_parent(language, source):
    functions, _ = _analysis(language, source)
    assert [(item.cyclomatic, item.nesting) for item in functions] == [(1, 0), (2, 1)]


def test_rust_guard_expression_excluded_but_guarded_wildcard_is_an_arm():
    source = "fn f(x:i32,a:bool,b:bool)->i32 {match x {1|2=>1,_ if a && b=>2,_=>0}}"
    functions, _ = _analysis("rust", source)
    assert [(item.cyclomatic, item.nesting) for item in functions] == [(3, 1)]


def test_rust_unsafe_and_ffi_are_low_severity_review_boundaries_only():
    source = 'unsafe extern "C" {fn outside();} unsafe fn f(){unsafe {outside();}}'
    _, signals = _analysis("rust", source)
    assert [item.rule_id for item in signals] == [
        "SEC-RUST-FFI-001",
        "SEC-RUST-UNSAFE-001",
        "SEC-RUST-UNSAFE-001",
    ]
    from codespyglass.languages.rust.security import RULES

    assert all(rule.severity == "low" and "vulnerability" in rule.limitation for rule in RULES)


def test_go_import_aliases_and_context_shell_args_are_required():
    source = """package sample
import (hash "crypto/sha1"; command "os/exec")
func f(ctx any, data []byte) {
 hash.Sum(data)
 command.CommandContext(ctx, "/bin/bash", "-c", "echo synthetic")
 command.Command("echo", "-c", "data")
 command.Command("bash", "--version")
}
"""
    _, signals = _analysis("go", source)
    assert [(item.rule_id, item.line) for item in signals] == [
        ("SEC-GO-HASH-WEAK-001", 4),
        ("SEC-GO-SHELL-001", 5),
    ]
    _, unrelated = _analysis("go", 'package sample\nimport "other/md5"\nfunc f(){md5.Sum(value)}')
    assert unrelated == []


@pytest.mark.parametrize("language", ["c", "cpp"])
def test_null_system_probes_are_not_shell_candidates_and_custom_receivers_are_ignored(language):
    nulls = "system(0);system(NULL);" + (
        "std::system(nullptr);::system(0);" if language == "cpp" else ""
    )
    _, signals = _analysis(language, f"void f(){{{nulls}}}")
    assert signals == []
    if language == "cpp":
        _, signals = _analysis(language, "void f(){custom::system(value);object.strcpy(value);}")
        assert signals == []


def test_cpp_constructors_templates_and_range_loop_have_callable_scope():
    source = "template<class T> struct Box {Box(){if(true){}} int f(T values){for(auto v:values){if(v)return 1;}return 0;}};"
    functions, _ = _analysis("cpp", source)
    assert [(item.cyclomatic, item.nesting) for item in functions] == [(2, 1), (3, 2)]


def test_c_function_declarations_and_macro_text_are_not_executable_callables():
    functions, signals = _analysis("c", "#define TEXT system(value)\nint declared(int x);\n")
    assert functions == []
    assert signals == []
