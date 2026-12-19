"""Native parser regressions run out-of-process so a crash cannot kill pytest."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from codespyglass.languages import treesitter


def test_runtime_version_gates_the_upstream_progress_callback_bug():
    assert treesitter._SAFE_PROGRESS_CALLBACK is (sys.version_info >= (3, 14))


def test_older_python_uses_bytes_and_exact_native_deadline(monkeypatch):
    observed = {}
    root = SimpleNamespace(has_error=False)

    class Parser:
        def __init__(self, language, *, timeout_micros):
            self.timeout_micros = timeout_micros

        def parse(self, source, **kwargs):
            observed.update(source=source, kwargs=kwargs, timeout=self.timeout_micros)
            return SimpleNamespace(root_node=root)

    monkeypatch.setattr(treesitter, "_SAFE_PROGRESS_CALLBACK", False)
    monkeypatch.setattr(treesitter, "_language", lambda _: None)
    monkeypatch.setattr(treesitter, "Parser", Parser)
    assert treesitter.parse_source("ruby", b"def plain; 1; end") is root
    assert observed == {"source": b"def plain; 1; end", "kwargs": {}, "timeout": 2_000_000}


def test_newer_python_keeps_chunked_input_and_cooperative_deadline(monkeypatch):
    ticks = iter((10.0, 11.99, 12.01))
    root = SimpleNamespace(has_error=False)

    class Parser:
        def __init__(self, language):
            pass

        def parse(self, read, **kwargs):
            assert read(1, object()) == b"bc"
            callback = kwargs["progress_callback"]
            assert callback(1, False) is False
            assert callback(2, False) is True
            return SimpleNamespace(root_node=root)

    monkeypatch.setattr(treesitter, "_SAFE_PROGRESS_CALLBACK", True)
    monkeypatch.setattr(treesitter, "_language", lambda _: None)
    monkeypatch.setattr(treesitter, "Parser", Parser)
    monkeypatch.setattr(treesitter, "monotonic", lambda: next(ticks))
    assert treesitter.parse_source("ruby", b"abc") is root


@pytest.mark.parametrize("safe_callback", [False, True])
def test_error_recovered_tree_stays_unavailable_to_strict_parse(monkeypatch, safe_callback):
    failed_tree = SimpleNamespace(root_node=SimpleNamespace(has_error=True))

    class Parser:
        def __init__(self, language, **kwargs):
            pass

        def parse(self, source, **kwargs):
            return failed_tree

    monkeypatch.setattr(treesitter, "_SAFE_PROGRESS_CALLBACK", safe_callback)
    monkeypatch.setattr(treesitter, "_language", lambda _: None)
    monkeypatch.setattr(treesitter, "Parser", Parser)
    with pytest.raises(ValueError, match="source syntax unavailable"):
        treesitter.parse_source("ruby", b"invalid")


@pytest.mark.parametrize("safe_callback", [False, True])
def test_cancelled_parse_reports_deadline_not_malformed(monkeypatch, safe_callback):
    class Parser:
        def __init__(self, language, **kwargs):
            pass

        def parse(self, source, **kwargs):
            return None

    monkeypatch.setattr(treesitter, "_SAFE_PROGRESS_CALLBACK", safe_callback)
    monkeypatch.setattr(treesitter, "_language", lambda _: None)
    monkeypatch.setattr(treesitter, "Parser", Parser)
    for parse in (treesitter.parse_source, treesitter.parse_source_tolerant):
        with pytest.raises(treesitter.ParseDeadlineExceeded) as raised:
            parse("ruby", b"slow")
        assert raised.value.seconds == treesitter._PARSE_TIMEOUT_SECONDS


def test_deadline_scales_with_file_size_up_to_a_cap():
    chunk = treesitter._PARSE_TIMEOUT_CHUNK_BYTES
    assert treesitter.parse_deadline_seconds(0) == 2
    assert treesitter.parse_deadline_seconds(chunk - 1) == 2
    assert treesitter.parse_deadline_seconds(chunk) == 3
    assert treesitter.parse_deadline_seconds(2 * 1024 * 1024) == 10
    assert treesitter.parse_deadline_seconds(10**9) == treesitter._PARSE_TIMEOUT_MAX_SECONDS


def test_large_source_gets_the_scaled_native_deadline(monkeypatch):
    observed = {}

    class Parser:
        def __init__(self, language, *, timeout_micros):
            observed["timeout"] = timeout_micros

        def parse(self, source, **kwargs):
            return SimpleNamespace(root_node=SimpleNamespace(has_error=False))

    monkeypatch.setattr(treesitter, "_SAFE_PROGRESS_CALLBACK", False)
    monkeypatch.setattr(treesitter, "_language", lambda _: None)
    monkeypatch.setattr(treesitter, "Parser", Parser)
    treesitter.parse_source("ruby", b" " * (512 * 1024))
    assert observed["timeout"] == 4_000_000


def test_native_language_profiles_validate_in_fresh_subprocess():
    # Ruby/Kotlin/Scala/Bash/PowerShell together triggered the 3.11 CI crash.
    # Add original language packs and native grammars to exercise both parser
    # paths on the supported CI interpreter matrix, not merely a mocked parser.
    program = """
import json
from codespyglass.languages.validation import validate_packs
result = validate_packs([
    'javascript', 'typescript', 'java', 'csharp', 'php', 'ruby', 'kotlin',
    'scala', 'bash', 'powershell', 'go', 'c', 'cpp', 'rust', 'terraform', 'bicep'
])
assert result['passed'], json.dumps(result)
print('native profiles validated', len(result['packs']))
"""
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
    completed = subprocess.run(
        [sys.executable, "-X", "faulthandler", "-c", program],
        check=False,
        capture_output=True,
        text=True,
        timeout=45,
        env=environment,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "native profiles validated 16" in completed.stdout
