"""Authored PHP syntax fixtures and boundary cases; never invoke a PHP runtime."""

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from codespyglass.languages.base import FunctionMetric, SecuritySignal
from codespyglass.languages.php.complexity import measure_functions
from codespyglass.languages.php.security import RULES, find_signals
from codespyglass.languages.treesitter import parse_source

FIXTURES = Path(__file__).parents[1] / "fixtures" / "languages" / "php"
CASES = json.loads((FIXTURES / "conformance.json").read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_php_conformance_cases(case):
    source = (FIXTURES / case["path"]).read_bytes()
    if case["status"] == "partial":
        with pytest.raises(ValueError, match="source syntax unavailable"):
            parse_source("php", source, ".php")
        return
    root = parse_source("php", source, ".php")
    assert [asdict(item) for item in measure_functions(root, source)] == case["functions"]
    assert [asdict(item) for item in find_signals(root, source)] == case["security"]


def test_php_nested_callables_and_else_if_chains_have_independent_scopes():
    source = b"""<?php
function outer($value) {
    if ($value) {} elseif ($value) {} else if ($value) {}
    $closure = function ($x) { if ($x) { return 1; } return 0; };
    $arrow = fn ($x) => $x ? 1 : 0;
    return $value;
}
class Demo {
    public function method($value) { return $value ?? 0; }
    abstract public function missing();
}
"""
    assert measure_functions(parse_source("php", source), source) == [
        FunctionMetric(2, 7, 4, 1),
        FunctionMetric(4, 4, 2, 1),
        FunctionMetric(5, 5, 2, 1),
        FunctionMetric(9, 9, 1, 0),
    ]


def test_php_all_loop_forms_handlers_cases_and_short_circuit_operators():
    source = b"""<?php
function branches($value, $items) {
    for ($i = 0; $i < 1; $i++) {}
    while ($value) {}
    do {} while ($value);
    foreach ($items as $item) {}
    try { work(); } catch (Exception $error) {}
    switch ($value) { case 1: break; case 2: break; default: break; }
    $other = $value and $items or $items;
    $another = $value && $items || $items;
    $neither = $value xor $items;
    return match ($value) { 1, 2 => 3, default => 0 };
}
"""
    # 1 + 4 loops + catch + 2 case labels + 4 boolean operators + 1 match arm.
    assert measure_functions(parse_source("php", source), source) == [FunctionMetric(2, 13, 13, 1)]


def test_php_security_case_insensitive_global_calls_and_literal_privacy():
    source = b"""<?php
EVAL('1 + 1;');
\\UnSerialize('b:0;');
\\SHELL_EXEC('codespyglass-private-marker');
"""
    root = parse_source("php", source)
    signals = find_signals(root, source)
    assert signals == [
        SecuritySignal("SEC-PHP-DYNAMIC-EXEC-001", 2),
        SecuritySignal("SEC-PHP-UNSERIALIZE-001", 3),
        SecuritySignal("SEC-PHP-SHELL-EXEC-001", 4),
    ]
    assert "codespyglass-private-marker" not in repr(signals)
    assert {signal.rule_id for signal in signals} == {rule.id for rule in RULES}
    assert all(rule.reference.startswith("https://www.php.net/") for rule in RULES)
    assert all("Syntax only" in rule.limitation for rule in RULES)


def test_php_comments_strings_heredoc_and_tagless_template_are_not_calls():
    source = b"""<?php
// eval('1;');
$string = "unserialize('b:0;')";
$text = <<<'EXAMPLE'
shell_exec('codespyglass-example');
EXAMPLE;
"""
    assert find_signals(parse_source("php", source), source) == []
    template = b"eval('1;'); unserialize('b:0;'); shell_exec('codespyglass-example');"
    root = parse_source("php", template)
    assert find_signals(root, template) == []
    assert measure_functions(root, template) == []
