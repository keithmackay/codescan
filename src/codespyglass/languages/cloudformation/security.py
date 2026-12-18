"""Narrow literal configuration candidates; not deployed-state conclusions."""

from codespyglass.languages.base import SecuritySignal
from codespyglass.languages.infrastructure.security import RULES_BY_PACK, find_document_signals

RULES = RULES_BY_PACK["cloudformation"]


def find_signals(root: object, source: bytes) -> list[SecuritySignal]:
    return find_document_signals(root, source)
