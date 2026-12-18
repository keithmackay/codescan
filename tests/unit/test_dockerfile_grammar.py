"""Reviewed Dockerfile grammar loading remains local and exactly pinned."""

from types import SimpleNamespace

import pytest
import tree_sitter_javascript
from tree_sitter import Language

from codespyglass.languages.dockerfile import grammar


@pytest.fixture(autouse=True)
def clear_grammar_cache():
    grammar.language.cache_clear()
    yield
    grammar.language.cache_clear()


def test_bundled_dockerfile_factory_is_called_once_after_exact_version_check(monkeypatch):
    loaded = Language(tree_sitter_javascript.language())
    events = []

    def version(distribution):
        events.append(("version", distribution))
        return "0.13.0"

    def get_language(language_id):
        events.append(("language", language_id))
        return loaded

    def import_module(module):
        events.append(("import", module))
        return SimpleNamespace(get_language=get_language)

    monkeypatch.setattr(grammar.metadata, "version", version)
    monkeypatch.setattr(grammar, "import_module", import_module)
    assert grammar.language() is loaded
    assert grammar.language() is loaded
    assert events == [
        ("version", "tree-sitter-language-pack"),
        ("import", "tree_sitter_language_pack"),
        ("language", "dockerfile"),
    ]


@pytest.mark.parametrize("version", ["0.12.0", "1.28.0", "0.13.0+unreviewed"])
def test_unreviewed_version_is_rejected_before_factory_import(monkeypatch, version):
    monkeypatch.setattr(grammar.metadata, "version", lambda distribution: version)

    def forbidden_import(module):
        pytest.fail("unreviewed parser module must not be imported")

    monkeypatch.setattr(grammar, "import_module", forbidden_import)
    with pytest.raises(ValueError, match="reviewed bundled Dockerfile grammar unavailable"):
        grammar.language()


def test_factory_must_return_a_tree_sitter_language(monkeypatch):
    monkeypatch.setattr(grammar.metadata, "version", lambda distribution: "0.13.0")
    monkeypatch.setattr(
        grammar, "import_module", lambda module: SimpleNamespace(get_language=lambda name: object())
    )
    with pytest.raises(TypeError, match="bundled Dockerfile grammar unavailable"):
        grammar.language()
