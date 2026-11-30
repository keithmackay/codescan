"""Language-specific entrypoint for inert infrastructure parsing."""

from codescan.languages.infrastructure.parser import InfrastructureDocument, parse_document


def parse(source: bytes, suffix: str = "", path: str = "") -> InfrastructureDocument:
    return parse_document("cloudformation", source, suffix, path)
