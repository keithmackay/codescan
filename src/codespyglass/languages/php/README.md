# PHP language pack

The pack parses tagged `.php` files, including mixed PHP/HTML templates, using
`tree-sitter-php` 0.24.1 through CodeSpyglass's bounded shared parser. It never invokes
PHP, Composer, or project code. Fixtures are authored for CodeSpyglass and contain
inert examples. Positive/negative source fixtures use `.php.txt` with an explicit
`.php` parser suffix; executable fixture files were unexpectedly removed by the
local environment during development, and the cause was not established.

## Metrics

`complexity.cyclomatic.syntax` is a syntax proxy: one per callable, plus each
`if`/`elseif`, `for`/`foreach`/`while`/`do`, catch clause, conditional expression,
nondefault switch case, nondefault match arm, and short-circuit `&&`, `||`, `and`,
or `or` operator. A match arm with several comma-separated alternatives counts
once. Default arms, `xor`, null coalescing, optional access, comments, and literal
text do not add decisions. This is not a control-flow-graph measurement.

Functions, concrete methods, closures, and arrows are measured independently.
Abstract signatures are omitted. Nested callable/class decisions do not belong
to the enclosing callable. Function length is the inclusive physical span;
blank/comment lines count. Maximum control nesting includes conditionals,
loops, catches, switch/match, and ternaries; `elseif` and `else if` continue their
chain at the original depth. File-level control flow is outside callable metrics.

The three security rules report syntax candidates with rule ID and line only:

| Rule | Recognition | Limits |
|---|---|---|
| `SEC-PHP-DYNAMIC-EXEC-001` | Case-insensitive `eval()` construct | No input trust or flow analysis. |
| `SEC-PHP-UNSERIALIZE-001` | Unqualified or explicitly global `unserialize()` call | Options do not prove untrusted input safe; aliases and namespace resolution are not followed. |
| `SEC-PHP-SHELL-EXEC-001` | Unqualified/explicitly global `shell_exec()` call or backtick execution expression | Other process APIs and command construction are outside the rule. |

First-class callable creation (`unserialize(...)`), member/static calls, variable
calls, unrelated qualified names, comments, strings, and inline HTML do not
match. Unqualified calls may resolve to user-defined namespaced functions;
findings describe API candidates rather than proven vulnerable behavior.

## Applicability and unknowns

Fixtures exercise PHP 8 syntax including match, arrows, and first-class callable
creation; they do not certify full PHP-version or runtime semantic validation.
The grammar accepts some syntactically shaped programs that PHP itself would
reject semantically. Files without PHP opening tags are template text and have
no PHP callable or call measurements. Short-open-tag handling follows the
grammar rather than a target runtime's configuration. Unsupported/malformed
syntax causes a partial file result rather than measurements from an
error-recovered tree, except small bounded grammar gaps, which are measured as
`recovered` with the affected functions excluded ([parse status](../../../../docs/LANGUAGE_BUNDLE_SPEC.md#parse-status-and-recovered-files)). Source excerpts, identifiers, literal arguments, secrets,
and parser error text are absent from metric records.

References: [grammar and license](https://github.com/tree-sitter/tree-sitter-php),
[eval](https://www.php.net/manual/en/function.eval.php),
[unserialize](https://www.php.net/manual/en/function.unserialize.php),
[execution operator](https://www.php.net/manual/en/language.operators.execution.php),
[arrow functions](https://www.php.net/manual/en/functions.arrow.php), and
[match](https://www.php.net/manual/en/control-structures.match.php).

Run the shared language-pack validator and `pytest tests/unit/test_language_php.py`
from the repository root. Conformance expectations live in
`tests/fixtures/languages/php/conformance.json`.
