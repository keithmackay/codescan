"""Small first-run choices and report destinations outside the scanned folder."""

from __future__ import annotations

import json
import os
import re
import stat
import tempfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from codespyglass.project_preferences import ProjectPreferencesError, _config_base

_MAX_BYTES = 16 * 1024
_TOOL_ID = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")


class SetupPreferencesError(ValueError):
    """Setup choices or their storage location are unavailable."""


@dataclass(frozen=True)
class SetupPreferences:
    last_folder: str | None = None
    selected_tools: tuple[str, ...] | None = None
    online_metadata: bool = True

    def __post_init__(self) -> None:
        if self.last_folder is not None and (
            not isinstance(self.last_folder, str)
            or len(self.last_folder) > 4096
            or not Path(self.last_folder).is_absolute()
            or "\x00" in self.last_folder
        ):
            raise SetupPreferencesError("invalid last folder in setup preferences")
        if self.selected_tools is not None and (
            not isinstance(self.selected_tools, tuple)
            or len(self.selected_tools) > 64
            or any(
                not isinstance(tool, str) or not _TOOL_ID.fullmatch(tool)
                for tool in self.selected_tools
            )
            or len(set(self.selected_tools)) != len(self.selected_tools)
        ):
            raise SetupPreferencesError("invalid tools in setup preferences")
        if type(self.online_metadata) is not bool:
            raise SetupPreferencesError("invalid metadata choice in setup preferences")


def _outside_target(path: Path, target: Path | None) -> None:
    try:
        resolved = path.resolve()
        if target is not None and resolved.is_relative_to(target.resolve()):
            raise SetupPreferencesError(
                "CodeSpyglass settings and reports must be outside the scan folder"
            )
        if any(part.is_symlink() for part in (path, *path.parents)):
            raise SetupPreferencesError("CodeSpyglass setup storage must not use symbolic links")
    except (OSError, RuntimeError) as exc:
        raise SetupPreferencesError("CodeSpyglass setup storage could not be resolved") from exc


def setup_preferences_path(target: Path | None = None) -> Path:
    try:
        path = _config_base() / "setup-preferences.json"
    except ProjectPreferencesError as exc:
        raise SetupPreferencesError(str(exc)) from exc
    _outside_target(path, target)
    return path


def load_setup_preferences() -> SetupPreferences:
    path = setup_preferences_path()
    try:
        descriptor = os.open(
            path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        )
    except FileNotFoundError:
        return SetupPreferences()
    except OSError as exc:
        raise SetupPreferencesError("saved setup choices could not be opened") from exc
    try:
        with os.fdopen(descriptor, "rb") as stream:
            metadata = os.fstat(stream.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > _MAX_BYTES:
                raise SetupPreferencesError("saved setup choices must be a small regular file")
            content = stream.read(_MAX_BYTES + 1)
        if len(content) > _MAX_BYTES:
            raise SetupPreferencesError("saved setup choices exceed the size limit")
        value = json.loads(content.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise SetupPreferencesError("saved setup choices contain invalid JSON") from exc
    if (
        not isinstance(value, dict)
        or set(value) != {"schema_version", "last_folder", "selected_tools", "online_metadata"}
        or value.get("schema_version") != "1.0"
    ):
        raise SetupPreferencesError("saved setup choices have an unsupported format")
    tools = value["selected_tools"]
    if tools is not None and not isinstance(tools, list):
        raise SetupPreferencesError("invalid tools in setup preferences")
    return SetupPreferences(
        value["last_folder"], None if tools is None else tuple(tools), value["online_metadata"]
    )


def save_setup_preferences(target: Path, preferences: SetupPreferences) -> Path:
    path = setup_preferences_path(target)
    temporary: str | None = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        _outside_target(path, target)
        if path.exists() and not stat.S_ISREG(path.stat().st_mode):
            raise SetupPreferencesError("saved setup choices must be a regular file")
        descriptor, temporary = tempfile.mkstemp(prefix=".setup-", dir=path.parent)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump({"schema_version": "1.0", **asdict(preferences)}, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
    except OSError as exc:
        raise SetupPreferencesError("setup choices could not be saved") from exc
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
    return path


def create_report_directory(target: Path) -> Path:
    """Reserve a unique timestamped destination, never under the scan root."""
    override = os.environ.get("CODESPYGLASS_REPORTS_DIR")
    if override:
        base = Path(override).expanduser()
        if not base.is_absolute():
            raise SetupPreferencesError("CODESPYGLASS_REPORTS_DIR must be an absolute directory")
    else:
        base = setup_preferences_path(target).parent / "reports"
    _outside_target(base, target)
    label = re.sub(r"[^\w.-]+", "-", target.name, flags=re.UNICODE).strip(".-")[:70] or "project"
    stamp = datetime.now(UTC).strftime("%Y-%m-%d_%H%M%S")
    try:
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
        _outside_target(base, target)
        return Path(tempfile.mkdtemp(prefix=f"{label}-{stamp}-", dir=base))
    except OSError as exc:
        raise SetupPreferencesError("the CodeSpyglass reports folder could not be created") from exc


def create_standalone_report_directory() -> Path:
    """Reserve an assessment directory for public-website-only runs."""
    override = os.environ.get("CODESPYGLASS_REPORTS_DIR")
    if override:
        base = Path(override).expanduser()
        if not base.is_absolute():
            raise SetupPreferencesError("CODESPYGLASS_REPORTS_DIR must be an absolute directory")
    else:
        base = setup_preferences_path().parent / "reports"
    _outside_target(base, None)
    try:
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
        _outside_target(base, None)
        return Path(tempfile.mkdtemp(prefix="website-assessment-", dir=base))
    except OSError as exc:
        raise SetupPreferencesError("the CodeSpyglass reports folder could not be created") from exc
