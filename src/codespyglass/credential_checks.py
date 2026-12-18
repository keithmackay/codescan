"""One cheap authenticated read to tell a rejected credential from a transient failure.

Each check takes a transport so tests never reach a network. Results carry fixed
messages; no value, header or server text is ever included.
"""

from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from codespyglass.insights.hosted import AZURE_API, azure_basic_authorization
from codespyglass.insights.llm import API_URL, API_VERSION
from codespyglass.integrations.azure_devops_git import API_VERSION as AZURE_API_VERSION
from codespyglass.network_tls import client_tls_context

TIMEOUT_SECONDS = 15
ANTHROPIC_MODELS_URL = API_URL.rsplit("/", 1)[0] + "/models?limit=1"
# (url, headers) -> HTTP status. Raises OSError when no response was received.
StatusTransport = Callable[[str, Mapping[str, str]], int]
Outcome = Literal["accepted", "rejected", "unconfirmed"]


@dataclass(frozen=True)
class CredentialCheck:
    outcome: Outcome
    message: str


def http_status(url: str, headers: Mapping[str, str]) -> int:
    """GET ``url`` and return its status; a non-JSON success counts as 401.

    Azure DevOps answers a bad personal access token with an HTML sign-in page
    (203, or a redirect to one), not always with 401.
    """
    request = urllib.request.Request(
        url, method="GET", headers={**headers, "User-Agent": "CodeSpyglass"}
    )
    try:
        with urllib.request.urlopen(
            request, timeout=TIMEOUT_SECONDS, context=client_tls_context()
        ) as response:
            response.read(64 * 1024)
            status = int(response.status)
            content_type = response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except (OSError, ValueError):
        raise OSError("request failed") from None
    if status == 203 or (200 <= status < 300 and "json" not in content_type.casefold()):
        return 401
    return status


def check_azure_devops_token(
    target: tuple[str, str, str], token: str, transport: StatusTransport = http_status
) -> CredentialCheck:
    """Read the detected repository's metadata (needs only Code (Read))."""
    organization, project, repository = (urllib.parse.quote(part, safe="") for part in target)
    url = (
        f"{AZURE_API}/{organization}/{project}/_apis/git/repositories/{repository}"
        f"?api-version={AZURE_API_VERSION}"
    )
    try:
        status = transport(
            url, {"Accept": "application/json", "Authorization": azure_basic_authorization(token)}
        )
    except OSError:
        return CredentialCheck(
            "unconfirmed", "Azure DevOps could not be reached to check the token."
        )
    if 200 <= status < 300:
        return CredentialCheck("accepted", "Azure DevOps accepted the token.")
    if status in {401, 403}:
        return CredentialCheck(
            "rejected",
            "Azure DevOps rejected the token; it may be invalid, expired, revoked, missing the "
            "Code (Read) scope, or for a different organization.",
        )
    if status == 404:
        return CredentialCheck(
            "rejected",
            f"Azure DevOps did not show this repository to the token; check that it was created "
            f"for the {target[0]} organization with Code (Read).",
        )
    return CredentialCheck(
        "unconfirmed", f"Azure DevOps could not check the token right now (HTTP {status})."
    )


def check_anthropic_api_key(key: str, transport: StatusTransport = http_status) -> CredentialCheck:
    """List one model: an authenticated read that starts no model request."""
    try:
        status = transport(
            ANTHROPIC_MODELS_URL,
            {"Accept": "application/json", "x-api-key": key, "anthropic-version": API_VERSION},
        )
    except OSError:
        return CredentialCheck(
            "unconfirmed", "The Anthropic API could not be reached to check the key."
        )
    if 200 <= status < 300:
        return CredentialCheck("accepted", "The Anthropic API accepted the key.")
    if status in {401, 403}:
        return CredentialCheck(
            "rejected",
            "The Anthropic API rejected the key; it may be invalid, revoked or expired.",
        )
    return CredentialCheck(
        "unconfirmed", f"The Anthropic API could not check the key right now (HTTP {status})."
    )
