"""Explicit preparation and bounded execution for optional website tools."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from codespyglass.optional_tools import tool_cache_dir

ASSETS = Path(__file__).parent / "data" / "web_tools"
ASSET_FILES = ("package.json", "package-lock.json", "runner.mjs")


class WebRuntimeError(RuntimeError):
    """Static diagnostics, excluding raw child output and environment secrets."""


def runtime_directory() -> Path:
    digest = hashlib.sha256()
    for name in ASSET_FILES:
        digest.update((ASSETS / name).read_bytes())
    return tool_cache_dir().parent / "website-tools" / digest.hexdigest()[:20]


def _environment(workspace: Path, directory: Path, node: Path, *, prepare: bool) -> dict[str, str]:
    home = workspace / "home"
    home.mkdir(exist_ok=True)
    env = {
        "PATH": str(node.parent) + os.pathsep + os.defpath,
        "HOME": str(home),
        "USERPROFILE": str(home),
        "TMPDIR": str(workspace),
        "TMP": str(workspace),
        "TEMP": str(workspace),
        "PLAYWRIGHT_BROWSERS_PATH": str(directory / "browsers"),
        "NO_COLOR": "1",
        "CI": "1",
        "LANG": "en_US.UTF-8",
    }
    for key in ("SystemRoot", "WINDIR", "COMSPEC"):
        if key in os.environ:
            env[key] = os.environ[key]
    if prepare:
        for key in (
            "HTTPS_PROXY",
            "HTTP_PROXY",
            "NO_PROXY",
            "https_proxy",
            "http_proxy",
            "no_proxy",
            "NODE_EXTRA_CA_CERTS",
            "SSL_CERT_FILE",
            "npm_config_cache",
        ):
            if key in os.environ:
                env[key] = os.environ[key]
    return env


def _kill(process: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        # Kill the owned browser descendants as well as the Node parent.
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
            timeout=10,
            check=False,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
    process.wait(timeout=10)


def _execute(
    arguments: list[str],
    directory: Path,
    *,
    workspace: Path,
    prepare: bool = False,
    timeout: float = 150,
    output_limit: int = 1024 * 1024,
) -> tuple[int, str]:
    options: dict[str, Any] = {
        "cwd": directory,
        "env": _environment(workspace, directory, Path(arguments[0]), prepare=prepare),
        "stdin": subprocess.DEVNULL,
        "shell": False,
    }
    if os.name != "nt":
        options["start_new_session"] = True
    started = time.monotonic()
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        try:
            with subprocess.Popen(arguments, stdout=stdout, stderr=stderr, **options) as process:
                try:
                    while process.poll() is None:
                        if time.monotonic() - started > timeout:
                            raise WebRuntimeError("Website tool exceeded its time limit.")
                        if (
                            os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size
                            > output_limit
                        ):
                            raise WebRuntimeError("Website tool exceeded its output limit.")
                        time.sleep(0.05)
                except BaseException:
                    _kill(process)
                    raise
                if (
                    os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size
                    > output_limit
                ):
                    raise WebRuntimeError("Website tool exceeded its output limit.")
                stdout.seek(0)
                return process.returncode, stdout.read(output_limit).decode(
                    "utf-8", errors="strict"
                )
        except (OSError, UnicodeError, subprocess.SubprocessError):
            raise WebRuntimeError(
                "Website runtime could not start or return valid output."
            ) from None


def _node() -> Path:
    executable = shutil.which("node")
    if not executable:
        raise WebRuntimeError(
            "Install Node.js 22.19 or newer, then run codespyglass-web tools prepare."
        )
    node = Path(executable).resolve()
    try:
        result = subprocess.run(
            [str(node), "--version"],
            capture_output=True,
            timeout=10,
            check=False,
            env={
                key: value
                for key, value in os.environ.items()
                if key in {"PATH", "SystemRoot", "WINDIR"}
            },
        )
        version = re.fullmatch(rb"v(\d+)\.(\d+)\.(\d+)\s*", result.stdout)
    except (OSError, subprocess.SubprocessError):
        version = None
    if version is None or tuple(map(int, version.groups())) < (22, 19, 0):
        raise WebRuntimeError("Node.js 22.19 or newer is required for website checks.")
    return node


def runtime_status() -> dict[str, Any]:
    directory = runtime_directory()
    try:
        node = _node()
    except WebRuntimeError as exc:
        return {"prepared": False, "reason": str(exc)}
    try:
        ready = (directory / "ready.json").is_file() and all(
            (directory / name).is_file()
            and (directory / name).read_bytes() == (ASSETS / name).read_bytes()
            for name in ASSET_FILES
        )
    except OSError:
        ready = False
    if ready:
        try:
            for package, version in {
                "lighthouse": "13.7.0",
                "axe-core": "4.14.1",
                "playwright": "1.65.2",
            }.items():
                installed = json.loads(
                    (directory / "node_modules" / package / "package.json").read_text(
                        encoding="utf-8"
                    )
                )
                ready = (
                    ready and isinstance(installed, dict) and installed.get("version") == version
                )
            with tempfile.TemporaryDirectory(prefix="codespyglass-web-status-") as temporary:
                code, value = _execute(
                    [
                        str(node),
                        "--input-type=module",
                        "-e",
                        "import {chromium} from 'playwright'; console.log(chromium.executablePath());",
                    ],
                    directory,
                    workspace=Path(temporary),
                    timeout=15,
                )
            browser = Path(value.strip())
            ready = (
                ready
                and code == 0
                and browser.is_relative_to(directory / "browsers")
                and browser.is_file()
            )
        except (OSError, ValueError, RecursionError, WebRuntimeError):
            ready = False
    return {
        "prepared": ready,
        "reason": "Ready."
        if ready
        else "Run codespyglass-web tools prepare once to install the optional tools and Chromium.",
        "node": str(node),
        "directory": str(directory),
    }


def prepare_runtime() -> dict[str, Any]:
    node = _node()
    npm = shutil.which("npm")
    npm_cli = Path(npm).resolve() if npm else None
    if npm_cli is not None and npm_cli.suffix.lower() in {".cmd", ".exe"}:
        npm_cli = node.parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
    if npm_cli is None or not npm_cli.is_file():
        raise WebRuntimeError("Install Node.js with npm, then retry tools prepare.")
    directory = runtime_directory()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = directory / ".preparing"
    try:
        lock.mkdir()
    except FileExistsError:
        raise WebRuntimeError(
            "Website preparation is already running. If interrupted, remove the .preparing directory in the website tools cache before retrying."
        ) from None
    try:
        (directory / "ready.json").unlink(missing_ok=True)
        for name in ASSET_FILES:
            shutil.copyfile(ASSETS / name, directory / name)
        with tempfile.TemporaryDirectory(prefix="codespyglass-web-prepare-") as temporary:
            workspace = Path(temporary)
            code, _ = _execute(
                [
                    str(node),
                    str(npm_cli),
                    "ci",
                    "--ignore-scripts",
                    "--no-audit",
                    "--no-fund",
                    "--registry=https://registry.npmjs.org",
                ],
                directory,
                workspace=workspace,
                prepare=True,
                timeout=600,
                output_limit=4 * 1024 * 1024,
            )
            if code:
                raise WebRuntimeError(
                    "Optional Node package installation failed. Check internet access and retry tools prepare."
                )
            playwright = directory / "node_modules" / "playwright" / "cli.js"
            code, _ = _execute(
                [str(node), str(playwright), "install", "chromium"],
                directory,
                workspace=workspace,
                prepare=True,
                timeout=600,
                output_limit=4 * 1024 * 1024,
            )
            if code:
                raise WebRuntimeError(
                    "Chromium preparation failed. Check internet access and browser system dependencies, then retry tools prepare."
                )
        (directory / "ready.json").write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "lighthouse": "13.7.0",
                    "axe": "4.14.1",
                    "playwright": "1.65.2",
                    "chromium_revision": "1255",
                }
            ),
            encoding="utf-8",
        )
        return runtime_status()
    finally:
        lock.rmdir()


def run_browser_tools(
    url: str,
    tools: list[str],
    device: str,
    proxy_url: str,
    *,
    browser: Path | None = None,
    finding_detail: bool = False,
) -> dict[str, Any]:
    status = runtime_status()
    if not status["prepared"]:
        raise WebRuntimeError(str(status["reason"]))
    directory = runtime_directory()
    config: dict[str, Any] = {
        "url": url,
        "tools": tools,
        "device": device,
        "proxy_server": proxy_url,
        # Opt-in page-specific evidence; the runner rejects anything but a boolean.
        "finding_detail": finding_detail is True,
    }
    if browser is not None:
        config["browser_executable_path"] = str(browser.resolve())
    with tempfile.TemporaryDirectory(prefix="codespyglass-web-run-") as temporary:
        workspace = Path(temporary)
        configuration = workspace / "config.json"
        configuration.write_text(json.dumps(config), encoding="utf-8")
        _, output = _execute(
            [str(_node()), str(directory / "runner.mjs"), "--config", str(configuration)],
            directory,
            workspace=workspace,
        )
    try:
        value = json.loads(output)
    except (ValueError, TypeError):
        raise WebRuntimeError("Website tools returned invalid results.") from None
    if (
        not isinstance(value, dict)
        or value.get("schema_version") != "1.0"
        or not isinstance(value.get("tools"), list)
    ):
        raise WebRuntimeError("Website tools returned an unsupported result format.")
    return value
