"""Read-only preflight checks for local container runtimes."""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
from typing import Any

_VERSION_RE = re.compile(r"(?i)\bversion\s+v?([0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?)")
_REMOTE_ENV_VARS = {
    "DOCKER_HOST",
    "DOCKER_CONTEXT",
    "DOCKER_TLS_VERIFY",
    "DOCKER_CERT_PATH",
    "CONTAINER_HOST",
    "CONTAINER_CONNECTION",
}


def _local_environment() -> dict[str, str]:
    """Avoid accidentally probing a remote engine selected by environment variables."""
    return {key: value for key, value in os.environ.items() if key not in _REMOTE_ENV_VARS}


def _run(arguments: list[str], timeout_seconds: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        arguments,
        capture_output=True,
        check=False,
        encoding="utf-8",
        errors="replace",
        env=_local_environment(),
        shell=False,
        timeout=timeout_seconds,
    )


def _version(text: str) -> str | None:
    match = _VERSION_RE.search(text)
    return match.group(1) if match else None


def _plain_version(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    match = re.fullmatch(
        r"v?([0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]+)?)",
        value.strip(),
    )
    return match.group(1) if match else None


def _docker_local_endpoint(executable: str, timeout_seconds: int) -> tuple[str | None, str]:
    try:
        result = _run(
            [
                executable,
                "--context",
                "default",
                "context",
                "inspect",
                "default",
                "--format",
                "{{.Endpoints.docker.Host}}",
            ],
            timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return None, "timed_out"
    except OSError:
        return None, "unavailable"

    if result.returncode != 0:
        return None, "unavailable"
    endpoint = result.stdout.strip()
    local = endpoint.startswith(("unix://", "npipe://")) or bool(
        re.match(r"(?i)^tcp://(?:localhost|127(?:\.\d{1,3}){3}|\[::1\]):", endpoint)
    )
    if not local:
        return endpoint, "remote_context_skipped"
    return endpoint, "local"


def _check_docker(timeout_seconds: int) -> dict[str, Any]:
    executable = shutil.which("docker")
    if executable is None:
        return {
            "runtime": "docker",
            "binary_available": False,
            "version": None,
            "engine_status": "not_installed",
            "detail": "Docker CLI was not found on PATH.",
        }

    try:
        client = _run([executable, "--version"], timeout_seconds)
    except subprocess.TimeoutExpired:
        return {
            "runtime": "docker",
            "binary_available": True,
            "version": None,
            "engine_status": "timed_out",
            "detail": "Docker CLI version check timed out.",
        }
    except OSError:
        return {
            "runtime": "docker",
            "binary_available": True,
            "version": None,
            "engine_status": "unavailable",
            "detail": "Docker CLI could not be started.",
        }

    client_version = _version(client.stdout) if client.returncode == 0 else None
    _endpoint, endpoint_status = _docker_local_endpoint(executable, timeout_seconds)
    if endpoint_status != "local":
        details = {
            "remote_context_skipped": (
                "Docker's default context is not a local endpoint; no remote engine was contacted."
            ),
            "timed_out": "Docker context inspection timed out.",
            "unavailable": "Docker's default context could not be inspected.",
        }
        return {
            "runtime": "docker",
            "binary_available": True,
            "version": client_version,
            "engine_status": endpoint_status,
            "detail": details[endpoint_status],
        }

    try:
        server = _run(
            [
                executable,
                "--context",
                "default",
                "version",
                "--format",
                "{{.Server.Version}}",
            ],
            timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return {
            "runtime": "docker",
            "binary_available": True,
            "version": client_version,
            "engine_status": "timed_out",
            "detail": "Local Docker engine version check timed out.",
        }
    except OSError:
        return {
            "runtime": "docker",
            "binary_available": True,
            "version": client_version,
            "engine_status": "unavailable",
            "detail": "Local Docker engine could not be queried.",
        }

    server_version = _version(server.stdout) or _plain_version(server.stdout)
    available = server.returncode == 0 and bool(server_version)
    return {
        "runtime": "docker",
        "binary_available": True,
        "version": client_version,
        "engine_version": server_version if available else None,
        "engine_status": "available" if available else "unavailable",
        "detail": (
            "Local Docker engine is reachable."
            if available
            else "Local Docker engine is not reachable."
        ),
    }


def _podman_versions(output: str) -> tuple[str | None, str | None]:
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return _version(output), None
    if not isinstance(data, dict):
        return None, None
    client = data.get("Client")
    server = data.get("Server")
    client_version = _plain_version(client.get("Version")) if isinstance(client, dict) else None
    server_version = _plain_version(server.get("Version")) if isinstance(server, dict) else None
    return (
        client_version,
        server_version,
    )


def _check_podman(timeout_seconds: int) -> dict[str, Any]:
    executable = shutil.which("podman")
    if executable is None:
        return {
            "runtime": "podman",
            "binary_available": False,
            "version": None,
            "engine_status": "not_installed",
            "detail": "Podman CLI was not found on PATH.",
        }
    try:
        result = _run(
            [executable, "--remote=false", "version", "--format", "json"],
            timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return {
            "runtime": "podman",
            "binary_available": True,
            "version": None,
            "engine_status": "timed_out",
            "detail": "Local Podman version check timed out.",
        }
    except OSError:
        return {
            "runtime": "podman",
            "binary_available": True,
            "version": None,
            "engine_status": "unavailable",
            "detail": "Podman CLI could not be started.",
        }

    client_version, server_version = _podman_versions(result.stdout)
    available = result.returncode == 0 and (
        client_version is not None or server_version is not None
    )
    return {
        "runtime": "podman",
        "binary_available": True,
        "version": client_version,
        "engine_version": server_version,
        "engine_status": "available" if available else "unavailable",
        "detail": (
            "Local Podman engine is available."
            if available
            else "Local Podman engine could not be queried."
        ),
    }


def check_container_runtimes(timeout_seconds: int = 5) -> dict[str, Any]:
    """Inspect local Docker/Podman availability without pulling images or scanning files."""
    if not 1 <= timeout_seconds <= 30:
        raise ValueError("timeout_seconds must be between 1 and 30")

    runtimes = [_check_docker(timeout_seconds), _check_podman(timeout_seconds)]
    return {
        "schema_version": "1.0",
        "host": {"os": platform.system(), "architecture": platform.machine()},
        "runtimes": runtimes,
        "local_runtime_available": any(item["engine_status"] == "available" for item in runtimes),
        "image_pull_performed": False,
        "project_scanned": False,
        "container_analysis_implemented": False,
    }


def render_preflight_text(result: dict[str, Any]) -> str:
    host = result["host"]
    lines = [
        "CodeSpyglass container runtime preflight",
        f"Host: {host['os']} / {host['architecture']}",
    ]
    for runtime in result["runtimes"]:
        version = f" (client {runtime['version']})" if runtime.get("version") else ""
        engine_version = (
            f"; engine {runtime['engine_version']}" if runtime.get("engine_version") else ""
        )
        lines.append(
            f"{runtime['runtime'].title()}: {runtime['engine_status']}"
            f"{version}{engine_version} — {runtime['detail']}"
        )
    lines.extend(
        [
            (
                "Local container runtime available: "
                f"{'yes' if result['local_runtime_available'] else 'no'}"
            ),
            "No images pulled; no project scanned.",
            "Container bundle preparation and execution are not implemented yet.",
        ]
    )
    return "\n".join(lines)
