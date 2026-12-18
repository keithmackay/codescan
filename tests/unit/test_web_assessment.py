"""Website orchestration uses fixtures, without navigating arbitrary public pages."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Self

import pytest

from codespyglass import web_assessment as web
from codespyglass import web_cli, web_runtime
from codespyglass.run_contact import RunContact


@pytest.fixture
def adapters(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    statistics: dict[str, Any] = {"blocked": 0, "deadline_reached": False}
    calls: list[dict[str, Any]] = []

    class Proxy:
        url = "http://127.0.0.1:54321"

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def stats(self) -> dict[str, Any]:
            return statistics.copy()

    def run(url: str, tools: list[str], device: str, proxy: str, **kwargs: Any) -> dict[str, Any]:
        calls.append({"url": url, "tools": tools, "device": device, "proxy": proxy})
        return {
            "tools": [
                {
                    "id": tool,
                    "status": "completed",
                    "scores": {"performance": 91} if tool == "lighthouse" else {},
                    "browser": {"version": "159.0.8154.6"},
                }
                for tool in tools
            ]
        }

    monkeypatch.setattr(web, "resolve_public_target", lambda _: None)
    monkeypatch.setattr(web, "PublicWebProxy", Proxy)
    monkeypatch.setattr(web, "run_browser_tools", run)
    calls.append(statistics)
    return calls


def test_separate_local_checks_and_contact(adapters: list[dict[str, Any]]) -> None:
    result = web.assess_website(
        "https://example.com/#x",
        ["lighthouse", "axe"],
        contact=RunContact("Test person", "test@example.com"),
    )
    assert result["target"]["url"] == "https://example.com/"
    assert result["status"] == "completed"
    assert [row["tool_id"] for row in result["runs"]] == ["lighthouse", "axe"]
    assert result["runs"][1]["scores"] == {}
    assert result["run_contact"]["email"] == "test@example.com"
    assert "127.0.0.1" in adapters[1]["proxy"]


def test_proxy_blocks_make_coverage_partial(adapters: list[dict[str, Any]]) -> None:
    adapters[0]["blocked"] = 1
    result = web.assess_website("https://example.com", ["axe"])
    assert result["status"] == "partial"
    assert result["runs"][0]["status"] == "partial"
    assert result["runs"][0]["coverage"]["public_proxy"]["blocked"] == 1


def test_missing_runtime_is_unavailable_without_scores(
    adapters: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(*args: object, **kwargs: object) -> None:
        raise web_runtime.WebRuntimeError("Run codespyglass-web tools prepare.")

    monkeypatch.setattr(web, "run_browser_tools", unavailable)
    result = web.assess_website("https://example.com", ["lighthouse", "axe"])
    assert result["status"] == "unavailable"
    assert all(not row["scores"] for row in result["runs"])
    assert "tools prepare" in result["runs"][0]["reason"]


@pytest.mark.parametrize(
    "tools,device",
    [([], "mobile"), (["bogus"], "mobile"), (["axe", "axe"], "mobile"), (["axe"], "bad")],
)
def test_invalid_selection(tools: list[str], device: str) -> None:
    with pytest.raises(ValueError):
        web.assess_website("https://example.com", tools, device=device)


def test_cli_defaults_and_alias(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from codespyglass.cli import main

    observed: list[tuple[str, list[str]]] = []

    def assess(url: str, tools: list[str], **kwargs: Any) -> dict[str, Any]:
        observed.append((url, tools))
        return {"status": "completed"}

    monkeypatch.setattr(web_cli, "assess_website", assess)
    monkeypatch.setattr(
        web_cli, "write_website_report", lambda payload, output: tmp_path / "report.html"
    )
    assert main(["web", "https://example.com"]) == 0
    assert observed == [("https://example.com", ["lighthouse", "axe"])]
    assert main(["web", "https://example.com", "--pagespeed"]) == 0
    assert observed[-1][1] == ["pagespeed"]


def test_partial_contact_rejected_without_echo(capsys: pytest.CaptureFixture[str]) -> None:
    assert web_cli.main(["https://example.com", "--contact-name", "PRIVATE-NAME"]) == 2
    assert "PRIVATE-NAME" not in capsys.readouterr().err


def test_cli_no_implicit_preparation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        web_cli, "prepare_runtime", lambda: pytest.fail("scan must never install tools")
    )
    monkeypatch.setattr(web_cli, "assess_website", lambda *a, **k: {"status": "unavailable"})
    monkeypatch.setattr(web_cli, "write_website_report", lambda *a: tmp_path / "report.html")
    assert web_cli.main(["https://example.com", "--axe"]) == 1


def test_runtime_strips_secrets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAGESPEED_API_KEY", "PRIVATE-KEY")
    monkeypatch.setenv("NODE_OPTIONS", "--require=/untrusted.js")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "PRIVATE-CLOUD-KEY")
    environment = web_runtime._environment(
        tmp_path, tmp_path / "runtime", Path("/node/bin/node"), prepare=False
    )
    assert not {"PAGESPEED_API_KEY", "NODE_OPTIONS", "AWS_SECRET_ACCESS_KEY"} & environment.keys()
    assert "PLAYWRIGHT_BROWSERS_PATH" in environment


def test_report_exact_json_and_symlink_guard(
    adapters: list[dict[str, Any]], tmp_path: Path
) -> None:
    result = web.assess_website("https://example.com", ["axe"])
    report = web.write_website_report(result, tmp_path / "out")
    assert report.is_file()
    assert json.loads(report.with_name("results.json").read_text()) == result
    if not hasattr(Path, "symlink_to"):
        return
    try:
        report.unlink()
        report.symlink_to(tmp_path / "unrelated")
    except OSError:
        pytest.skip("Symlink creation unavailable on this platform")
    with pytest.raises(ValueError, match="regular"):
        web.write_website_report(result, report.parent)


def test_packaged_assets_are_locked() -> None:
    package = json.loads((web_runtime.ASSETS / "package.json").read_text())
    lock = json.loads((web_runtime.ASSETS / "package-lock.json").read_text())
    assert package["dependencies"] == lock["packages"][""]["dependencies"]
    assert package["dependencies"] == {
        "lighthouse": "13.7.0",
        "axe-core": "4.14.1",
        "playwright": "1.65.2",
    }
    assert "--no-sandbox" not in (web_runtime.ASSETS / "runner.mjs").read_text()


def test_runtime_deadline_terminates_process(tmp_path: Path) -> None:
    with pytest.raises(web_runtime.WebRuntimeError, match="time limit"):
        web_runtime._execute(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            tmp_path,
            workspace=tmp_path,
            timeout=0.15,
        )


def test_runtime_caps_output(tmp_path: Path) -> None:
    with pytest.raises(web_runtime.WebRuntimeError, match="output limit"):
        web_runtime._execute(
            [sys.executable, "-c", "print('x' * 100000)"],
            tmp_path,
            workspace=tmp_path,
            output_limit=1024,
        )


def test_deleted_browser_is_not_ready(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(web_runtime, "_node", lambda: Path(sys.executable))
    monkeypatch.setattr(web_runtime, "runtime_directory", lambda: tmp_path)
    (tmp_path / "ready.json").write_text("{}")
    for name in web_runtime.ASSET_FILES:
        (tmp_path / name).write_bytes((web_runtime.ASSETS / name).read_bytes())
    for package, version in {
        "lighthouse": "13.7.0",
        "axe-core": "4.14.1",
        "playwright": "1.65.2",
    }.items():
        directory = tmp_path / "node_modules" / package
        directory.mkdir(parents=True)
        (directory / "package.json").write_text(json.dumps({"version": version}))
    monkeypatch.setattr(
        web_runtime, "_execute", lambda *a, **k: (0, str(tmp_path / "browsers" / "missing"))
    )
    assert web_runtime.runtime_status()["prepared"] is False
    (tmp_path / "node_modules" / "lighthouse" / "package.json").write_text("[]")
    assert web_runtime.runtime_status()["prepared"] is False


def test_setup_io_failure_has_static_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail() -> None:
        raise PermissionError("PRIVATE-LOCAL-PATH")

    monkeypatch.setattr(web_cli, "prepare_runtime", fail)
    assert web_cli.main(["tools", "prepare"]) == 1
    captured = capsys.readouterr()
    assert "PRIVATE-LOCAL-PATH" not in captured.err
    assert "permissions" in captured.err
