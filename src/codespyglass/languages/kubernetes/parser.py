"""Language-specific entrypoint for inert infrastructure parsing."""

from codespyglass.languages.infrastructure.parser import InfrastructureDocument, parse_document


def parse(source: bytes, suffix: str = "", path: str = "") -> InfrastructureDocument:
    return parse_document("kubernetes", source, suffix, path)
