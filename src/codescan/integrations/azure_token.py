"""Shared lookup of the Azure DevOps personal access token from the environment."""

from __future__ import annotations

import os

TOKEN_ENV = "ADO_TOKEN"
_LEGACY_TOKEN_ENV = "AZDO_TOKEN"


def azure_devops_token() -> str | None:
    """Return `ADO_TOKEN`, falling back silently to the older `AZDO_TOKEN` name."""
    return os.environ.get(TOKEN_ENV) or os.environ.get(_LEGACY_TOKEN_ENV) or None
