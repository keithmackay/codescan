"""Guided entry of the Azure DevOps token and Anthropic API key, and `codespyglass credentials`.

Entry is hidden, can always be skipped, and an accepted value is saved only to
the CodeSpyglass config-directory ``.env``. No value is ever printed.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from collections.abc import Callable
from pathlib import Path

from codespyglass.credential_checks import CredentialCheck
from codespyglass.env_file import (
    ALLOWED_KEYS,
    EnvFileError,
    credential,
    credential_source,
    describe_source,
    env_file_path,
    load_saved_credentials,
    plausible_token,
    remove_credential,
    save_credential,
    use_for_this_run,
)
from codespyglass.integrations.azure_token import pat_scope_lines

Output = Callable[[str], None]
Secret = Callable[[str], str]
Check = Callable[[str], CredentialCheck]

ADO_TOKEN = "ADO_TOKEN"
ANTHROPIC_API_KEY = "ANTHROPIC_API_KEY"
ADO_PAT_DOCS = (
    "https://learn.microsoft.com/en-us/azure/devops/organizations/accounts/"
    "use-personal-access-tokens-to-authenticate?view=azure-devops"
)


def azure_instructions(organization: str) -> tuple[str, ...]:
    return (
        "Azure DevOps needs a read-only personal access token (PAT) for this scan:",
        f"  1. Sign in to https://dev.azure.com/{organization}, open User settings (gear icon)",
        "     > Personal access tokens > New Token.",
        f"  2. Organization: {organization} only. Expiration: the shortest that covers your scan.",
        "  3. Scopes: choose Custom defined and tick the required read scopes; the optional ones are your",
        "     choice, and nothing else:",
        *pat_scope_lines("     "),
        "     Do not tick Pull Request Threads, Audit Log or any Read & write, Manage or Full access",
        "     option; CodeSpyglass never needs them.",
        "  4. Choose Create and copy the token; Azure DevOps shows it only once.",
        f"  Guide: {ADO_PAT_DOCS}",
        "  No PAT? Install the Azure CLI and run `az login` instead, then start CodeSpyglass again.",
    )


ANTHROPIC_INSTRUCTIONS = (
    "The anthropic-api provider needs an Anthropic API key (usage is billed to the key's account):",
    "  1. Sign in to the Claude Console at https://platform.claude.com/",
    "  2. Open API keys (https://platform.claude.com/keys/api-keys) and choose Create key.",
    "  3. Name it and copy it when shown; the Console shows the full key only once.",
    "  Guide: https://platform.claude.com/docs/en/get-api-key",
)
CLAUDE_CLI_INSTRUCTIONS = (
    "The claude command was not found. Install Claude Code and sign in once:",
    "  Setup guide: https://code.claude.com/docs/en/setup",
    "  macOS/Linux: curl -fsSL https://claude.ai/install.sh | bash, then run `claude` to sign in.",
    "  Windows PowerShell: irm https://claude.ai/install.ps1 | iex",
)


def _source_phrase(name: str) -> str:
    found = credential_source(name)
    if found is None:
        return "nowhere"
    source, path = found
    return {
        "entered": "this session",
        "environment": f"the {name} environment variable",
        "saved": f"your saved credentials file ({path})",
        "launch": f"the .env file in the launch folder ({path})",
    }[source]


def _enter(
    name: str,
    noun: str,
    tell: Output,
    secret: Secret,
    check: Check,
    scan_root: Path | None,
) -> bool:
    """Ask until a value is accepted or the user skips; True when one was saved."""
    while True:
        value = secret(f"Paste the {noun} (input hidden), or press Enter to skip: ").strip()
        if not value or value.casefold() in {"skip", "s"}:
            return False
        if not plausible_token(value):
            tell(f"That does not look like a {noun}. Try again, or press Enter to skip.")
            continue
        result = check(value)
        if result.outcome == "rejected":
            tell(f"{result.message} Try again, or press Enter to skip.")
            continue
        if result.outcome == "unconfirmed":
            tell(f"{result.message} Saving it anyway; it will be used for this scan.")
        try:
            path = save_credential(name, value, scan_root=scan_root)
        except EnvFileError as exc:
            # Still usable for this run; only persistence failed.
            use_for_this_run(name, value)
            tell(f"The {noun} will be used for this scan but could not be saved: {exc}")
            return True
        tell(f"Saved {name} to {path} (readable only by you).")
        tell(f"To remove it later: codespyglass credentials remove {name}")
        if os.environ.get(name, "").strip():
            tell(
                f"Note: {name} is also set in your environment, and that value takes precedence "
                "on later runs. Update or unset it there."
            )
        return True


def ensure_azure_devops_token(
    organization: str,
    tell: Output,
    secret: Secret,
    *,
    check: Check,
    azure_cli_signed_in: Callable[[], bool],
    scan_root: Path | None,
) -> bool:
    """Make a usable Azure DevOps credential available; False when the user skipped."""
    if credential(ADO_TOKEN) is None:
        if azure_cli_signed_in():
            tell("Azure DevOps: using your Azure CLI sign-in (az login); no token is needed.")
            return True
        tell("Azure DevOps: no ADO_TOKEN was found and the Azure CLI is not signed in.")
    else:
        result = check(credential(ADO_TOKEN) or "")
        if result.outcome == "accepted":
            tell(f"Azure DevOps: using the token from {_source_phrase(ADO_TOKEN)}.")
            return True
        if result.outcome == "unconfirmed":
            tell(f"{result.message} Continuing with the token from {_source_phrase(ADO_TOKEN)}.")
            return True
        tell(
            f"The Azure DevOps token from {_source_phrase(ADO_TOKEN)} appears invalid or expired. "
            f"{result.message}"
        )
    for line in azure_instructions(organization):
        tell(line)
    if _enter(ADO_TOKEN, "Azure DevOps token", tell, secret, check, scan_root):
        return True
    tell("Skipped. Azure DevOps flow will be reported as unavailable for this scan.")
    return False


def ensure_anthropic_api_key(
    tell: Output, secret: Secret, *, check: Check, scan_root: Path | None
) -> bool:
    """Make a usable Anthropic API key available; False when the user skipped."""
    key = credential(ANTHROPIC_API_KEY)
    if key is not None:
        result = check(key)
        if result.outcome == "accepted":
            tell(f"AI review: using the API key from {_source_phrase(ANTHROPIC_API_KEY)}.")
            return True
        if result.outcome == "unconfirmed":
            tell(
                f"{result.message} Continuing with the key from "
                f"{_source_phrase(ANTHROPIC_API_KEY)}."
            )
            return True
        tell(
            f"The Anthropic API key from {_source_phrase(ANTHROPIC_API_KEY)} appears invalid or "
            f"expired. {result.message}"
        )
    else:
        tell("AI review: no ANTHROPIC_API_KEY was found.")
    for line in ANTHROPIC_INSTRUCTIONS:
        tell(line)
    if _enter(ANTHROPIC_API_KEY, "Anthropic API key", tell, secret, check, scan_root):
        return True
    tell("Skipped. The AI review will not run in this scan.")
    return False


def offer_replacement(
    name: str,
    tell: Output,
    secret: Secret,
    *,
    check: Check,
    scan_root: Path | None,
    organization: str | None = None,
) -> bool:
    """After a scan saw the credential rejected, offer a new one for the next run."""
    noun = "Azure DevOps token" if name == ADO_TOKEN else "Anthropic API key"
    tell(
        f"The {noun} from {_source_phrase(name)} was rejected during the scan; it appears invalid "
        "or expired. Enter a new one now to use on your next run."
    )
    for line in (
        azure_instructions(organization or "{your-organization}")
        if name == ADO_TOKEN
        else ANTHROPIC_INSTRUCTIONS
    ):
        tell(line)
    return _enter(name, noun, tell, secret, check, scan_root)


def add_credentials_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = commands.add_parser(
        "credentials",
        help="show, save or remove saved tokens and API keys (values are never shown)",
    )
    actions = parser.add_subparsers(dest="credentials_command", required=True)
    actions.add_parser("status", help="show which credentials are set and where, never values")
    for action, text in (
        ("set", "save a credential with hidden entry to the CodeSpyglass .env file"),
        ("remove", "remove a credential from the CodeSpyglass .env file"),
    ):
        actions.add_parser(action, help=text).add_argument("name", choices=ALLOWED_KEYS)


def run_credentials_command(
    args: argparse.Namespace,
    *,
    secret: Secret = getpass.getpass,
    interactive: Callable[[], bool] = sys.stdin.isatty,
) -> int:
    try:
        path = env_file_path()
    except EnvFileError as exc:
        print(f"codespyglass: {exc}", file=sys.stderr)
        return 2
    for warning in load_saved_credentials():
        print(f"codespyglass: {warning}", file=sys.stderr)
    if args.credentials_command == "status":
        print(f"Saved credentials file: {path}" + ("" if path.exists() else " (not created yet)"))
        for name in ALLOWED_KEYS:
            print(f"  {name}: {describe_source(name)}")
        return 0
    name = str(args.name)
    try:
        if args.credentials_command == "remove":
            removed = remove_credential(name)
            print(f"Removed {name} from {path}." if removed else f"{name} was not saved in {path}.")
            remaining = describe_source(name)
            if remaining != "not set":
                print(f"{name} is still set by the {remaining}.")
            return 0
        if not interactive():
            print(
                f"codespyglass: credentials set needs an interactive terminal; or edit {path} "
                "(owner-only permissions) directly",
                file=sys.stderr,
            )
            return 2
        value = secret(f"{name} (input hidden): ").strip()
        if not plausible_token(value):
            print(
                "codespyglass: that does not look like a token; nothing was saved", file=sys.stderr
            )
            return 2
        save_credential(name, value)
    except EnvFileError as exc:
        print(f"codespyglass: {exc}", file=sys.stderr)
        return 2
    print(f"Saved {name} to {path} (readable only by you).")
    return 0
