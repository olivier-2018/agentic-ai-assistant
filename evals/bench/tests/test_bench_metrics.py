"""Behaviour tests for the formulas and pass marks (llm_bench.metrics), with hand-made timings."""

from __future__ import annotations

import pytest

from llm_bench.client import StreamResult
from llm_bench.metrics import (
    NO_VISIBLE_ANSWER,
    PassMarks,
    pass_marks,
    percentile,
    run_metrics,
    summarize,
)

MARKS = PassMarks(ttft_p95_max_s=5.0, tok_s_min=8.0, max_gap_max_s=20.0, ttft_any_max_s=30.0)


def stream(times: list[float], first_content: float | None = None, **kw: object) -> StreamResult:
    result = StreamResult(
        first_token_s=times[0] if times else None,
        first_content_s=first_content
        if first_content is not None
        else (times[0] if times else None),
        token_times_s=times,
        content_chunks=len(times),
        total_s=times[-1] + 0.1 if times else None,
    )
    for key, value in kw.items():
        setattr(result, key, value)
    return result


def test_writing_speed_counts_tokens_after_the_first() -> None:
    # 11 tokens from 2.0 s to 3.0 s: 10 tokens in 1 second.
    times = [2.0 + i * 0.1 for i in range(11)]
    metrics = run_metrics(stream(times, completion_tokens=11))
    assert metrics.tok_s == pytest.approx(10.0)
    assert metrics.ttft_s == pytest.approx(2.0)


def test_uses_the_servers_token_count_when_chunks_hold_several_tokens() -> None:
    metrics = run_metrics(stream([1.0, 2.0], completion_tokens=21))
    assert metrics.tok_s == pytest.approx(20.0)


def test_longest_pause_is_the_largest_gap_between_tokens() -> None:
    metrics = run_metrics(stream([1.0, 1.1, 4.1, 4.2]))
    assert metrics.max_gap_s == pytest.approx(3.0)


def test_thinking_time_counts_as_waiting_for_the_first_visible_word() -> None:
    metrics = run_metrics(stream([1.0, 1.5, 3.0], first_content=3.0, reasoning_chunks=2))
    assert metrics.first_token_s == pytest.approx(1.0)
    assert metrics.ttft_s == pytest.approx(3.0)


def test_a_run_that_only_thought_fails_with_no_visible_answer() -> None:
    # A thinking model that used up max_tokens before writing any answer text.
    thinking_only = StreamResult(
        first_token_s=1.0, token_times_s=[1.0, 1.1, 1.2], reasoning_chunks=3, total_s=1.3
    )
    metrics = run_metrics(thinking_only)
    assert metrics.error == NO_VISIBLE_ANSWER
    summary = summarize([metrics])
    assert summary["errors"] == 1
    assert summary["reasoning_runs"] == 1
    assert pass_marks(summary, MARKS)["no_errors"] is False


def test_a_single_token_gives_no_speed() -> None:
    assert run_metrics(stream([1.0])).tok_s is None


def test_percentile_reports_a_measured_value() -> None:
    values = [float(v) for v in range(1, 11)]
    assert percentile(values, 50) == 5.0
    assert percentile(values, 95) == 10.0
    assert percentile([], 95) is None


def test_a_fast_scenario_meets_every_pass_mark() -> None:
    runs = [run_metrics(stream([0.5 + i * 0.05 for i in range(20)])) for _ in range(5)]
    summary = summarize(runs)
    assert all(pass_marks(summary, MARKS).values())


def test_a_slow_first_token_fails_the_ttft_mark() -> None:
    runs = [run_metrics(stream([6.0 + i * 0.05 for i in range(20)])) for _ in range(5)]
    marks = pass_marks(summarize(runs), MARKS)
    assert marks["ttft_p95"] is False


def test_a_scenario_without_any_successful_run_never_passes() -> None:
    failed = run_metrics(StreamResult(error="stall timeout"))
    marks = pass_marks(summarize([failed, failed]), MARKS)
    assert not any(marks.values())
