# Composition code map

The Composition section includes an interactive D3 map of source files/modules.
A file is the initial structural proxy for a functional grouping; the map does
not infer business capabilities. Application colors use the same deepest,
nonoverlapping project boundaries as the composition tables.

## Sizes and connections

Diameters follow nonblank physical LOC continuously, replacing the original
seven rank sizes. With `M` the largest eligible file's LOC, the base diameter
is `max(32, 160 * LOC / M)` CSS pixels. An all-zero/empty scan has a zero scale
and a 32-pixel floor. Equal LOC always gives equal diameter; above the floor,
twice the LOC gives twice the diameter. Filtering preserves the whole scan's
scale. Size describes code volume and does not establish complexity.

The complete displayed graph fits inside the viewing window initially and on
reset/resize. A deterministic force-directed layout keeps application modules
in separate areas, using call links, repulsion and collision spacing to improve
readability. The overview can shrink nodes below their 32-pixel base diameter;
zoom in, use the file tree/table or select with the keyboard to inspect small
modules. Both zoom-in and zoom-out remain available around the fitted view.
Fitting the graph supersedes the earlier minimum on-screen overview size.

Each directed JSON link counts recognized static call sites from one file to
another. A repeated call on two source lines counts twice, while a call inside
a loop counts once. The map combines both directions into one line; a square
root scale maps combined counts to increasing stroke widths. Dark slate edges
remain visible while zooming. Links meet circle boundaries, and selection can
emphasize the chosen module's connections. Force-directed spacing reduces
crossings but cannot guarantee a crossing-free arbitrary graph. Nodes have no
visible text labels; select one for
its role, LOC, recognized function/method count and separate incoming/outgoing
module lists. Role descriptions are deterministic filename/path clues, explicitly
labeled as inferred; behavior has not been verified. Function/method counts are
measured when supplied by the language analyzer, otherwise unavailable.
File details and the table preserve incoming and outgoing counts. Resolved same-file calls are
stored as `internal_calls` on the node and do not create a self-loop.

Imports alone are not calls. Counts do not measure runtime invocation frequency,
network traffic, reachability, code quality or risk. A disconnected node can
still participate in dynamic, external or unsupported calls.

## Coverage and limits

Nodes cover project-origin imperative source files already selected by language
analysis. Generated/vendor files, SQL, infrastructure, binary and other inventory
remain in the composition tables and are excluded from this graph's LOC scale.
Project origin is a path heuristic, not verified authorship. Files whose call
analysis fails remain visible as nodes; coverage distinguishes their missing
call evidence.

The complete file tree retains known format, purpose/origin category and the
classification basis for unmapped files, including generated artifacts and
dependency metadata. Its inventory totals remain broader than the graph's
project-source eligibility and do not imply call-analysis coverage.

Resolution supports explicit Python imports, relative JavaScript/TypeScript
imports and selected unambiguous class-qualified static calls in Java, C# and
PHP within the same project/namespace. Recognized local direct calls contribute
internal counts. The remaining imperative parsers supply syntax-call candidates
with more limited binding resolution. No cross-language or cross-project name
guessing is performed. Re-exports, configured module aliases, dependency
injection, instance dispatch, reflection and runtime resolution remain unresolved.
Inspect the graph's saved limitations for the exact implemented coverage.

Source collection never imports or executes target code. POSIX reads use no-follow
component opens; Windows reads reject leaf reparse points and verify the final
opened handle’s path before reading. Unsupported platforms report missing graph
coverage. Collection
is bounded to 2 MiB per file, 10,000 calls per file and 500,000 syntax nodes per
file, plus three adjustable caps:

| Cap | Default | Option | Range |
| --- | --- | --- | --- |
| Graphed files (nodes) | 25,000 | `--graph-max-nodes N` | 1 to 200,000 |
| Total source bytes read | 1 GiB | `--graph-max-bytes SIZE` (`512M`, `2G`, or bytes) | 1 byte to 16 GiB |
| Retained call sites | 10,000,000 | `--graph-max-call-sites N` | 1 to 50,000,000 |

The defaults are sized so the first-party source of a repository of about 20,000
source files fits. On a synthetic fixture of 20,000 Python and TypeScript files
(267 MiB, 720 call sites per file, far denser than typical code), an uncapped build
(14.4 million call sites) took 290 seconds and peaked at 1.35 GB RSS: about 14 ms per
file, 20 microseconds and 90 bytes of peak RSS per retained call site. Source bytes are
not retained after a file is parsed, so the call-site cap is what bounds memory and
time; the byte cap bounds the read. With the defaults, the same fixture took 123
seconds and peaked at 972 MiB RSS; all 20,000 files were graphed and the 10,000,000
call-site cap was reached after 13,889 files, whose calls were kept. Typical source
has far fewer call sites per file, so a ~17,000-file repository fits under the
defaults.

When the file cap applies, files are kept in this order, so the cap drops the least
important files first: production first-party source, then first-party tests (test
directories and test-file naming patterns), then files the inventory classifies as
generated/build or third-party. A graphed file past the byte or call-site cap, or
over the per-file size cap, is a node without call links and is counted as never
read, by cause. A file that was read but could not be parsed (syntax the parser could
not recover, invalid UTF-8 or NUL bytes) is counted separately. Call collection uses
the tree-sitter tolerant parser when the parser module provides
`parse_source_tolerant`, so a local syntax error does not discard a file's other
calls; until then the strict parser is used and a file the language pack already
failed to parse is counted as read but not parsed. The `composition_graph` analyzer
message and `coverage` record each cap and each count. When a cap is reached, the
total number of omitted calls is unknown, not zero.

The visual map shows at most 1,000 matching nodes and 3,000 links. Application and
text filters let readers inspect smaller areas; the paginated file table retains
all collected nodes. Node details show up to 60 strongest connections; complete
links remain in JSON and the full-evidence browser. Visual limits never silently
change the saved graph or its LOC scale.

## Mekko view

Use the Show Mekko button immediately left of Zoom in to switch views without
changing the underlying scan. In Mekko mode the same button reads Show node graph;
Zoom in, Zoom out and Fit full graph are hidden. Returning to the node graph
restores those controls, fits the graph and resets tree expansion to match the
Application / project dropdown. Both views share application colors, module filters, the file
tree and selection details. The Mekko uses all matching mapped modules as its
denominator, including modules whose call evidence is incomplete. Unmapped
inventory remains in the tree and does not contribute chart area.

Each application's column width equals its share of matching mapped LOC.
Within that column, a file's segment height equals its share of the application's
LOC. Segment area therefore equals the file's share of total matching mapped LOC.
Zero-LOC files have no area; tiny files are not enlarged into misleading shares.
Use the tree/table to select files too small to target in the chart. For large
inputs, the chart keeps a bounded number of individual file rectangles and sums
remaining files into explicitly labeled per-application Other segments without
losing LOC. Those aggregates are context, not invented modules or call nodes.

## Project file tree

The adjacent file tree includes every inventoried file, including generated,
unsupported and binary files. Tree connector lines and mapped file rows use the
same application colors as graph circles. Unmapped files have a separate marker
and explanation; their presence never implies that calls were analyzed.

Selecting an Application / project clears the tree search, opens its exact
folder and ancestors, and closes other branches without hiding their inventory.
All applications and Shared / root reset folder branches to collapsed. A selected
project beyond a 100-entry sibling page is brought into view without expanding
all preceding siblings. Returning from Mekko repeats this scope reset, discarding
unrelated folders the reader opened while in the other view.

Folders use native, keyboard-operable disclosures and load their children on
first expansion. Large sibling lists are paged locally. A separate tree search
finds files by path. Selecting a mapped file opens its module details and reveals
and centers the corresponding graph node; selecting an unmapped file shows its
inventory facts and explains the missing call evidence. Graph filters, display
caps and source-analysis failures never silently remove inventoried tree files.

The graph's `inventory_files` stores the full path-sorted hierarchy input. The
tree is constructed using path segments, with the same deepest project ownership
as the Composition tables. It remains available for projects without mapped
source files and when call-graph collection fails.

## Offline use and accessibility

D3 7.9.0 and its ISC license are bundled locally with upstream provenance in
`src/codespyglass/renderers/vendor/`. The report embeds the library and graph data;
opening it causes no CDN requests. The application color legend appears directly
below the section heading, above the tree and graph. A deterministic force-directed
overview fits the available window; zoom and file selection provide closer views.
The graph has one node Tab stop; arrow keys,
Home and End move between nodes and recenter the view, Enter/Space opens details,
and Tab leaves the graph.
Native filters, zoom buttons, keyboard-selectable nodes,
file details and a searchable paginated table provide alternatives to pointer
interaction. The static composition tables remain available without JavaScript.
Automated browser checks do not replace manual screen-reader acceptance.

`composition_graph_contract_version: "1.1"` and `composition_graph` in
`results.json` retain all collected nodes, directional links, coverage and
limitations. Older scans have a null/missing graph and ask the reader to rerun.
Loading another JSON into the evidence browser changes that browser only; the
Composition map continues to describe the report's original embedded scan.

## Determinism and possible grouping

Nodes are already files/modules. Inventory LOC, conservative static call
resolution, proportional diameters and force-directed coordinates use fixed rules;
the same evidence with the same tool/parser versions produces the same graph.
Stable code-unit path ordering and the bundled D3 version remove locale-driven
layout variation. No language model creates nodes, connections or role text.
Run timestamps/IDs and later advisory/history updates can change the surrounding
report independently of the code graph.

Deterministic does not mean complete: instance dispatch, reflection, framework
configuration and cross-language/API calls still require more evidence. Even a
repeatable filename-based role description can be wrong.

A possible follow-up is optional grouping of strongly connected files using a
fixed graph algorithm. Such groups would represent observed call cycles, with
LOC and boundary calls summed and member files retained for drilldown; they
would not automatically establish business capabilities. Grouping is not enabled
by this revision and would inherit the call collector's coverage limits.
