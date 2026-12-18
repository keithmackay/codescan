"""Compatibility with state saved while the product was called CodeScan.

Two jobs, both run once per process from the command entry points:

* warn when a former ``CODESCAN_*`` environment variable is set without its
  ``CODESPYGLASS_*`` replacement (old variables are never read);
* move the former settings folder and tool caches to their new names once,
  so saved credentials, preferences, sessions and prepared tools carry over.

Moves never merge, follow links or delete the old folder unless the move
completed. Every failure leaves the old folder untouched.
"""

from __future__ import annotations

import errno
import os
import re
import secrets
import shutil
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TextIO

LEGACY_DISPLAY_NAME = "CodeScan"
LEGACY_FOLDER_NAME = "codescan"
LEGACY_ENV_PREFIX = "CODESCAN_"
ENV_PREFIX = "CODESPYGLASS_"
# Set by the launchers after they have shown the same warning, to avoid repeating it.
NOTICE_SHOWN_ENV = "CODESPYGLASS_LEGACY_ENV_NOTICE"
LEGACY_OUTPUT_FOLDER = "codescan-output"
LEGACY_RESULTS_VERSION_KEY = "codescan_version"
LEGACY_ID_PREFIX = "codescan."
LEGACY_COMPONENT_ID = "codescan"

_ENV_NAME = re.compile(r"[A-Z0-9_]{1,80}\Z")
_PROGRAM = "codespyglass"

Outcome = Literal["moved", "absent", "current_exists", "linked", "failed"]

_warned = False
_migrated = False


def current_id(value: object, legacy: str, current: str) -> object:
    """Map one exact former identifier to its new spelling; leave other values alone."""
    return current if value == legacy else value


def renamed_id(value: object) -> object:
    """Read an id written under the former ``codescan.`` namespace as its new spelling."""
    if isinstance(value, str) and value.startswith(LEGACY_ID_PREFIX):
        return "codespyglass." + value[len(LEGACY_ID_PREFIX) :]
    return value


def results_version(payload: Mapping[str, object]) -> object:
    """The producing version of a results document, accepting the former key."""
    if "codespyglass_version" in payload:
        return payload["codespyglass_version"]
    return payload.get(LEGACY_RESULTS_VERSION_KEY)


def stale_environment_names(environ: Mapping[str, str]) -> list[str]:
    """Replacement names for former variables that are set without their new counterpart."""
    names = []
    for name in environ:
        if not name.startswith(LEGACY_ENV_PREFIX) or not _ENV_NAME.fullmatch(name):
            continue
        replacement = ENV_PREFIX + name[len(LEGACY_ENV_PREFIX) :]
        if replacement not in environ:
            names.append(replacement)
    return sorted(names)


def warn_stale_environment(
    environ: Mapping[str, str] | None = None, stream: TextIO | None = None
) -> bool:
    """Print one warning per process naming the variables to use instead; never values."""
    global _warned
    environ = os.environ if environ is None else environ
    if _warned or environ.get(NOTICE_SHOWN_ENV):
        return False
    _warned = True
    replacements = stale_environment_names(environ)
    if not replacements:
        return False
    print(
        f"{_PROGRAM}: {LEGACY_ENV_PREFIX}* settings are no longer read after the rename to "
        f"CodeSpyglass; set {', '.join(replacements)} instead.",
        file=stream or sys.stderr,
    )
    return True


@dataclass(frozen=True)
class Migration:
    label: str
    legacy: Path
    current: Path


def _is_link(path: Path) -> bool:
    return path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)())


def _copy_then_swap(legacy: Path, current: Path) -> Outcome:
    """Cross-device fallback: copy into a private staging sibling, then rename it into place."""
    staging = current.with_name(f".{current.name}.migrating-{secrets.token_hex(8)}")
    try:
        # symlinks=True copies links as links; nothing outside the folder is read.
        shutil.copytree(legacy, staging, symlinks=True)
        shutil.copystat(legacy, staging)
        try:
            os.rename(staging, current)
        except OSError:
            if current.exists():
                shutil.rmtree(staging, ignore_errors=True)
                return "current_exists"
            raise
    except (OSError, shutil.Error):
        shutil.rmtree(staging, ignore_errors=True)
        return "failed"
    # The new folder is complete; only now is the old copy removed.
    shutil.rmtree(legacy, ignore_errors=True)
    return "moved"


def migrate_once(legacy: Path, current: Path) -> Outcome:
    """Move ``legacy`` to ``current`` when only the legacy folder exists."""
    if current.exists() or _is_link(current):
        return "current_exists"
    if _is_link(legacy):
        return "linked"
    if not legacy.is_dir():
        # A concurrent start may have moved it between the two checks.
        return "current_exists" if current.exists() else "absent"
    try:
        current.parent.mkdir(parents=True, exist_ok=True)
        os.rename(legacy, current)
        return "moved"
    except FileNotFoundError:
        # Another process moved it first.
        return "current_exists" if current.exists() else "failed"
    except OSError as exc:
        if current.exists():
            return "current_exists"
        if exc.errno == errno.EXDEV:
            return _copy_then_swap(legacy, current)
        return "failed"


def _display(path: Path) -> str:
    try:
        return "~" + os.sep + str(path.relative_to(Path.home()))
    except (ValueError, RuntimeError):
        return str(path)


def planned_migrations(environ: Mapping[str, str] | None = None) -> list[Migration]:
    """Settings and cache folders to adopt; an explicit settings override disables that move."""
    from codespyglass.insights import llm
    from codespyglass.optional_tools import tool_cache_root
    from codespyglass.project_preferences import default_config_dir

    environ = os.environ if environ is None else environ
    plans = []
    if not environ.get("CODESPYGLASS_CONFIG_DIR"):
        plans.append(
            Migration(
                "saved settings",
                default_config_dir(LEGACY_DISPLAY_NAME, LEGACY_FOLDER_NAME),
                default_config_dir(),
            )
        )
    plans.append(
        Migration(
            "tool cache",
            tool_cache_root(LEGACY_DISPLAY_NAME, LEGACY_FOLDER_NAME),
            tool_cache_root(),
        )
    )
    plans.append(
        Migration("model-response cache", llm.cache_root(LEGACY_FOLDER_NAME), llm.cache_root())
    )
    unique: dict[Path, Migration] = {}
    for plan in plans:
        unique.setdefault(plan.current, plan)
    return list(unique.values())


def migrate_legacy_folders(
    environ: Mapping[str, str] | None = None, stream: TextIO | None = None
) -> dict[str, Outcome]:
    """Adopt each former folder once and say so in one line; contents are never printed."""
    stream = stream or sys.stderr
    outcomes: dict[str, Outcome] = {}
    for plan in planned_migrations(environ):
        outcome = migrate_once(plan.legacy, plan.current)
        outcomes[plan.label] = outcome
        old, new = _display(plan.legacy), _display(plan.current)
        if outcome == "moved":
            print(f"{_PROGRAM}: moved your {plan.label} from {old} to {new}.", file=stream)
        elif outcome == "failed":
            print(
                f"{_PROGRAM}: could not move your {plan.label} from {old} to {new}; the old "
                f"folder was left unchanged. Quit {_PROGRAM}, then move or rename it yourself.",
                file=stream,
            )
        elif outcome == "linked":
            print(
                f"{_PROGRAM}: {old} is a link and was not moved; "
                f"move your {plan.label} to {new} yourself.",
                file=stream,
            )
    return outcomes


def startup() -> None:
    """Run once per process before any command reads settings or caches."""
    global _migrated
    warn_stale_environment()
    if _migrated:
        return
    _migrated = True
    try:
        migrate_legacy_folders()
    except Exception as exc:  # noqa: BLE001 - adoption must never block the command
        print(
            f"{_PROGRAM}: earlier settings were not adopted ({type(exc).__name__}).",
            file=sys.stderr,
        )
