# Python pack

Uses the running interpreter's standard-library AST parser, requiring Python 3.11+. UTF-8 `.py`/`.pyi` files up to 2 MiB are accepted when the host grammar can parse them. Newer unsupported syntax is partial. No target import or execution occurs. The parser has no hard deadline; file-size and syntax/recursion handling are current limits.

`complexity.py` implements `syntax-decisions-v1`: baseline one plus if/elif, loops, handlers, conditional expressions, nondefault match arms and boolean AND/OR. A guarded wildcard adds an arm; guard expressions and comprehensions are excluded. Nested functions/lambdas/classes do not inflate parents. Length is the inclusive AST callable span starting at `def`/`lambda`; decorators are excluded. Stub ellipsis bodies count as AST callables, whereas bodyless interfaces in other grammars do not; raw counts/spans need that context. The legacy Python analyzer retains its historical definition separately.

`security.py` adapts eight established rules: eval/exec, pickle loading, subprocess shell=True, os.system/popen, tempfile.mktemp, selected literal TLS disablement, MD5/SHA-1 and PyYAML unsafe/omitted loaders. Each carries its existing primary reference and limitations. Import aliases are recognized; runtime shadowing, reassignment, reachability, dataflow and exploitability are unresolved. Output contains only rule IDs and line numbers.

Fixtures are authored for CodeSpyglass. See the [shared contract](../../../../docs/LANGUAGE_BUNDLE_SPEC.md) and [official AST reference](https://docs.python.org/3/library/ast.html). The parser uses the Python Software Foundation license and adds no grammar distribution dependency.
