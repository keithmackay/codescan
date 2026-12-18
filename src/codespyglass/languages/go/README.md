# Go language pack

Uses the pinned MIT `tree-sitter-go` 0.25.0 grammar for `.go`, without `go build`, module downloads, generators, tests or target execution. A syntax parse does not certify Go versions, types, imports, build tags or platform compatibility.

`complexity.py` measures functions, methods and function literals independently with the shared syntax profile: baseline 1 plus if, for/range, nondefault expression/type switch cases and short-circuit AND/OR. Grouped case alternatives contribute one case; default does not. Else-if retains initial nesting. Select communication cases, defer/go scheduling, panic/recover, implicit compiler flow, macros and build-tag activation are outside the profile. Physical function spans include the declaration and body.

`security.py` recognizes static named import aliases for `crypto/md5`, `crypto/sha1` and `os/exec`. `SEC-GO-HASH-WEAK-001` flags New/Sum calls for review of security purpose (checksums may be legitimate). `SEC-GO-SHELL-001` recognizes Command/CommandContext only when literal sh/bash and literal `-c` arguments explicitly request a shell. Plain exec commands do not imply shell execution. Other shells, escaped/computed literals, dot imports, reassignment, runtime shadowing, wrappers, dataflow and exploitability are unresolved. Output consists only of rule IDs and line locations; command/literal contents are omitted.

Fixtures are CodeSpyglass-authored. References: [grammar/license](https://github.com/tree-sitter/tree-sitter-go), [Go language specification](https://go.dev/ref/spec), [crypto/md5](https://pkg.go.dev/crypto/md5), [os/exec](https://pkg.go.dev/os/exec).
