"""Shared lookup of the Azure DevOps personal access token from the environment."""

from __future__ import annotations

import os

TOKEN_ENV = "ADO_TOKEN"


def azure_devops_token() -> str | None:
    """Return `ADO_TOKEN`, or None when it is unset or empty."""
    return os.environ.get(TOKEN_ENV) or None
