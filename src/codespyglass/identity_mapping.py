"""Load explicit, user-supplied Git author alias mappings."""

from __future__ import annotations

import json
from pathlib import Path

AuthorPair = tuple[str, str]
IdentityMapping = dict[AuthorPair, AuthorPair]


def _normalized_pair(name: str, email: str) -> AuthorPair:
    return name.strip().casefold(), email.strip().casefold()


def load_identity_mapping(path: Path) -> IdentityMapping:
    """Load a versioned JSON mapping; no aliases are inferred or merged implicitly."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("developer mapping file could not be read as valid JSON") from exc
    if not isinstance(payload, dict) or payload.get("format_version") != 1:
        raise ValueError("developer mapping file has an unsupported format version")
    entries = payload.get("mappings")
    if not isinstance(entries, list):
        # ValueError is the public invalid-file contract consumed by the CLI.
        raise ValueError("developer mapping file must contain a mappings list")  # noqa: TRY004

    mapping: IdentityMapping = {}
    for entry in entries:
        if not isinstance(entry, dict):
            # Keep invalid file data under the same public ValueError contract.
            raise ValueError("developer mapping entries must be objects")  # noqa: TRY004
        values = [entry.get(key) for key in ("name", "email", "canonical_name", "canonical_email")]
        if not all(isinstance(value, str) and value.strip() for value in values):
            raise ValueError(
                "developer mapping entries require nonempty name, email, canonical_name, and canonical_email"
            )
        name, email, canonical_name, canonical_email = values
        assert isinstance(name, str)
        assert isinstance(email, str)
        assert isinstance(canonical_name, str)
        assert isinstance(canonical_email, str)
        alias = _normalized_pair(name, email)
        canonical = (canonical_name.strip(), canonical_email.strip())
        previous = mapping.get(alias)
        if previous is not None:
            raise ValueError("developer mapping file contains a duplicate author pair")
        mapping[alias] = canonical
    return mapping
