"""Stream ``git log`` output record by record under a deadline.

History readers used to capture a command's whole output and cap it by bytes, so a
large, busy repository's ``--numstat`` output hit the byte cap long before the commit
limit and only a few weeks of history were measured. This module reads Git's stdout
through a pipe, splits it into tokens (lines, or NUL-separated fields with ``-z``) and
groups the tokens into commit records, so a reader can aggregate each commit and keep
nothing else. History is then bounded by the reader's commit count (``--max-count``)
and time window (``--since``/``--until``), not by output size.

Memory stays bounded: one token is at most ``max_token_bytes`` and one record keeps at
most ``max_record_tokens`` tokens and ``max_record_bytes`` bytes; anything beyond is
counted and dropped, never buffered. The deadline kills Git, and so does a reader that
stops early. A record is yielded only once it is known to be complete: when the next
record starts, or when Git exits successfully. The record a deadline or a Git failure
cut short is dropped, so readers count whole commits only.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import IO, Self

from codespyglass.git_partial_clone import failure_category

MAX_TOKEN_BYTES = 1024 * 1024
MAX_RECORD_TOKENS = 100_000
MAX_RECORD_BYTES = 16 * 1024 * 1024
MAX_GIT_ERROR_BYTES = 64 * 1024
MAX_GIT_ERROR_FILE_BYTES = 16 * 1024 * 1024
_READ_CHUNK = 64 * 1024

# ``is_header(previous_token, token)`` says whether ``token`` starts a commit record.
HeaderTest = Callable[[str | None, str], bool]


def git_environment() -> dict[str, str]:
    """A local-only, prompt-free Git environment that ignores the caller's repository."""
    environment = os.environ.copy()
    environment.update(
        {
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_PAGER": "cat",
            "LC_ALL": "C",
        }
    )
    # Never inherit an unrelated Git repository selected in the caller's shell.
    for name in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_REPLACE_REF_BASE",
        "GIT_SHALLOW_FILE",
    ):
        environment.pop(name, None)
    return environment


def git_command(root: Path, args: Sequence[str]) -> list[str]:
    return [
        "git",
        "--no-pager",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "log.showSignature=false",
        "-c",
        "core.quotePath=true",
        "-c",
        "i18n.logOutputEncoding=UTF-8",
        "-C",
        str(root),
        *args,
    ]


@dataclass
class GitRecord:
    """One commit record: its tokens, and how many tokens a size cap dropped."""

    tokens: list[str] = field(default_factory=list)
    dropped_tokens: int = 0
    size: int = 0


@dataclass
class StreamOutcome:
    """How a stream ended. ``returncode`` is None when Git was stopped or never ran."""

    returncode: int | None = None
    category: str | None = None
    # A fixed, sanitized reason when Git could not be started or read; never raw stderr.
    reason: str | None = None
    timed_out: bool = False
    stopped_by_reader: bool = False
    records: int = 0
    oversized_records: int = 0
    overlong_tokens: int = 0
    invalid_text_tokens: int = 0
    record_token_limit: int = MAX_RECORD_TOKENS

    @property
    def complete(self) -> bool:
        return self.returncode == 0 and not self.timed_out and not self.stopped_by_reader


class GitLogStream:
    """Iterate over the commit records of one Git command, then read ``outcome``.

    Use as a context manager so Git is always reaped::

        with GitLogStream(root, args, timeout=20, is_header=...) as stream:
            for record in stream:
                ...
        stream.outcome
    """

    def __init__(
        self,
        root: Path,
        args: Sequence[str],
        *,
        timeout: float,
        is_header: HeaderTest,
        separator: bytes = b"\n",
        max_token_bytes: int = MAX_TOKEN_BYTES,
        max_record_tokens: int = MAX_RECORD_TOKENS,
        max_record_bytes: int = MAX_RECORD_BYTES,
    ) -> None:
        if len(separator) != 1:
            raise ValueError("the token separator must be one byte")
        self.timeout = timeout
        self.outcome = StreamOutcome(record_token_limit=max_record_tokens)
        self._command = git_command(root, args)
        self._is_header = is_header
        self._separator = separator
        self._max_token_bytes = max_token_bytes
        self._max_record_tokens = max_record_tokens
        self._max_record_bytes = max_record_bytes
        self._process: subprocess.Popen[bytes] | None = None
        self._errors: IO[bytes] | None = None
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()
        self._started = 0.0
        self._finished = False

    def __enter__(self) -> Self:
        self._started = time.monotonic()
        try:
            self._errors = tempfile.TemporaryFile()
            self._process = subprocess.Popen(
                self._command,
                stdout=subprocess.PIPE,
                stderr=self._errors,
                bufsize=0,
                env=git_environment(),
            )
        except OSError:
            self.outcome.reason = "Git could not be started or its output could not be read."
            self._close_errors()
            return self
        self._timer = threading.Timer(max(0.0, self.timeout), self._expire)
        self._timer.daemon = True
        self._timer.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._finish(reader_stopped=True)

    def _expire(self) -> None:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                self.outcome.timed_out = True
                self._process.kill()

    def _kill(self) -> None:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                self._process.kill()

    def _close_errors(self) -> None:
        if self._errors is not None:
            self._errors.close()
            self._errors = None

    def _finish(self, *, reader_stopped: bool) -> None:
        if self._finished:
            return
        self._finished = True
        if self._timer is not None:
            self._timer.cancel()
        process = self._process
        if process is not None:
            if process.poll() is None:
                if reader_stopped and not self.outcome.timed_out:
                    self.outcome.stopped_by_reader = True
                self._kill()
            if process.stdout is not None:
                process.stdout.close()
            process.wait()
            if not self.outcome.timed_out and not self.outcome.stopped_by_reader:
                self.outcome.returncode = process.returncode
                if process.returncode != 0 and self._errors is not None:
                    self._errors.seek(0)
                    self.outcome.category = failure_category(
                        self._errors.read(MAX_GIT_ERROR_BYTES).decode("utf-8", "replace"),
                        process.returncode,
                    )
        self._close_errors()

    def _decode(self, token: bytes) -> str:
        try:
            return token.decode("utf-8")
        except UnicodeDecodeError:
            self.outcome.invalid_text_tokens += 1
            return token.decode("utf-8", "replace")

    def _tokens(self) -> Iterator[str]:
        """Yield whole tokens; a token cut by a stop is never yielded."""
        process = self._process
        if process is None or process.stdout is None:
            return
        descriptor = process.stdout.fileno()
        pending = bytearray()
        skipping = False
        while True:
            if time.monotonic() - self._started >= self.timeout:
                self._expire()
            if self.outcome.timed_out:
                self._finish(reader_stopped=False)
                return
            if (
                self._errors is not None
                and os.fstat(self._errors.fileno()).st_size > MAX_GIT_ERROR_FILE_BYTES
            ):
                self._kill()
                self.outcome.reason = "Git error output exceeded the collection limit."
                self._finish(reader_stopped=False)
                return
            try:
                chunk = os.read(descriptor, _READ_CHUNK)
            except OSError:
                self.outcome.reason = "Git could not be started or its output could not be read."
                self._finish(reader_stopped=False)
                return
            if not chunk:
                break
            start = 0
            while True:
                end = chunk.find(self._separator, start)
                if end < 0:
                    if not skipping:
                        pending += chunk[start:]
                        if len(pending) > self._max_token_bytes:
                            self.outcome.overlong_tokens += 1
                            pending.clear()
                            skipping = True
                    break
                piece = chunk[start:end]
                start = end + 1
                if skipping:
                    skipping = False
                    continue
                if pending:
                    pending += piece
                    token = bytes(pending)
                    pending.clear()
                else:
                    token = piece
                if len(token) > self._max_token_bytes:
                    self.outcome.overlong_tokens += 1
                    continue
                yield self._decode(token)
        # End of output: the final token is whole only if Git exited successfully.
        try:
            process.wait(timeout=max(0.0, self.timeout - (time.monotonic() - self._started)))
        except subprocess.TimeoutExpired:
            self._expire()
        self._finish(reader_stopped=False)
        if pending and not skipping and self.outcome.returncode == 0:
            yield self._decode(bytes(pending))

    def __iter__(self) -> Iterator[GitRecord]:
        record: GitRecord | None = None
        previous: str | None = None
        for token in self._tokens():
            if self._is_header(previous, token):
                if record is not None:
                    yield self._emit(record)
                record = GitRecord()
            previous = token
            if record is None:
                continue
            size = len(token)
            if (
                len(record.tokens) >= self._max_record_tokens
                or record.size + size > self._max_record_bytes
            ):
                record.dropped_tokens += 1
                continue
            record.tokens.append(token)
            record.size += size
        # Only a successful exit proves the last record complete.
        if record is not None and self.outcome.returncode == 0:
            yield self._emit(record)

    def _emit(self, record: GitRecord) -> GitRecord:
        self.outcome.records += 1
        if record.dropped_tokens:
            self.outcome.oversized_records += 1
        return record


def stream_notes(outcome: StreamOutcome) -> list[str]:
    """Reasons for data a size cap dropped or Git text that had to be replaced."""
    notes = []
    if outcome.oversized_records:
        notes.append(
            f"{outcome.oversized_records:,} very large commit(s) exceeded the per-commit "
            f"detail limit ({outcome.record_token_limit:,} entries); their excess file entries were "
            "not counted."
        )
    if outcome.overlong_tokens:
        notes.append(
            "Some overlong Git output lines exceeded the line-size limit and were skipped."
        )
    if outcome.invalid_text_tokens:
        notes.append("Some Git output was not valid UTF-8; the affected text was replaced.")
    return notes
