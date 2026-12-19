# C# language pack

The `.cs` extension selects C#. The synthetic `Ambiguous.cs` interface is also valid Java syntax; extension-based detection determines its language and a bodyless signature is not a measured function. Inputs are parsed using the pinned `tree-sitter-c-sharp` 0.23.1 grammar (MIT), with the shared file/deadline limits. No .NET SDK, MSBuild, source generator, project dependency installation, or target code execution is required.

`complexity.py` measures methods with bodies, constructors/destructors, local functions, lambdas, anonymous methods, operators/conversions, and accessors with bodies. Block and arrow bodies use the shared syntax-decision profile: baseline 1 plus each `if`, loop, catch, ternary, nondefault switch section/arm, and `&&`/`||` operator. Unguarded discard `_` switch-expression arms contribute no decision; guarded discard arms contribute one, while the guard expression is excluded. Switches increase nesting; else-if chains retain the initial if's nesting. Nested callables and type bodies have independent scopes. Function length includes declaration and final body lines, comments, and blank lines. Bodyless/auto-accessor declarations and top-level statements are not measured callables.

The pinned grammar accepts the authored constructor/method/lambda/local-function/accessor/switch fixtures. This is syntax coverage, not certification of every C# release or preview feature. Error-recovered syntax is unavailable rather than a zero measurement, except small bounded grammar gaps, which are measured as `recovered` with the affected functions excluded ([parse status](../../../../docs/LANGUAGE_BUNDLE_SPEC.md#parse-status-and-recovered-files)). Null coalescing/conditional access, pattern combinators, catch filters, compiler-generated paths, preprocessor configuration, and expression-bodied properties without explicit accessor declarations are outside the shared profile. Cyclomatic values are syntax proxies rather than a control-flow graph measurement; guard expressions are not semantically analyzed.

`security.py` emits only rule ID and location for these review candidates:

| Rule ID | Parsed shape | Limits |
|---|---|---|
| `SEC-CSHARP-HASH-WEAK-001` | MD5/SHA1 `Create()`/`HashData()`; concrete MD5CryptoServiceProvider, SHA1Managed, or SHA1CryptoServiceProvider constructors | No security-purpose inference or general algorithm-factory evaluation |
| `SEC-CSHARP-BINARYFORMATTER-001` | `new BinaryFormatter(...)` | Construction does not establish deserialization or runtime availability; .NET 9+ in-box behavior differs from legacy runtimes |
| `SEC-CSHARP-PROCESS-START-001` | `Process.Start()` | No shell-use, command-injection, argument, or reachability inference; instance calls are not covered |

Both standard short and fully qualified names match, including `global::`. Using aliases, static imports, compiler symbols, and type resolution are unavailable; names can be shadowed, producing false positives, while wrappers/reflection/aliases can be missed. Comments and string contents cannot themselves trigger rules. No matched names, source excerpts, literals, or arguments are emitted. Counts reflect this narrow rule set and must not be ranked against another language's security count.

All source fixtures were authored synthetically for CodeSpyglass. The conformance cases include positive, negative, malformed, ambiguous, and portable examples with exact expected measurements and signal locations.

References: [C# grammar and license](https://github.com/tree-sitter/tree-sitter-c-sharp), [C# language specification](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/language-specification/), [MD5 guidance CA5351](https://learn.microsoft.com/en-us/dotnet/fundamentals/code-analysis/quality-rules/ca5351), [SHA-1 guidance CA5350](https://learn.microsoft.com/en-us/dotnet/fundamentals/code-analysis/quality-rules/ca5350), [BinaryFormatter guidance](https://learn.microsoft.com/en-us/dotnet/standard/serialization/binaryformatter-security-guide), [Process.Start API](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.process.start).
