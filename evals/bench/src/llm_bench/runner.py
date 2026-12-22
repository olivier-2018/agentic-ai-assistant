"""Run benchmark scenarios: each prompt length, repeated, at a given load.

Purpose: orchestrate requests (warm-up, repetitions, simultaneous requests) and
collect one record per request. No timing formulas here (see metrics) and no
file output (see report).

Load: ``concurrency`` requests are sent at the same moment, which is how 2 or 3
visitors asking at once feel on a CPU-only server. The plan's other situations
(another program using the model server, a scheduled job running, first request
after the model was unloaded) are set up by the operator outside the tool and
named with ``--label``; see docs/runbooks/benchmark.md.
"""

from __future__ import annotations

import http.client
import json
import secrets
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from llm_bench.client import MAX_LINE_BYTES, Endpoint, RequestSettings, stream_chat
from llm_bench.metrics import NO_VISIBLE_ANSWER, RunMetrics, run_metrics
from llm_bench.progress import ProgressListener, RequestDone, SilentProgress
from llm_bench.prompts import build_messages

CACHE_MODES = ("fresh", "repeated")
#: Safety limit, not a setting: above a handful of simultaneous requests a small
#: CPU server only queues them, and a typo such as 30 would flood it.
MAX_CONCURRENCY = 8
#: Safety limits, not settings: the plan needs at most 30 runs per length, and a
#: typo such as 1000 would keep a shared CPU server busy for hours.
MAX_RUNS = 100
MAX_WARMUP = 10


class BenchmarkStoppedError(RuntimeError):
    """The settings cannot give useful numbers, so the benchmark stopped early.

    Raised when the very first request (warm-up or measured) ends without any
    visible answer: with identical settings every later request would end the
    same way, typically because a thinking model's thinking was not switched
    off. Stopping at once costs one request instead of the whole benchmark.
    """


@dataclass(frozen=True)
class Scenario:
    """What to measure; identical settings for every request of the benchmark.

    No defaults here: values come from the environment (see llm_bench.config).

    ``fail_fast_runs``: when this many measured runs of a prompt length have all
    failed (every request of each), the rest of that length is skipped; 0 never
    skips. Failures are still recorded: a length where every request times out
    is a result ("too slow"), it just does not need 30 confirmations.
    """

    lengths: Sequence[int]
    runs: int
    concurrency: int
    cache_mode: str
    warmup: int
    fail_fast_runs: int

    def __post_init__(self) -> None:
        """Reject values that would produce no or misleading measurements."""
        if not self.lengths:
            raise ValueError("at least one prompt length is needed")
        if not 1 <= self.runs <= MAX_RUNS:
            raise ValueError(f"runs must be between 1 and {MAX_RUNS}")
        if not 1 <= self.concurrency <= MAX_CONCURRENCY:
            raise ValueError(f"concurrency must be between 1 and {MAX_CONCURRENCY}")
        if self.cache_mode not in CACHE_MODES:
            raise ValueError(f"cache_mode must be one of {', '.join(CACHE_MODES)}")
        if not 0 <= self.warmup <= MAX_WARMUP:
            raise ValueError(f"warmup must be between 0 and {MAX_WARMUP}")
        if not 0 <= self.fail_fast_runs <= MAX_RUNS:
            raise ValueError(f"fail_fast_runs must be between 0 and {MAX_RUNS}")


@dataclass(frozen=True)
class RunRecord:
    """One measured request: where it belongs in the scenario, and its metrics."""

    target_tokens: int
    run: int
    slot: int
    metrics: RunMetrics

    def to_dict(self) -> dict[str, Any]:
        """Plain dictionary for JSON output."""
        return {
            "target_tokens": self.target_tokens,
            "run": self.run,
            "slot": self.slot,
            **self.metrics.to_dict(),
        }


def total_requests(scenario: Scenario) -> int:
    """How many requests the scenario sends, warm-up included."""
    return len(scenario.lengths) * (scenario.warmup + scenario.runs * scenario.concurrency)


def run_scenario(
    endpoint: Endpoint,
    settings: RequestSettings,
    scenario: Scenario,
    nonce_factory: Callable[[], str] = lambda: secrets.token_hex(6),
    progress: ProgressListener | None = None,
) -> list[RunRecord]:
    """Measure every prompt length ``runs`` times at the scenario's load.

    Warm-up requests (not recorded) load the model and stabilise caches, so the
    numbers describe a running service, not its start-up. Start-up is measured
    separately with ``--warmup 0 --runs 1`` after unloading the model.

    Cache modes: "fresh" gives every prompt a new opening; "repeated" keeps the
    opening (system prompt and notes) identical but still makes each request's
    end unique, so only the shared opening can be reused, as in real use.

    Progress: every request, warm-up included, is reported to ``progress`` as
    it starts and ends, so a failed warm-up (for example a model that took too
    long to load) is visible instead of silently ignored.

    Stopping early: see ``BenchmarkStoppedError`` (first request without a visible
    answer: the whole benchmark stops) and ``Scenario.fail_fast_runs`` (one
    prompt length that keeps failing: only that length is cut short).

    Raises:
        BenchmarkStoppedError: if the first request ended without a visible answer.
    """
    listener: ProgressListener = progress or SilentProgress()
    listener.begin(total_requests(scenario))
    records: list[RunRecord] = []
    repeated_nonce = nonce_factory()
    first_request = True

    def send(messages: list[dict[str, str]]) -> RunMetrics:
        return run_metrics(stream_chat(endpoint, settings, messages, on_chunk=listener.chunk))

    def check_first(metrics: RunMetrics) -> None:
        nonlocal first_request
        if first_request:
            first_request = False
            if metrics.error == NO_VISIBLE_ANSWER:
                raise BenchmarkStoppedError(
                    "the first request ended without a visible answer: the model spent "
                    f"all {settings.max_tokens} tokens (max_tokens) thinking"
                )

    try:
        for length in scenario.lengths:

            def messages(length: int = length) -> list[dict[str, str]]:
                if scenario.cache_mode == "repeated":
                    return build_messages(length, repeated_nonce, question_nonce=nonce_factory())
                return build_messages(length, nonce_factory())

            for index in range(scenario.warmup):
                listener.started("warm-up", length, index, scenario.warmup)
                metrics = send(messages())
                listener.finished(
                    RequestDone("warm-up", length, index, scenario.warmup, 0, metrics)
                )
                check_first(metrics)
            all_failed_so_far = True
            error_kinds: set[str] = set()
            for run in range(scenario.runs):
                listener.started("run", length, run, scenario.runs)
                batch = [messages() for _ in range(scenario.concurrency)]
                with ThreadPoolExecutor(max_workers=scenario.concurrency) as pool:
                    results = list(pool.map(send, batch))
                for slot, metrics in enumerate(results):
                    records.append(RunRecord(length, run, slot, metrics))
                    listener.finished(RequestDone("run", length, run, scenario.runs, slot, metrics))
                check_first(results[0])
                all_failed_so_far = all_failed_so_far and all(m.error for m in results)
                error_kinds.update(m.error for m in results if m.error)
                done = run + 1
                if all_failed_so_far and done == scenario.fail_fast_runs < scenario.runs:
                    listener.skipped(
                        (scenario.runs - done) * scenario.concurrency,
                        f"length ~{length}: skipping the remaining {scenario.runs - done} "
                        f"run(s), the first {done} all failed ({', '.join(sorted(error_kinds))})",
                    )
                    break
    finally:
        # Also on Ctrl+C, so the terminal is not left with a half-drawn bar.
        listener.end()
    return records


def ollama_loaded_models(endpoint: Endpoint, timeout_s: float) -> list[dict[str, Any]]:
    """Ask Ollama which models are in memory and how large they are.

    Uses Ollama's own ``/api/ps`` (outside the OpenAI-compatible API), next to
    the ``/v1`` base path. Returns an empty list if the server does not offer it,
    so the benchmark still works against other OpenAI-compatible servers.
    """
    root = endpoint.base_path.removesuffix("/v1")
    conn = endpoint.connect(timeout_s)
    try:
        conn.request("GET", f"{root}/api/ps", headers={"Accept": "application/json"})
        response = conn.getresponse()
        if response.status != http.HTTPStatus.OK:
            return []
        data = json.loads(response.read(MAX_LINE_BYTES))
    except (OSError, http.client.HTTPException, json.JSONDecodeError):
        return []
    finally:
        conn.close()
    models = data.get("models") if isinstance(data, dict) else None
    if not isinstance(models, list):
        return []
    return [
        {"model": m.get("name"), "size_bytes": m.get("size"), "size_vram_bytes": m.get("size_vram")}
        for m in models
        if isinstance(m, dict)
    ]
