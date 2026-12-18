# Kotlin pack

`.kt` and `.kts` select the pinned MIT `tree-sitter-kotlin` 1.1.0 grammar. Methods/functions, lambdas, anonymous functions, explicit secondary constructor/accessor bodies are eligible; signatures and implicit/generated primary-constructor code are not callable bodies. Top-level script expressions do not get function metrics. The declared syntax profile includes if/else-if, loops, catch blocks, nondefault when entries and &&/||. Else-if is flat; a consequent nested if increases depth. Elvis/safe-call operators, implicit coroutine/compiler paths and semantic type resolution are excluded.

The pinned grammar accepts the authored declaration, script, lambda, when and catch fixtures. It rejects some otherwise plausible compact declarations (for example bodyless interface members without a newline/terminator); those files stay partial. This is not all-version Kotlin certification.

`SEC-KOTLIN-HASH-WEAK-001` detects short/fully-qualified Java MessageDigest.getInstance with a literal MD5/SHA-1 first argument. Computed algorithms, aliases, reflective/type resolution and security purpose are unavailable; names can be shadowed and checksums may be legitimate.

References: [Kotlin grammar/license](https://github.com/tree-sitter-grammars/tree-sitter-kotlin), [Kotlin declarations](https://kotlinlang.org/spec/declarations.html), [MessageDigest API](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/security/MessageDigest.html).


All fixtures are authored synthetically for CodeSpyglass and are parsed, never run. Shared baseline: 1 plus supported if/loop/handler/conditional/case and logical AND/OR syntax, inclusive callable span, maximum control nesting. The portable fixture independently asserts complexity **5**, nesting **3**. Nested callable/type scopes do not inflate enclosing callables; guard expressions and implicit iteration are excluded. Comments/literals cannot themselves trigger a security rule. Security candidate counts describe selected syntax only, without taint, exploitability, runtime behavior or comparative risk claims. Output contains numeric spans/counts and rule IDs/lines, never source/identifier/argument text.

UTF-8 inputs are capped at 2 MiB and parsed with the shared cooperative two-second Tree-sitter deadline. Error-recovered, unsupported or malformed syntax is unavailable, not zero. Grammar acceptance does not certify an interpreter/compiler version. No project code, build, dependency manager, interpreter or configuration is executed. See the [pack contract](../../../../docs/LANGUAGE_BUNDLE_SPEC.md) and [metric standards](../../../../docs/METRIC_STANDARDS.md).
