"""Bounded static call-site graph for the report's file/module composition map.

Only bindings supported by this collector become edges. Unresolved calls remain
explicit coverage, rather than creating plausible-looking architecture links.
Source identifiers are transient and never included in the returned artifact.
"""

from __future__ import annotations

import ast
import os
import posixpath
import re
import stat
from collections import Counter, defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from tree_sitter import Node

from codespyglass.analyzers.inventory import FileInventory
from codespyglass.file_classification import classification_fields, classify_file
from codespyglass.languages.runner import MAX_SOURCE_BYTES, SourceAnalysis
from codespyglass.languages.treesitter import parse_source, text, walk

MAX_GRAPH_FILES = 10_000
MAX_TOTAL_BYTES = 128 * 1024 * 1024
MAX_CALL_SITES = 200_000
MAX_FILE_CALL_SITES = 10_000
MAX_SYNTAX_NODES = 500_000
MINIMUM_DIAMETER = 32
REFERENCE_MAXIMUM_DIAMETER = 160
_JS = {"javascript", "typescript"}
_CALL_TYPES = {
    "call_expression",
    "invocation_expression",
    "method_invocation",
    "function_call_expression",
    "scoped_call_expression",
    "member_call_expression",
    "nullsafe_member_call_expression",
    "call",
    "command",
    "new_expression",
    "object_creation_expression",
}
_FUNCTION_TYPES = {
    "function_declaration",
    "generator_function_declaration",
    "function_definition",
    "method_declaration",
    "method_definition",
    "function_item",
}


@dataclass
class _Unit:
    path: str
    language: str
    project: str
    project_path: str
    symbols: Counter[str] = field(default_factory=Counter)
    exports: set[str] = field(default_factory=set)
    bindings: dict[str, tuple[str, str]] = field(default_factory=dict)
    shadowed: set[str] = field(default_factory=set)
    calls: list[tuple[str, ...]] = field(default_factory=list)
    namespace: str = ""
    ambiguous_namespace: bool = False
    static_symbols: set[str] = field(default_factory=set)
    limited: bool = False
    parsed: bool = False


def assign_node_sizes(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    """Use linear LOC diameters above a common minimum; never rank or quantize."""
    maximum = max((node["loc"] for node in nodes), default=0)
    scale = REFERENCE_MAXIMUM_DIAMETER / maximum if maximum else 0.0
    for node in nodes:
        node.pop("septile", None)
        node["diameter"] = max(MINIMUM_DIAMETER, node["loc"] * scale)
    return {
        "method": "linear_diameter",
        "minimum_diameter": MINIMUM_DIAMETER,
        "reference_maximum_diameter": REFERENCE_MAXIMUM_DIAMETER,
        "loc_to_diameter": scale,
        "unit": "css_px_at_base_zoom",
    }


def module_purpose(path: str) -> dict[str, str]:
    """Offer a bounded filename/path clue, never a verified behavior summary."""
    stem = PurePosixPath(path).stem
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", stem)
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", spaced)
    words = re.findall(r"[^\W_]+", spaced, re.UNICODE)
    name = " ".join(words)[:120].strip() or "this module"
    tokens = {word.casefold() for word in words}
    folders = {part.casefold() for part in PurePosixPath(path).parts[:-1]}
    roles = (
        ({"test", "tests", "spec", "specs"}, "Automated checks for {name}."),
        (
            {"auth", "authentication", "authorization", "login", "session", "sessions"},
            "Authentication, session or access-control logic for {name}.",
        ),
        (
            {"controller", "controllers", "route", "routes", "router", "routers", "endpoint"},
            "Request routing or API handling for {name}.",
        ),
        (
            {"repository", "repositories", "dao", "database", "persistence"},
            "Data storage and retrieval for {name}.",
        ),
        (
            {"component", "components", "view", "views", "page", "pages", "widget"},
            "User-interface presentation or interaction for {name}.",
        ),
        ({"model", "models", "entity", "entities", "schema"}, "Data definitions for {name}."),
        ({"service", "services"}, "Application service logic for {name}."),
        ({"client", "clients", "adapter", "adapters"}, "External-system integration for {name}."),
        (
            {"main", "index", "program", "startup", "bootstrap"},
            "Application startup or entry-point logic.",
        ),
        (
            {"agent", "agents", "worker", "workers", "job", "jobs"},
            "Automation or background processing for {name}.",
        ),
        ({"util", "utils", "helper", "helpers"}, "Shared helper logic for {name}."),
    )
    # Prefer the filename over a broad parent directory such as models/ or services/.
    template = next((text for clues, text in roles if tokens & clues), None)
    if template is None:
        template = next((text for clues, text in roles if folders & clues), None)
    summary = (template or "General module logic for {name}.").format(name=name)
    return {"summary": summary, "basis": "path_heuristic", "confidence": "low"}


def _read_source(root: Path, relative: str, max_bytes: int | None = None) -> bytes:
    """Open every path component without following links, including parent races.

    At most ``max_bytes + 1`` bytes (default: the source-file limit) are read so callers
    can detect oversized files.
    """
    if max_bytes is None:
        max_bytes = MAX_SOURCE_BYTES
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts or not path.parts or "\\" in relative:
        raise OSError("invalid source path")
    # dir_fd traversal prevents a parent being swapped for a symlink after a check.
    if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
        flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
        directory = os.open(root, flags | getattr(os, "O_DIRECTORY", 0))
        try:
            for part in path.parts[:-1]:
                child = os.open(part, flags | getattr(os, "O_DIRECTORY", 0), dir_fd=directory)
                os.close(directory)
                directory = child
            descriptor = os.open(path.parts[-1], flags, dir_fd=directory)
            with os.fdopen(descriptor, "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise OSError("source is not regular")
                return stream.read(max_bytes + 1)
        finally:
            os.close(directory)
    if os.name == "nt":
        from codespyglass.windows_files import read_windows_regular_file

        return read_windows_regular_file(root, relative, max_bytes)
    # On platforms without verified source opens, decline graph collection.
    raise OSError("safe graph source reads are unsupported on this platform")


def _parts(node: ast.AST) -> tuple[str, ...]:
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        parent = _parts(node.value)
        return (*parent, node.attr) if parent else ()
    return ()


def _python(unit: _Unit, source: bytes) -> None:
    tree = ast.parse(source.decode("utf-8-sig"))
    binding_counts: Counter[str] = Counter()
    for statement in tree.body:
        if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            unit.symbols[statement.name] += 1
        elif isinstance(statement, ast.Import):
            for alias in statement.names:
                name = alias.asname or alias.name.split(".")[0]
                unit.bindings[name] = (alias.name if alias.asname else name, "*")
                binding_counts[name] += 1
        elif isinstance(statement, ast.ImportFrom):
            module = "." * statement.level + (statement.module or "")
            for alias in statement.names:
                name = alias.asname or alias.name
                unit.bindings[name] = (module, alias.name)
                binding_counts[name] += 1
    for count, node in enumerate(ast.walk(tree)):
        if count >= MAX_SYNTAX_NODES:
            unit.limited = True
            break
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store | ast.Del):
            unit.shadowed.add(node.id)
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store | ast.Del):
            parts = _parts(node)
            if parts:
                unit.shadowed.add(parts[0])
        elif isinstance(node, ast.arg):
            unit.shadowed.add(node.arg)
        elif isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar) and node.name:
            unit.shadowed.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            unit.shadowed.add(node.rest)
        elif isinstance(node, ast.Call):
            if len(unit.calls) >= MAX_FILE_CALL_SITES:
                unit.limited = True
                break
            unit.calls.append(_parts(node.func))
        # Nested declarations can shadow top-level functions/imports too.
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            if node not in tree.body:
                unit.shadowed.add(node.name)
        elif isinstance(node, ast.Import | ast.ImportFrom) and node not in tree.body:
            for alias in node.names:
                unit.shadowed.add(alias.asname or alias.name.split(".")[0])
    unit.shadowed.update(name for name, count in binding_counts.items() if count > 1)
    unit.shadowed.update(unit.symbols.keys() & unit.bindings.keys())
    if "*" in unit.bindings:
        unit.shadowed.update(unit.symbols)
        unit.shadowed.update(unit.bindings)


def _identifier(node: Node | None, source: bytes) -> str:
    return text(node, source) if node is not None else ""


def _binding_names(node: Node | None, source: bytes) -> set[str]:
    if node is None:
        return set()
    return {
        text(child, source)
        for child in walk(node)
        if child.type
        in {
            "identifier",
            "shorthand_property_identifier_pattern",
            "shorthand_property_identifier",
            "variable_name",
        }
    }


def _target(node: Node | None, source: bytes) -> tuple[str, ...]:
    if node is None:
        return ()
    value = text(node, source)
    # Deliberately reject indexing, computed names, calls, interpolation and pointers.
    if re.fullmatch(r"[\w$]+(?:(?:\.|::|\\)[\w$]+)*", value, re.UNICODE):
        return tuple(re.split(r"\.|::|\\", value))
    return ()


def _top_level(node: Node) -> bool:
    parent = node.parent
    while parent is not None:
        if parent.type in _FUNCTION_TYPES | {
            "class_declaration",
            "class_definition",
            "class",
            "object_declaration",
        }:
            return False
        parent = parent.parent
    return True


def _js_import(unit: _Unit, node: Node, source: bytes) -> None:
    source_node = node.child_by_field_name("source")
    if source_node is None:
        return
    raw = text(source_node, source)
    if len(raw) < 2 or raw[0] not in "\"'" or "\\" in raw:
        return
    module = raw[1:-1]
    if not module.startswith("."):
        return
    for child in walk(node):
        if child.type == "import_specifier":
            name = _identifier(child.child_by_field_name("name"), source)
            alias = _identifier(child.child_by_field_name("alias"), source) or name
            if alias in unit.bindings:
                unit.shadowed.add(alias)
            unit.bindings[alias] = (module, name)
        elif child.type == "namespace_import":
            name = _identifier(next(iter(child.named_children), None), source)
            unit.bindings[name] = (module, "*")
        elif child.type == "import_clause":
            for value in child.named_children:
                if value.type == "identifier":
                    unit.bindings[text(value, source)] = (module, "default")


def _treesitter(unit: _Unit, source: bytes) -> None:
    tree = parse_source(unit.language, source, PurePosixPath(unit.path).suffix)
    namespace_count = 0
    for count, node in enumerate(walk(tree)):
        if count >= MAX_SYNTAX_NODES:
            unit.limited = True
            break
        kind = node.type
        name = _identifier(node.child_by_field_name("name"), source)
        if kind in {
            "package_declaration",
            "namespace_definition",
            "file_scoped_namespace_declaration",
            "namespace_declaration",
        }:
            namespace_count += 1
            unit.ambiguous_namespace = namespace_count > 1
            value = node.child_by_field_name("name")
            if value is None and node.named_children:
                value = node.named_children[0]
            unit.namespace = _identifier(value, source).strip().replace("\\", ".")
        if unit.language in _JS and kind == "import_statement":
            _js_import(unit, node, source)
        if kind in {"using_directive", "import_declaration", "namespace_use_declaration"}:
            # Class aliases/import precedence require compiler name resolution.
            for token in re.findall(r"[A-Za-z_][A-Za-z_0-9]*", text(node, source)):
                unit.shadowed.add(token)
        if kind in {"class_declaration", "class_definition"} and name:
            unit.shadowed.add(name)
        if kind in _FUNCTION_TYPES and name and _top_level(node):
            unit.symbols[name] += 1
            parent = node.parent
            if parent is not None and parent.type == "export_statement":
                unit.exports.add(name)
                if any(child.type == "default" for child in parent.children):
                    unit.exports.add("default")
        if kind == "variable_declarator":
            variable = node.child_by_field_name("name")
            value = node.child_by_field_name("value")
            varname = _identifier(variable, source)
            if (
                value is not None
                and value.type in {"arrow_function", "function_expression"}
                and _top_level(node)
            ):
                unit.symbols[varname] += 1
                if (
                    node.parent is not None
                    and node.parent.parent is not None
                    and node.parent.parent.type == "export_statement"
                ):
                    unit.exports.add(varname)
            else:
                unit.shadowed.update(_binding_names(variable, source))
        if kind in {
            "formal_parameter",
            "required_parameter",
            "optional_parameter",
            "parameter",
            "assignment_expression",
            "augmented_assignment_expression",
        }:
            binding = (
                node.child_by_field_name("name")
                or node.child_by_field_name("left")
                or node.child_by_field_name("pattern")
            )
            unit.shadowed.update(_binding_names(binding, source))
        if kind in {"formal_parameters", "parameter_list"}:
            unit.shadowed.update(_binding_names(node, source))
        if kind in {"catch_clause", "catch_declaration"}:
            unit.shadowed.update(
                _binding_names(
                    node.child_by_field_name("parameter") or node.child_by_field_name("name"),
                    source,
                )
            )
        if kind == "method_declaration" and name:
            parent = node.parent
            while parent is not None and parent.type not in {
                "class_declaration",
                "class_definition",
            }:
                parent = parent.parent
            if parent is not None and _top_level(parent):
                cls = _identifier(parent.child_by_field_name("name"), source)
                if any(
                    "static" == text(token, source)
                    for c in node.children
                    if c.type in {"modifiers", "modifier", "static_modifier"}
                    for token in ([c] if not c.children else c.children)
                ):
                    unit.static_symbols.add(cls + "." + name)
        if kind in _CALL_TYPES:
            if len(unit.calls) >= MAX_FILE_CALL_SITES:
                unit.limited = True
                break
            call = node.child_by_field_name("function")
            if kind in {"new_expression", "object_creation_expression"}:
                unit.calls.append(())  # Constructor/type and overload binding is not inferred.
                continue
            if kind in {"method_invocation", "scoped_call_expression", "call"}:
                receiver = (
                    node.child_by_field_name("object")
                    or node.child_by_field_name("scope")
                    or node.child_by_field_name("receiver")
                )
                method = node.child_by_field_name("name") or node.child_by_field_name("method")
                target = _target(receiver, source)
                unit.calls.append(
                    (*target, _identifier(method, source))
                    if target
                    else (_identifier(method, source),)
                )
            elif kind == "command":
                unit.calls.append(())  # Shell command binding/external execution stays unresolved.
            else:
                if call is None and kind == "call_expression" and node.named_children:
                    call = node.named_children[0]
                unit.calls.append(_target(call, source))
    unit.shadowed.update(unit.symbols.keys() & unit.bindings.keys())


def _project(path: str, structure: dict[str, Any]) -> tuple[str, str]:
    matches = [
        p
        for p in structure.get("projects", [])
        if p.get("path") == "." or path.startswith(str(p.get("path")) + "/")
    ]
    row: dict[str, Any] = max(matches, key=lambda p: len(str(p.get("path"))), default={})
    return str(row.get("id", "root")), str(row.get("path", "."))


def build_inventory_tree_files(
    inventory: Sequence[FileInventory],
    project_structure: dict[str, Any],
    mapped_paths: Collection[str] = (),
    *,
    mapping_reasons: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Retain every inventoried file for a stable tree without source or disk reads."""
    mapped = set(mapped_paths)
    items = {item.path: item for item in inventory}
    records = []
    for path, item in sorted(items.items()):
        project_id, project_path = _project(path, project_structure)
        record: dict[str, Any] = {
            "path": path,
            "loc": item.loc,
            "language": item.language,
            "project_id": project_id,
            "project_path": project_path,
            "mapped": path in mapped,
            **classification_fields(item),
        }
        if path not in mapped:
            record["mapping_reason"] = (mapping_reasons or {}).get(path) or (
                "Binary file; source call analysis is not applicable."
                if item.is_binary
                else "Not included in this source call map; inspect analyzer coverage for details."
            )
        records.append(record)
    return records


def _module_names(unit: _Unit) -> list[str]:
    relative = posixpath.relpath(unit.path, unit.project_path)
    name = str(PurePosixPath(relative).with_suffix("")).replace("/", ".")
    name = name.removesuffix(".__init__")
    names = [name]
    if name.startswith("src."):
        names.append(name[4:])
    return names


def _resolve_import(
    unit: _Unit,
    spec: str,
    units: dict[str, _Unit],
    modules: dict[tuple[str, str], list[str]],
) -> _Unit | None:
    candidates = []
    if unit.language in _JS:
        base = posixpath.normpath(posixpath.join(posixpath.dirname(unit.path), spec))
        # TypeScript commonly imports .js names that are emitted from .ts/.tsx.
        bases = [base]
        if base.endswith((".js", ".jsx", ".mjs", ".cjs")):
            bases.append(posixpath.splitext(base)[0])
        for prefix in bases:
            candidates.extend(
                [
                    prefix,
                    *(prefix + ext for ext in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")),
                    *(prefix + "/index" + ext for ext in (".ts", ".tsx", ".js", ".jsx")),
                ]
            )
        found = {
            path
            for path in candidates
            if path in units and units[path].project == unit.project and units[path].language in _JS
        }
    else:
        if spec.startswith("."):
            dots = len(spec) - len(spec.lstrip("."))
            module = _module_names(unit)[0]
            package = (
                module.split(".")
                if PurePosixPath(unit.path).stem == "__init__"
                else module.split(".")[:-1]
            )
            if dots > len(package):
                return None
            spec = ".".join(
                [*package[: len(package) - dots + 1], *filter(None, spec.lstrip(".").split("."))]
            )
        found = set(modules.get((unit.project, spec), []))
    return units[next(iter(found))] if len(found) == 1 else None


def _resolve(
    unit: _Unit,
    call: tuple[str, ...],
    static_index: dict[tuple[str, str, str, str], list[str]],
    imported_targets: dict[tuple[str, str], _Unit | None],
) -> str | None:
    if unit.limited or not call or not call[0] or call[0] in unit.shadowed:
        return None
    if call[0] in unit.bindings:
        module, imported = unit.bindings[call[0]]
        target = imported_targets.get((unit.path, module))
        symbol = (
            call[1]
            if imported == "*" and len(call) == 2
            else imported
            if imported != "*" and len(call) == 1
            else ""
        )
        if target is not None and not target.limited and symbol:
            if symbol in target.shadowed:
                return None
            if unit.language in _JS:
                if symbol == "default" and target.shadowed & target.symbols.keys():
                    return None
                return target.path if symbol in target.exports else None
            return target.path if target.symbols[symbol] == 1 else None
        return None
    if len(call) == 1 and unit.symbols[call[0]] == 1:
        return unit.path
    if (
        len(call) == 2
        and unit.language in {"java", "csharp", "php"}
        and not unit.ambiguous_namespace
    ):
        candidates = static_index.get(
            (unit.project, unit.language, unit.namespace, ".".join(call)), []
        )
        return candidates[0] if len(candidates) == 1 else None
    return None


MIN_GRAPH_NODES = 1
MAX_GRAPH_NODES_LIMIT = 200_000


def validate_graph_max_nodes(value: int) -> int:
    """The node cap must be a whole number in the supported range."""
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not MIN_GRAPH_NODES <= value <= MAX_GRAPH_NODES_LIMIT
    ):
        raise ValueError(
            f"graph node cap must be an integer from {MIN_GRAPH_NODES} to "
            f"{MAX_GRAPH_NODES_LIMIT:,}; got {value!r}"
        )
    return value


def _cap_rank(item: FileInventory) -> int:
    """0 for first-party source; 1 for files classified generated, build or third-party."""
    return 1 if classify_file(item).category in {"generated_build", "third_party"} else 0


def composition_status_message(graph: Mapping[str, Any]) -> str:
    """The analyzer message: what was graphed and every cap or gap that made it partial."""
    coverage: Mapping[str, Any] = graph.get("coverage") or {}
    nodes, links = len(graph.get("nodes") or []), len(graph.get("links") or [])
    parts = [f"{nodes:,} source-file nodes; {links:,} directed static call links."]
    omitted = int(coverage.get("omitted_files") or 0)
    if omitted:
        eligible = int(coverage.get("eligible_files") or 0)
        cap = coverage.get("node_cap") or MAX_GRAPH_FILES
        generated = int(coverage.get("omitted_generated_or_third_party_files") or 0)
        parts.append(
            f"Stopped at the {cap:,}-node graph cap: {omitted:,} of {eligible:,} eligible source "
            f"files not graphed ({omitted - generated:,} first-party, {generated:,} generated or "
            "third-party; generated and third-party files were left out first). Raise "
            "--graph-max-nodes to include them."
        )
    unparsed = nodes - int(coverage.get("parsed_files") or 0)
    if unparsed > 0:
        parts.append(f"{unparsed:,} graphed file(s) could not be parsed for calls.")
    if coverage.get("byte_cap_reached"):
        parts.append(
            f"Source reading stopped at the {MAX_TOTAL_BYTES // (1024 * 1024)} MiB total byte cap."
        )
    if coverage.get("call_site_cap_reached"):
        parts.append(f"Retained call sites reached the {MAX_CALL_SITES:,} cap.")
    limited = int(coverage.get("limited_files") or 0)
    if limited:
        parts.append(
            f"{limited:,} file(s) hit the per-file call-site or syntax traversal cap "
            f"({MAX_FILE_CALL_SITES:,} calls, {MAX_SYNTAX_NODES:,} syntax nodes)."
        )
    unresolved = int(coverage.get("unresolved_call_sites") or 0)
    if unresolved:
        parts.append(
            f"{unresolved:,} of {int(coverage.get('observed_call_sites') or 0):,} observed call "
            "sites could not be resolved statically (dynamic dispatch, aliases or external code)."
        )
    if graph.get("status") == "unavailable" and nodes:
        parts.append("No graphed file could be parsed, so no call links are available.")
    elif not nodes:
        parts.append("No project-origin source file in a language with call analysis was found.")
    return " ".join(parts)


def build_composition_graph(
    root: Path,
    inventory: Sequence[FileInventory],
    source_analysis: Sequence[SourceAnalysis],
    project_structure: dict[str, Any],
    *,
    max_nodes: int | None = None,
) -> dict[str, Any]:
    """Collect a JSON-ready file graph without executing or importing target code.

    ``max_nodes`` caps the graphed files. When it applies, files the inventory classifies
    as generated or third-party are left out before first-party source. ``None`` uses
    ``MAX_GRAPH_FILES``."""
    max_nodes = validate_graph_max_nodes(MAX_GRAPH_FILES if max_nodes is None else max_nodes)
    root = root.resolve(strict=True)
    items = {item.path: item for item in inventory}
    eligible = sorted(
        (
            s
            for s in source_analysis
            if s.path in items
            and s.metric_profile == "syntax-decisions-v1"
            and s.source_origin == "project"
            and not items[s.path].is_binary
        ),
        key=lambda s: (_cap_rank(items[s.path]), s.path),
    )
    first_party = {s.path for s in eligible if _cap_rank(items[s.path]) == 0}
    nodes: list[dict[str, Any]] = []
    units: dict[str, _Unit] = {}
    total_bytes = 0
    call_count = 0
    limited_files = 0
    collection_capped = False
    for source in eligible[:max_nodes]:
        project, project_path = _project(source.path, project_structure)
        unit = _Unit(source.path, source.language, project, project_path)
        units[source.path] = unit
        nodes.append(
            {
                "id": source.path,
                "path": source.path,
                "label": PurePosixPath(source.path).name,
                "project_id": project,
                "project_path": project_path,
                "language": source.language,
                "loc": items[source.path].loc,
                "internal_calls": 0,
                "purpose": module_purpose(source.path),
                "callable_count": len(source.functions) if source.functions is not None else None,
            }
        )
        if total_bytes >= MAX_TOTAL_BYTES or call_count >= MAX_CALL_SITES:
            collection_capped = True
            continue
        if not source.parsed:
            continue
        try:
            data = _read_source(root, source.path)
            total_bytes += len(data)
            if len(data) > MAX_SOURCE_BYTES or total_bytes > MAX_TOTAL_BYTES or b"\x00" in data:
                continue
            data.decode("utf-8-sig")
            if source.language == "python":
                _python(unit, data)
            else:
                _treesitter(unit, data)
            available = MAX_CALL_SITES - call_count
            if len(unit.calls) > available:
                del unit.calls[available:]
                unit.limited = True
            call_count += len(unit.calls)
            limited_files += unit.limited
            unit.parsed = True
        except (OSError, SyntaxError, ValueError, UnicodeError, RecursionError, ImportError):
            unit.calls.clear()
            unit.symbols.clear()
            unit.exports.clear()
            unit.static_symbols.clear()
    sizing = assign_node_sizes(nodes)
    mapped_paths = {node["path"] for node in nodes}
    source_by_path = {source.path: source for source in source_analysis}
    eligible_paths = {source.path for source in eligible}
    mapping_reasons = {}
    for path, item in items.items():
        analysis = source_by_path.get(path)
        if path in mapped_paths:
            continue
        if item.is_binary:
            reason = "Binary file; source call analysis is not applicable."
        elif path in eligible_paths:
            reason = (
                f"Graph file limit ({max_nodes:,} files, --graph-max-nodes) reached; this file "
                "remains in the complete inventory."
            )
        elif analysis is not None and analysis.source_origin != "project":
            reason = "Generated, vendor or unknown-origin source is excluded from the call map."
        elif analysis is not None:
            reason = "This language profile does not expose callable relationships for the map."
        else:
            reason = "No supported imperative source analysis was selected for this file."
        mapping_reasons[path] = reason
    inventory_files = build_inventory_tree_files(
        inventory, project_structure, mapped_paths, mapping_reasons=mapping_reasons
    )
    static_index: dict[tuple[str, str, str, str], list[str]] = defaultdict(list)
    modules: dict[tuple[str, str], list[str]] = defaultdict(list)
    for unit in units.values():
        if unit.language == "python" and unit.parsed:
            for module_name in _module_names(unit):
                modules[(unit.project, module_name)].append(unit.path)
        if not unit.ambiguous_namespace and not unit.limited:
            for symbol in unit.static_symbols:
                static_index[(unit.project, unit.language, unit.namespace, symbol)].append(
                    unit.path
                )
    imported_targets = {
        (unit.path, spec): _resolve_import(unit, spec, units, modules)
        for unit in units.values()
        for spec in {binding[0] for binding in unit.bindings.values()}
    }
    links: Counter[tuple[str, str]] = Counter()
    internal: Counter[str] = Counter()
    resolved = 0
    for unit in units.values():
        for call in unit.calls:
            target = _resolve(unit, call, static_index, imported_targets)
            if target is not None:
                resolved += 1
                if target == unit.path:
                    internal[unit.path] += 1
                else:
                    links[(unit.path, target)] += 1
    for node in nodes:
        node["internal_calls"] = internal[node["path"]]
    parsed = sum(unit.parsed for unit in units.values())
    omitted_files = max(0, len(eligible) - len(nodes))
    omitted_first_party = sum(source.path in first_party for source in eligible[max_nodes:])
    limited = bool(
        limited_files
        or omitted_files
        or total_bytes > MAX_TOTAL_BYTES
        or call_count >= MAX_CALL_SITES
        or collection_capped
    )
    limitations = [
        "Nodes represent project-origin source files/modules, a structural proxy for functional areas; business functionality is not inferred. Generated/vendor files, SQL, infrastructure and non-source inventory are excluded.",
        "The organization tree retains every inventoried file, including binary, generated/vendor and unsupported formats. Its project colors use the same deepest boundaries as graph nodes; unmapped files do not imply absent or zero calls.",
        "Node diameter is proportional to nonblank LOC above a shared base minimum; equal LOC produces equal diameters. The fitted overview may shrink nodes; zoom or tree/table selection provides an inspection view. Size describes code volume, not complexity or risk.",
        "Module-purpose summaries are low-confidence filename/path clues, not verified behavior or business-capability descriptions. Callable counts come from existing source analysis; source text and function identifiers are not copied into graph output.",
        "Link counts are distinct statically resolved call sites, summed by directed file pair, not runtime call frequency. Same-file calls are recorded on nodes rather than links.",
        "Resolution covers explicit Python imports, relative JavaScript/TypeScript imports and unambiguous class-qualified static methods in the same Java/C#/PHP project and namespace. Local direct functions are counted where recognized. Package aliases, re-exports, dynamic dispatch, dependency injection, indirect/reflection calls, cross-language/API calls and runtime module resolution are not resolved. Unresolved calls can hide real connections.",
        (
            "Graph source reads require race-safe no-follow component opens. Individual files are bounded to 2 MiB, total source to 128 MiB, "
            f"graph to {max_nodes:,} files (--graph-max-nodes; generated and third-party files are left out first), "
            "retained call sites to 200,000 (10,000 per file), and syntax traversal to 500,000 nodes per file. Counts below describe retained inspected calls only."
        ),
    ]
    if limited:
        limitations.append(
            "Collection reached a file, byte, syntax or call-site cap; omitted call-site counts are unknown. Retained calls and visible nodes are a partial view."
        )
    return {
        "version": "1.1",
        "node_unit": "file",
        "sizing": sizing,
        "status": "unavailable"
        if not parsed
        else "partial"
        if parsed < len(eligible) or limited or resolved < call_count
        else "completed",
        "nodes": nodes,
        "inventory_files": inventory_files,
        "links": [{"source": a, "target": b, "calls": n} for (a, b), n in sorted(links.items())],
        "coverage": {
            "eligible_files": len(eligible),
            "parsed_files": parsed,
            "excluded_files": len(source_analysis) - len(eligible),
            "omitted_files": omitted_files,
            "node_cap": max_nodes,
            "omitted_first_party_files": omitted_first_party,
            "omitted_generated_or_third_party_files": omitted_files - omitted_first_party,
            "byte_cap_reached": total_bytes > MAX_TOTAL_BYTES or collection_capped,
            "call_site_cap_reached": call_count >= MAX_CALL_SITES,
            "limited_files": limited_files,
            "observed_call_sites": call_count,
            "resolved_call_sites": resolved,
            "unresolved_call_sites": call_count - resolved,
            "omitted_call_sites": None if limited else 0,
        },
        "limitations": limitations,
    }
