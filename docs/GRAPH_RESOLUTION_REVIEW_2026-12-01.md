# Ainstein graph resolution review — 2026-12-01

## Finding

The current map is a conservative subset of resolved file-to-file calls, not a
complete dependency map. Its sparse appearance does not establish low coupling
or few real connections. The nodes represent files/modules, not individual
functions. This review documents current behavior and proposed follow-ups;
it does not implement additional relationship collection or resolution.

The display semantics and general limits are in [Composition code map](COMPOSITION_GRAPH.md).

## Evidence snapshot

The reviewed saved artifact is
`../codespyglass-output/ainstein-2026-11-30-categories-pnpm/results.json`, relative to
the CodeSpyglass repository root. Its folder name uses the local scan date,
2026-11-30; the recorded run began at `2026-12-01T04:29:52.651988Z` and finished
at `2026-12-01T04:30:38.006705Z` (UTC). The scan ID is
`b4188ca4-c02f-4118-9677-363ab47c1a75`, CodeSpyglass version `0.1.0`, graph contract
`1.1`, with SHA-256
`b0a6491d6482fef2cba579549869291bc36d98e07215656fe80f727059d2ebf1` for the
normalized JSON. Presentation-only report refreshes do not change that evidence.

| Saved or derived measure | Count | Meaning |
|---|---:|---|
| Eligible file/module nodes | 581 | Project-origin imperative source files selected for this map. |
| Parsed files | 581 | All eligible files parsed for collection. |
| Recognized static call sites | 17,052 | Retained syntax matching the collector's supported call-node kinds. |
| Resolved call sites | 1,149 (6.74%) | A target file was identified under the current binding rules. |
| Resolved same-file call sites | 930 | Stored in each node's `internal_calls`; no edge is drawn. |
| Resolved cross-file call sites | 219 (1.28% of observed sites) | Summed weights of all saved links. |
| Directed file-pair links | 89 | Multiple call sites between the same source/target pair share one weighted link. |
| Unresolved call sites | 15,903 (93.26%) | No target file could be assigned under current rules. |
| Nodes participating in saved links | 107 | At least one incoming or outgoing cross-file link. |
| Nodes with no saved links | 474 | Not evidence that these files have no real dependencies. |
| Limited/omitted files and omitted call sites | 0 | Collection caps did not cause this snapshot's sparsity. |

The resolution fractions use the 17,052 recognized call sites as denominator,
not all runtime calls or all possible source relationships. JSX component
references and callback references are outside that denominator. Unresolved
sites also include external library calls whose implementation files are outside
the map. Consequently, the 15,903 unresolved sites must not be interpreted as
15,903 missing internal connections, or as that many potential new edges.

The following breakdown is derived from node `internal_calls` and link weights.
Observed/unresolved counts by language are not stored, so language-specific
resolution rates cannot be calculated from this artifact alone.

| Language | Nodes | Resolved same-file sites | Resolved cross-file sites | File-pair links |
|---|---:|---:|---:|---:|
| TypeScript | 455 | 377 | 126 | 83 |
| JavaScript | 53 | 553 | 89 | 2 |
| C# | 67 | 0 | 4 | 4 |
| Bash / POSIX shell | 6 | 0 | 0 | 0 |
| Total | 581 | 930 | 219 | 89 |

These are source call-site counts, not runtime execution frequency. The
[aggregation code](../src/codespyglass/composition_graph.py#L667) stores same-file
counts separately and combines cross-file calls by directed file pair.

## Confirmed reasons connections are absent

1. **Files are the node unit.** Calls between functions inside one file do not
   connect two graph nodes. A node can contain many functions and internal calls.
   Repeated calls between two files increase edge weight rather than edge count.
2. **React component references are not collected as calls.** The
   [supported syntax kinds](../src/codespyglass/composition_graph.py#L36) and
   [call collector](../src/codespyglass/composition_graph.py#L390) do not include JSX
   element/component nodes. Passing an event handler or other callback as a
   reference is also different from a syntactic invocation at that location.
   Such references are present in Ainstein but do not appear as map edges.
3. **JS/TS import resolution is deliberately narrow.** The
   [import collector](../src/codespyglass/composition_graph.py#L272) accepts relative
   module specifiers only. Configured path aliases, workspace/package imports
   and barrel re-exports are not resolved. The
   [target resolver](../src/codespyglass/composition_graph.py#L470) also requires a
   unique eligible target in the same project. Source inspection confirms
   aliases, package imports and re-exports occur in Ainstein. Generic package
   imports can legitimately refer to external dependencies rather than another
   application module.
4. **C# instance/interface calls are not bound.** The
   [call resolver](../src/codespyglass/composition_graph.py#L545) supports a narrow
   class-qualified static-call case within the same project and namespace.
   It does not infer the concrete implementation behind injected services,
   interface fields or other object instances. Ainstein contains injected
   interface/receiver patterns, so expected controller/service/repository
   connections can be missing even though the files parse successfully.
5. **Other relationships remain outside scope.** Cross-project or cross-language
   calls, HTTP/API relationships, dependency injection, reflection and dynamic
   dispatch are not guessed. Constructor expressions are recognized but
   deliberately unresolved because type/overload binding is unavailable.
   Conservative shadowing rules also decline ambiguous bindings. These limits
   are distinct from a failed parser or collection cap.

The presence of these patterns is confirmed by read-only source inspection.
Their individual contributions to missing internal edges have not been measured;
the current artifact has no unresolved-reason taxonomy or complete semantic
dependency population. No target code, package scripts or builds were executed.

## Separate, narrow export-collection weakness

The current [export collector](../src/codespyglass/composition_graph.py#L326)
registers directly exported function declarations and directly exported callable
variables, but it does not recognize a later `export default identifier;`
statement that refers to an existing top-level callable. Read-only inspection
found five Ainstein TSX files where a top-level callable exists and this separate
default export is not registered.

This is a concrete deterministic collection gap, separate from the harder
instance-dispatch problem. A fix should resolve the exported identifier only
when it uniquely names a supported, unshadowed local declaration. It must retain
ambiguity/reassignment safeguards. No added-edge count is claimed: some consumers
use JSX references that would still require a separate relationship kind, and
other unresolved conditions may also apply. This review does not implement the
fix.

## Proposed follow-up, in priority order

1. **Make completeness visible next to the graph.** Show recognized, resolved,
   same-file, cross-file and unresolved counts with a clear explanation that
   sparse edges do not imply a disconnected application. Add per-language and
   per-module resolution totals and explicit unresolved-reason groups to future
   evidence rather than inferring their distribution from this scan.
2. **Fix explicit export collection.** Cover separately declared default exports
   and reviewed local named exports with positive, negative, shadowed,
   reassigned and ambiguous fixtures. Preserve deterministic, conservative
   binding and do not reinterpret object exports as callable declarations.
3. **Add a clearly labeled file-dependency view.** Deterministic import and React
   component-reference edges would reveal more architectural structure. Keep
   them distinct from resolved call edges in storage, legends, filters and node
   details; an import or component reference is not a confirmed runtime call.
4. **Expand inert JS/TS module resolution.** Review bounded `tsconfig` path/base
   mappings, literal workspace/package metadata and re-export chains. Apply
   cycle, ambiguity, path, file-size and project-scope safeguards. Never execute
   a target's JavaScript configuration, compiler plugins or package scripts.
5. **Design type-aware C# resolution separately.** Instance methods, overloads,
   interfaces and dependency injection need a reviewed semantic-analysis
   contract. Compiler/type information can improve deterministic results, but
   parsing method names or matching class names is insufficient. Keep concrete
   implementation binding, possible interface targets and runtime dispatch
   uncertainty distinguishable. This work remains open.

These proposals extend collection and explanatory coverage. More edges alone
would not be a correctness or quality improvement; each relationship needs a
defined meaning, provenance, coverage limits and contributor fixtures.
