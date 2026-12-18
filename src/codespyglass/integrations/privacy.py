"""Seed-scoped pseudonymization for hosted integration evidence."""

from __future__ import annotations

from dataclasses import replace

from codespyglass.identity_crypto import developer_id
from codespyglass.integrations.base import IntegrationResult


def protect_integration_identities(
    result: IntegrationResult, seed: str
) -> tuple[IntegrationResult, dict[str, dict[str, str]]]:
    """Replace reviewer/author names with stable IDs and return their private map."""
    names = {name for item in result.evidence for name in item.reviewers if name.strip()}
    for item in result.evidence:
        for review_state in item.review_states:
            name, separator, _state = review_state.rpartition(":")
            if separator and name.strip():
                names.add(name)
        if item.detail:
            for field in item.detail.split("; "):
                key, separator, value = field.partition("=")
                if (
                    separator
                    and key in {"author", "source"}
                    and value.strip()
                    not in {
                        "",
                        "None",
                        "unknown",
                    }
                ):
                    names.add(value)

    ids = {
        name: developer_id(name, f"hosted:{result.provider}", seed)
        for name in sorted(names, key=str.casefold)
    }
    private_map = {
        identifier: {"name": name, "email": "", "aliases": f"hosted:{result.provider}"}
        for name, identifier in ids.items()
    }
    evidence = []
    for item in result.evidence:
        reviewers = tuple(ids.get(name, name) for name in item.reviewers)
        review_states = tuple(
            f"{ids.get(name, name)}:{state}"
            for entry in item.review_states
            for name, separator, state in (entry.rpartition(":"),)
            if separator
        )
        detail = item.detail
        if detail:
            fields = []
            for field in detail.split("; "):
                key, separator, value = field.partition("=")
                if separator and key in {"author", "source"}:
                    value = ids.get(value, value)
                    field = f"{key}={value}"
                fields.append(field)
            detail = "; ".join(fields)
        evidence.append(
            replace(item, reviewers=reviewers, review_states=review_states, detail=detail)
        )
    return replace(result, evidence=evidence), private_map
