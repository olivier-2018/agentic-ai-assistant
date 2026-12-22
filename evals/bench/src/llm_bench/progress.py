"""Show what the benchmark is doing while it runs: log lines and a progress bar.

Purpose: a benchmark takes minutes to hours, and a thinking model can stay
silent for a minute per request. The operator must see at any moment that the
tool is working, how far it is, roughly how long is left, and the outcome of
every request as soon as it ends.

How: the runner reports to a ``ProgressListener``. ``ProgressDisplay`` turns
those reports into
- one timestamped log line per finished request (time to first visible word,
  writing speed, tokens, thinking, error), always;
- a single live progress bar line, redrawn every half second, only on an
  interactive terminal. In a log file or a pipe a bar would be noise.

Why the standard library and not a progress-bar package: the tool must run on
the server with nothing installed (see the package header).

Must not: print the server's address, prompts or answer text. Only numbers,
the model name, labels and the tool's own fixed error kinds are shown.

Thread safety: requests run in worker threads, and the bar is redrawn by its
own thread; every shared counter and every write is protected by one lock.
"""

from __future__ import annotations

import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, TextIO

from llm_bench.metrics import RunMetrics

#: Width of the bar itself, in characters.
BAR_WIDTH = 24
#: How often the live bar is redrawn on an interactive terminal.
REFRESH_SECONDS = 0.5
#: ANSI codes: go to the line start and erase it (the bar is redrawn in place).
_CLEAR_LINE = "\r\033[K"


@dataclass(frozen=True)
class RequestDone:
    """One finished request, as reported by the runner.

    ``kind`` is "warm-up" (not recorded in the results) or "run"; ``index`` and
    ``count`` place it within that kind for its prompt length (0-based index).
    """

    kind: str
    target_tokens: int
    index: int
    count: int
    slot: int
    metrics: RunMetrics


class ProgressListener(Protocol):
    """What the runner reports. ``chunk`` is called from worker threads."""

    def begin(self, total_requests: int) -> None:
        """The benchmark starts; ``total_requests`` includes warm-up requests."""

    def started(self, kind: str, target_tokens: int, index: int, count: int) -> None:
        """A warm-up request or a batch of simultaneous requests starts."""

    def chunk(self, is_answer: bool) -> None:
        """A piece of text arrived: visible answer (True) or hidden thinking."""

    def finished(self, done: RequestDone) -> None:
        """One request ended, successfully or not."""

    def skipped(self, requests: int, reason: str) -> None:
        """``requests`` planned requests will not be sent, for ``reason``."""

    def end(self) -> None:
        """The benchmark is over; stop redrawing."""


class SilentProgress:
    """A listener that shows nothing (library use and some tests)."""

    def begin(self, total_requests: int) -> None:
        """Do nothing."""

    def started(self, kind: str, target_tokens: int, index: int, count: int) -> None:
        """Do nothing."""

    def chunk(self, is_answer: bool) -> None:
        """Do nothing."""

    def finished(self, done: RequestDone) -> None:
        """Do nothing."""

    def skipped(self, requests: int, reason: str) -> None:
        """Do nothing."""

    def end(self) -> None:
        """Do nothing."""


def _duration(seconds: float) -> str:
    """Format seconds as M:SS or H:MM:SS."""
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def describe(done: RequestDone) -> str:
    """One log line for a finished request: numbers and fixed words only."""
    m = done.metrics
    where = f"length ~{done.target_tokens} {done.kind} {done.index + 1}/{done.count}"
    if done.slot:
        where += f" (simultaneous request {done.slot + 1})"
    thinking = "yes" if m.reasoning_chunks else "no"
    total = f"{m.total_s:.1f} s" if m.total_s is not None else "-"
    if m.error is not None:
        return f"{where}: ERROR {m.error} (thinking: {thinking}, {m.generated_tokens} tokens)"
    ttft = f"{m.ttft_s:.2f} s" if m.ttft_s is not None else "-"
    speed = f"{m.tok_s:.1f} tok/s" if m.tok_s is not None else "- tok/s"
    return (
        f"{where}: first word {ttft}, {speed}, {m.generated_tokens} tokens, "
        f"thinking: {thinking}, total {total}"
    )


class ProgressDisplay:
    """Log lines on ``stream``, plus a live bar when ``live`` is True.

    Args:
        stream: where to write (standard error, so the summary table on
            standard output stays clean for redirection).
        live: draw the in-place bar; pass True only for an interactive terminal.
        refresh_s: redraw interval of the bar; None means no redraw thread (the
            bar is then only redrawn by events; used by tests).
        clock: monotonic clock, replaceable for deterministic tests.
        now: wall clock for the log timestamps, replaceable for tests.
    """

    def __init__(
        self,
        stream: TextIO,
        live: bool,
        refresh_s: float | None = REFRESH_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        """Prepare the display; nothing is written before ``begin``."""
        self._stream = stream
        self._live = live
        self._refresh_s = refresh_s
        self._clock = clock
        self._now = now
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._ticker: threading.Thread | None = None
        self._start = 0.0
        self._total = 0
        self._done = 0
        self._current = ""
        self._chunks = 0
        self._thinking = False

    # -- listener interface -------------------------------------------------

    def begin(self, total_requests: int) -> None:
        """Remember the total, log it, and start redrawing the bar if live."""
        with self._lock:
            self._start = self._clock()
            self._total = total_requests
        self.log(f"{total_requests} requests to send (warm-up included)")
        if self._live and self._refresh_s is not None:
            self._ticker = threading.Thread(target=self._tick, daemon=True)
            self._ticker.start()

    def started(self, kind: str, target_tokens: int, index: int, count: int) -> None:
        """Note what is being sent now; without a bar, log it (else no sign of life)."""
        current = f"length ~{target_tokens}, {kind} {index + 1}/{count}"
        with self._lock:
            self._current = current
            self._chunks = 0
            self._thinking = False
        if not self._live:
            self.log(f"{current}: sent, waiting for the answer")
        else:
            self._redraw()

    def chunk(self, is_answer: bool) -> None:
        """Count one received piece of text (called from worker threads)."""
        with self._lock:
            self._chunks += 1
            self._thinking = not is_answer

    def finished(self, done: RequestDone) -> None:
        """Log the request's outcome and move the bar forward."""
        with self._lock:
            self._done += 1
        self.log(describe(done))

    def skipped(self, requests: int, reason: str) -> None:
        """Log why requests are skipped and take them off the bar's total."""
        with self._lock:
            self._total = max(self._total - requests, self._done)
        self.log(reason)

    def end(self) -> None:
        """Stop the redraw thread, erase the bar and log the elapsed time."""
        self._stop.set()
        if self._ticker is not None:
            self._ticker.join()
        with self._lock:
            elapsed = self._clock() - self._start
            if self._live:
                self._stream.write(_CLEAR_LINE)
        self.log(f"all requests done in {_duration(elapsed)}")

    # -- output ---------------------------------------------------------------

    def log(self, message: str) -> None:
        """Write one timestamped line, above the bar when it is shown."""
        stamp = self._now().strftime("%H:%M:%S")
        with self._lock:
            prefix = _CLEAR_LINE if self._live else ""
            self._stream.write(f"{prefix}{stamp} {message}\n")
            if self._live and not self._stop.is_set():
                self._stream.write(self._bar_locked())
            self._stream.flush()

    def bar(self) -> str:
        """The current bar text (without control codes)."""
        with self._lock:
            return self._bar_text_locked()

    def _redraw(self) -> None:
        with self._lock:
            if self._stop.is_set():
                return
            self._stream.write(self._bar_locked())
            self._stream.flush()

    def _tick(self) -> None:
        # Redraw regularly, so elapsed time moves even while the model is silent.
        while not self._stop.wait(self._refresh_s):
            self._redraw()

    def _bar_locked(self) -> str:
        # Cut to the terminal width: a wrapped line could not be redrawn in place.
        columns = shutil.get_terminal_size(fallback=(100, 20)).columns
        return _CLEAR_LINE + self._bar_text_locked()[: max(columns - 1, 10)]

    def _bar_text_locked(self) -> str:
        total = max(self._total, 1)
        filled = BAR_WIDTH * self._done // total
        elapsed = self._clock() - self._start
        if self._done:
            left = f"~{_duration(elapsed / self._done * (self._total - self._done))} left"
        else:
            left = "time left unknown"
        receiving = "thinking" if self._thinking else "answer"
        activity = f"{self._chunks} chunks ({receiving})" if self._chunks else "waiting"
        return (
            f"[{'#' * filled}{'-' * (BAR_WIDTH - filled)}] {self._done}/{self._total} "
            f"| {_duration(elapsed)} elapsed, {left} | {self._current} | {activity}"
        )
