import json
from dataclasses import asdict
from importlib import import_module
from pathlib import Path

import pytest

from codespyglass.languages.treesitter import parse_source

LANGUAGES = ("ruby", "kotlin", "scala", "bash", "powershell")
FIXTURES = Path(__file__).parents[1] / "fixtures" / "languages"


def _measure(language, source):
    encoded = source.encode()
    root = parse_source(language, encoded)
    return import_module(f"codespyglass.languages.{language}.complexity").measure_functions(
        root, encoded
    )


def _signals(language, source):
    encoded = source.encode()
    root = parse_source(language, encoded)
    return import_module(f"codespyglass.languages.{language}.security").find_signals(root, encoded)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("kind", ("portable", "positive", "negative", "ambiguity", "malformed"))
def test_authored_conformance_expectations(language, kind):
    directory = FIXTURES / language
    cases = json.loads((directory / "conformance.json").read_text())["cases"]
    case = next(value for value in cases if value["kind"] == kind)
    source = (directory / case["path"]).read_bytes()
    if kind == "malformed":
        with pytest.raises(ValueError, match="syntax unavailable"):
            parse_source(language, source)
        return
    root = parse_source(language, source)
    functions = import_module(f"codespyglass.languages.{language}.complexity").measure_functions(
        root, source
    )
    signals = import_module(f"codespyglass.languages.{language}.security").find_signals(
        root, source
    )
    assert [asdict(value) for value in functions] == case["functions"]
    assert [asdict(value) for value in signals] == case["security"]
    assert "SYNTHETIC_LITERAL_MUST_STAY_PRIVATE" not in repr(functions) + repr(signals)


def test_ruby_block_and_lambda_scopes_are_independent():
    values = _measure(
        "ruby",
        "def outer()\n inner = ->(x) { if x then 1 else 0 end }\n [true].each do |x|\n  if x then 1 else 0 end\n end\nend\n",
    )
    assert [(value.cyclomatic, value.nesting) for value in values] == [(1, 0), (2, 1), (2, 1)]


def test_ruby_only_selected_direct_eval_shapes_match():
    source = 'Kernel.eval(value)\nobj.eval(value)\nobj.instance_eval(value)\nobj.instance_eval { 1 }\ntext = "eval(value)"\n'
    assert [value.line for value in _signals("ruby", source)] == [1, 3]


def test_ruby_conditional_expression_and_guarded_match_default():
    values = _measure(
        "ruby",
        "def conditional(x)\n x ? 1 : 0\nend\ndef matched(x,a,b)\n case x\n in value if a && b then value\n in _ then nil\n end\nend\n",
    )
    assert [(value.cyclomatic, value.nesting) for value in values] == [(2, 1), (2, 1)]


def test_shell_arithmetic_conditional_is_a_decision():
    assert _measure("bash", "f() { (( a ? b : c )); }\n")[0].cyclomatic == 2


def test_kotlin_else_if_is_flat_and_consequence_if_is_nested():
    values = _measure(
        "kotlin",
        "fun chain(a: Boolean, b: Boolean) = if(a) 1 else if(b) 2 else 3\nfun nested(a: Boolean,b: Boolean) = if(a) if(b) 1 else 2 else 3\n",
    )
    assert [(value.cyclomatic, value.nesting) for value in values] == [(3, 1), (3, 2)]


def test_kotlin_declarations_lambdas_and_nested_scopes():
    values = _measure(
        "kotlin",
        "interface Named {\n fun value(): Int\n}\nfun outer() {\n val inner = { x: Boolean -> if(x) 1 else 0 }\n}\n",
    )
    assert [(value.cyclomatic, value.nesting) for value in values] == [(1, 0), (2, 1)]


def test_scala_expression_lambda_is_not_counted_in_enclosing_function():
    values = _measure("scala", "def outer() = (x: Boolean) => if(x) 1 else 0\n")
    assert [(value.cyclomatic, value.nesting) for value in values] == [(1, 0), (2, 1)]


def test_scala_catch_cases_count_once_each_and_match_default_is_free():
    values = _measure(
        "scala",
        "def caught() = try work() catch { case e: Exception => 1; case e: Error => 2 }\ndef matched(x: Int) = x match { case 1 => 1; case _ => 0 }\n",
    )
    assert [(value.cyclomatic, value.nesting) for value in values] == [(3, 1), (2, 1)]


@pytest.mark.parametrize("language", ("kotlin", "scala"))
def test_jvm_digest_rule_omits_computed_algorithms_and_safe_literals(language):
    source = 'java.security.MessageDigest.getInstance("SHA-1")\nMessageDigest.getInstance(algorithm)\nMessageDigest.getInstance("SHA-256")\nother.MessageDigest.getInstance("MD5")\n'
    if language == "kotlin":
        source = "fun inspect() {\n" + source + "}\n"
        expected = [2]
    else:
        expected = [1]
    assert [value.line for value in _signals(language, source)] == expected


def test_shell_top_level_control_is_not_a_callable_and_inner_functions_are_independent():
    assert _measure("bash", "if true; then :; fi\n") == []
    values = _measure("bash", "outer() {\n inner() { if true; then :; fi; }\n}\n")
    assert [(value.cyclomatic, value.nesting) for value in values] == [(1, 0), (2, 1)]


def test_shell_logic_case_and_until_use_syntax_not_word_counts():
    values = _measure(
        "bash",
        'f() {\n until false; do :; done\n case "$x" in\n a|b) : ;;\n *) : ;;\n esac\n [[ $a && $b ]]\n}\n',
    )
    assert [(value.cyclomatic, value.nesting) for value in values] == [(4, 1)]
    assert _signals("bash", 'printf "%s" "eval value"\n# eval value\neval "$value"\n')[-1].line == 3


def test_powershell_named_methods_and_script_block_scopes():
    values = _measure(
        "powershell",
        "function Outer {\n $handler = { if($x) { 1 } }\n}\nclass C { [void] M() { if($x) {} } }\n",
    )
    assert [(value.cyclomatic, value.nesting) for value in values] == [(1, 0), (2, 1), (2, 1)]


def test_powershell_case_insensitive_static_evaluation_names():
    source = 'iEx $value\nInvoke-Expression $value\nWrite-Output "Invoke-Expression $value"\n# iex $value\n'
    assert [value.line for value in _signals("powershell", source)] == [1, 2]


def test_powershell_handlers_switch_default_and_else_if():
    source = "function F {\n if($a) {} elseif($b) {}\n try { 1 } catch { 2 }\n switch ($x) {\n 1 { 1 }\n default { 0 }\n }\n}\n"
    values = _measure("powershell", source)
    assert [(value.cyclomatic, value.nesting) for value in values] == [(5, 1)]
