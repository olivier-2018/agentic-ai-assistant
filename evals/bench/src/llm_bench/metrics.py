"""Turn raw stream timings into the numbers the pass marks are judged on.

Purpose: pure functions, no input/output, so every formula is unit-tested with
hand-made timings.

Definitions (also in docs/runbooks/benchmark.md):
- TTFT (time to first token): until the first *visible* answer text. A
  model's hidden "thinking" also delays the visitor, so it counts as waiting.
- Writing speed (tok/s): generated tokens after the first one, divided by the
  time from the first to the last token. Token counts come from the server's
  usage report when present, otherwise from the number of text chunks.
- Longest pause: the largest gap between two consecutive text chunks.
- No visible answer: a run that ended without any answer text (for example a
  thinking model that spent the whole ``max_tokens`` budget thinking) is an
  error. The visitor would have seen nothing, so it must not count as a success.

Pass marks come from ADR 0001 section 9; their values are settings (see
llm_bench.config and the root .env.example).
"""

from __future__ import annotations

import itertools
import math
import statistics
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from llm_bench.client import StreamResult

#: Error recorded when a stream ended normally but carried no answer text.
NO_VISIBLE_ANSWER = "no visible answer"


@dataclass(frozen=True)
class PassMarks:
    """Thresholds a scenario must meet; read from the environment, no defaults."""

    ttft_p95_max_s: float
    tok_s_min: float
    max_gap_max_s: float
    ttft_any_max_s: float


@dataclass(frozen=True)
class RunMetrics:
    """Numbers derived from one request. ``None`` where the run gave no data."""

    ttft_s: float | None
    first_token_s: float | None
    tok_s: float | None
    max_gap_s: float | None
    total_s: float | None
    prompt_tokens: int | None
    generated_tokens: int
    reasoning_chunks: int
    error: str | None

    def to_dict(self) -> dict[str, Any]:
        """Plain dictionary for JSON output."""
        return asdict(self)


def run_metrics(result: StreamResult) -> RunMetrics:
    """Compute the metrics of one request from its stream timings."""
    times = result.token_times_s
    chunk_count = result.content_chunks + result.reasoning_chunks
    generated = result.completion_tokens if result.completion_tokens else chunk_count
    tok_s: float | None = None
    if len(times) >= 2 and generated >= 2 and times[-1] > times[0]:
        tok_s = (generated - 1) / (times[-1] - times[0])
    max_gap = max((b - a for a, b in itertools.pairwise(times)), default=None)
    error = result.error
    if error is None and result.first_content_s is None:
        error = NO_VISIBLE_ANSWER
    return RunMetrics(
        ttft_s=result.first_content_s,
        first_token_s=result.first_token_s,
        tok_s=tok_s,
        max_gap_s=max_gap,
        total_s=result.total_s,
        prompt_tokens=result.prompt_tokens,
        generated_tokens=generated,
        reasoning_chunks=result.reasoning_chunks,
        error=error,
    )


def percentile(values: Sequence[float], p: float) -> float | None:
    """Nearest-rank percentile: the smallest value with at least p% at or below it.

    Chosen over interpolation because with 10-30 runs it always reports a value
    that was actually measured.
    """
    if not values:
        return None
    if not 0 < p <= 100:
        raise ValueError("p must be in (0, 100]")
    ordered = sorted(values)
    rank = math.ceil(p / 100 * len(ordered))
    return ordered[rank - 1]


def summarize(runs: Sequence[RunMetrics]) -> dict[str, Any]:
    """Aggregate the runs of one scenario (one prompt length and load)."""
    ok = [r for r in runs if r.error is None]
    ttft = [r.ttft_s for r in ok if r.ttft_s is not None]
    tok_s = [r.tok_s for r in ok if r.tok_s is not None]
    gaps = [r.max_gap_s for r in ok if r.max_gap_s is not None]
    totals = [r.total_s for r in ok if r.total_s is not None]
    prompts = [r.prompt_tokens for r in ok if r.prompt_tokens is not None]
    return {
        "runs": len(runs),
        "errors": len(runs) - len(ok),
        "error_kinds": sorted({r.error for r in runs if r.error is not None}),
        "prompt_tokens_median": statistics.median(prompts) if prompts else None,
        "ttft_p50_s": percentile(ttft, 50),
        "ttft_p95_s": percentile(ttft, 95),
        "ttft_max_s": max(ttft, default=None),
        "tok_s_median": statistics.median(tok_s) if tok_s else None,
        "tok_s_min": min(tok_s, default=None),
        "max_gap_s": max(gaps, default=None),
        "total_p50_s": percentile(totals, 50),
        "total_p95_s": percentile(totals, 95),
        # All runs, failed ones included: thinking that never ended in an answer
        # is exactly what this count must reveal.
        "reasoning_runs": sum(1 for r in runs if r.reasoning_chunks > 0),
    }


def pass_marks(summary: dict[str, Any], marks: PassMarks) -> dict[str, bool]:
    """Check one scenario's summary against the pass marks.

    A mark without data (for example no successful run) fails: a benchmark
    that measured nothing must not look like a pass.
    """

    def at_most(key: str, limit: float) -> bool:
        value = summary.get(key)
        return value is not None and value <= limit

    def at_least(key: str, limit: float) -> bool:
        value = summary.get(key)
        return value is not None and value >= limit

    return {
        "no_errors": summary.get("errors") == 0 and summary.get("runs", 0) > 0,
        "ttft_p95": at_most("ttft_p95_s", marks.ttft_p95_max_s),
        "tok_s_median": at_least("tok_s_median", marks.tok_s_min),
        "max_gap": summary.get("max_gap_s") is not None
        and summary["max_gap_s"] < marks.max_gap_max_s,
        "ttft_any": at_most("ttft_max_s", marks.ttft_any_max_s),
    }
