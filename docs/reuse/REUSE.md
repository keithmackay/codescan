# Reuse review

This record covers the candidate scripts listed in the implementation plan. The review checked script headers, imports, path/output assumptions, network/data behavior, and license files at each sibling project root. No root-level `LICENSE`, `COPYING`, or `NOTICE` file was found in the reviewed sibling project at review time, so rights to copy their scripts could not be established. CodeSpyglass does not copy or import those scripts.

| Source | Candidate capability | License | Dependencies | Portability | Sensitive assumptions | Decision |
|---|---|---|---|---|---|---|
| `../ssg-project-compass/scripts/analyze_functions.py` | PHP/TypeScript function extraction, complexity, call graph | No sibling-root license file found; do not copy without rights confirmation | Python standard library | Script accepts a root but contains project-specific Symfony/Angular path classification and regex parsing | Repository layout and function syntax; regex body parsing can mismeasure nested syntax | Reimplemented Python complexity with `ast`; defer other languages until a reliable parser and license basis are selected |

## Provenance of CodeSpyglass implementation

The current complexity analyzer uses Python's standard-library AST. Dependency parsing, Git history collection, coverage artifact parsing, identity encryption, OSV-Scanner normalization, and report rendering are CodeSpyglass implementations. The cryptography dependency is declared in `pyproject.toml`; external vulnerability scanning uses a separately installed OSV-Scanner executable. No sibling-project source code or data is bundled.

This is an engineering reuse review, not a legal opinion. Revisit licensing before copying any sibling code.
