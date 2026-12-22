"""Behaviour tests for the progress display (llm_bench.progress) and the runner's reports."""

from __future__ import annotations

import io
from datetime import datetime

from conftest import FakeServer
from llm_bench.client import Endpoint, RequestSettings
from llm_bench.metrics import RunMetrics
from llm_bench.progress import ProgressDisplay, RequestDone
from llm_bench.runner import Scenario, run_scenario, total_requests


class FakeClock:
    """A monotonic clock the test moves by hand."""

    def __init__(self) -> None:
        """Start at an arbitrary time."""
        self.value = 100.0

    def __call__(self) -> float:
        """The current time."""
        return self.value


def metrics(error: str | None = None, thinking: int = 0) -> RunMetrics:
    return RunMetrics(
        ttft_s=None if error else 1.25,
        first_token_s=1.0,
        tok_s=None if error else 9.5,
        max_gap_s=0.2,
        total_s=None if error else 12.0,
        prompt_tokens=300,
        generated_tokens=120,
        reasoning_chunks=thinking,
        error=error,
    )


def display(live: bool) -> tuple[ProgressDisplay, io.StringIO, FakeClock]:
    stream, clock = io.StringIO(), FakeClock()
    shown = ProgressDisplay(
        stream, live=live, refresh_s=None, clock=clock, now=lambda: datetime(2026, 1, 1, 9, 30)
    )
    return shown, stream, clock


def test_logs_one_line_per_request_with_its_numbers() -> None:
    shown, stream, _ = display(live=False)
    shown.begin(2)
    shown.started("run", 300, 0, 2)
    shown.finished(RequestDone("run", 300, 0, 2, 0, metrics()))
    text = stream.getvalue()
    assert "09:30:00 2 requests to send" in text
    assert "length ~300, run 1/2: sent, waiting for the answer" in text
    assert "length ~300 run 1/2: first word 1.25 s, 9.5 tok/s, 120 tokens" in text
    assert "\033" not in text  # no terminal codes in a log file


def test_a_failed_warm_up_is_reported_not_hidden() -> None:
    shown, stream, _ = display(live=False)
    shown.begin(1)
    shown.finished(RequestDone("warm-up", 300, 0, 1, 0, metrics("first token timeout")))
    assert "length ~300 warm-up 1/1: ERROR first token timeout" in stream.getvalue()


def test_a_thinking_only_run_is_shown_as_such() -> None:
    shown, stream, _ = display(live=False)
    shown.begin(1)
    shown.finished(RequestDone("run", 300, 0, 1, 0, metrics("no visible answer", thinking=40)))
    assert "ERROR no visible answer (thinking: yes, 120 tokens)" in stream.getvalue()


def test_the_bar_shows_progress_activity_and_time_left() -> None:
    shown, _, clock = display(live=True)
    shown.begin(4)
    assert "0/4" in shown.bar()
    assert "time left unknown" in shown.bar()
    shown.started("run", 1000, 0, 4)
    shown.chunk(is_answer=False)
    shown.chunk(is_answer=False)
    assert "2 chunks (thinking)" in shown.bar()
    clock.value += 30
    shown.finished(RequestDone("run", 1000, 0, 4, 0, metrics()))
    bar = shown.bar()
    assert bar.startswith("[" + "#" * 6 + "-" * 18 + "] 1/4")
    assert "0:30 elapsed, ~1:30 left" in bar
    assert "length ~1000, run 1/4" in bar


def test_skipped_requests_are_logged_and_taken_off_the_total() -> None:
    shown, stream, _ = display(live=False)
    shown.begin(10)
    shown.finished(RequestDone("run", 3000, 0, 10, 0, metrics("first token timeout")))
    shown.skipped(9, "length ~3000: skipping the remaining 9 run(s)")
    assert "/1 " in shown.bar()  # 1 of 1: the bar can reach its end
    assert "skipping the remaining 9 run(s)" in stream.getvalue()


def test_the_live_bar_is_erased_when_the_benchmark_ends() -> None:
    shown, stream, _ = display(live=True)
    shown.begin(1)
    shown.finished(RequestDone("run", 300, 0, 1, 0, metrics()))
    shown.end()
    text = stream.getvalue()
    assert "\r\033[K" in text
    assert text.endswith("all requests done in 0:00\n")


class Recorder:
    """A listener that keeps every report, to check what the runner sends."""

    def __init__(self) -> None:
        """Start with nothing reported."""
        self.total = 0
        self.batches: list[tuple[str, int, int]] = []
        self.chunks: list[bool] = []
        self.done: list[RequestDone] = []
        self.skips: list[tuple[int, str]] = []
        self.ended = False

    def begin(self, total_requests: int) -> None:
        """Keep the announced total."""
        self.total = total_requests

    def started(self, kind: str, target_tokens: int, index: int, count: int) -> None:
        """Keep which batch started."""
        self.batches.append((kind, target_tokens, index))

    def chunk(self, is_answer: bool) -> None:
        """Keep the kind of each chunk."""
        self.chunks.append(is_answer)

    def finished(self, done: RequestDone) -> None:
        """Keep each finished request."""
        self.done.append(done)

    def skipped(self, requests: int, reason: str) -> None:
        """Keep each skip."""
        self.skips.append((requests, reason))

    def end(self) -> None:
        """Note that the benchmark ended."""
        self.ended = True


def test_the_runner_reports_every_request_warm_up_included(fake_server: FakeServer) -> None:
    fake_server.behaviour.reasoning = ["hmm"]
    scenario = Scenario(
        lengths=[300, 1000], runs=2, concurrency=2, cache_mode="fresh", warmup=1, fail_fast_runs=0
    )
    settings = RequestSettings(
        model="fake-model",
        max_tokens=50,
        temperature=0.0,
        seed=1,
        first_token_timeout_s=5.0,
        stall_timeout_s=5.0,
        extra_body={},
    )
    recorder = Recorder()
    records = run_scenario(
        Endpoint.parse(fake_server.base_url), settings, scenario, progress=recorder
    )
    assert recorder.total == total_requests(scenario) == 2 * (1 + 2 * 2)
    assert len(recorder.done) == recorder.total
    assert len(records) == 2 * 2 * 2  # warm-up requests are reported, not recorded
    assert [d.kind for d in recorder.done].count("warm-up") == 2
    assert recorder.batches[:3] == [("warm-up", 300, 0), ("run", 300, 0), ("run", 300, 1)]
    # Each request: one thinking chunk, then five answer chunks.
    assert recorder.chunks.count(False) == recorder.total
    assert recorder.chunks.count(True) == 5 * recorder.total
    assert recorder.ended
