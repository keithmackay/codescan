"""Load only the reviewed, installed Dockerfile grammar without runtime downloads."""

from functools import cache
from importlib import import_module, metadata

from tree_sitter import Language

DISTRIBUTION = "tree-sitter-language-pack"
VERSION = "0.13.0"


@cache
def language() -> Language:
    """Use the bundled release; later releases may fetch grammars on first use."""
    if metadata.version(DISTRIBUTION) != VERSION:
        raise ValueError("reviewed bundled Dockerfile grammar unavailable")
    grammar = import_module("tree_sitter_language_pack").get_language("dockerfile")
    if not isinstance(grammar, Language):
        raise TypeError("bundled Dockerfile grammar unavailable")
    return grammar
