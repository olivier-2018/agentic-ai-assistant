"""Benchmark settings, read from environment variables only.

Purpose: the single place that reads configuration. Every value, including the
pass marks, comes from an environment variable; the root ``.env.example``
lists each one with its documented default value. There are no defaults in
the code, so a missing variable stops the tool instead of silently using a
value nobody chose (a test checks that .env.example lists every variable).

How to run with the settings file: ``uv run --env-file .env python -m llm_bench``
(on a server: copy .env.example to .env and adjust).

Shared variables: the model server address, the two time limits and the latency
targets are the assistant's own settings (``LLM_*``, ``LATENCY_*``), so the
benchmark judges models with exactly the limits the assistant will apply.

Not settings, on purpose: safety limits (response size, largest ``max_tokens``,
maximum simultaneous requests, runs and warm-up requests) stay constants in
client.py and runner.py, so a typo in a settings file cannot weaken them.

Security notes: all values are validated here, before any request is sent;
errors name the variable but never echo secrets (none are read).
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from llm_bench.metrics import PassMarks
from llm_bench.runner import CACHE_MODES


class ConfigError(ValueError):
    """One or more settings are missing or invalid; the message lists them all."""


@dataclass(frozen=True)
class Variable:
    """One environment variable: its name, meaning and whether it may be empty."""

    name: str
    help: str
    may_be_empty: bool = False


#: Every variable the tool reads, in the order of .env.example.
VARIABLES: tuple[Variable, ...] = (
    Variable("LLM_BASE_URL", "OpenAI-compatible base URL of the model server"),
    Variable("LLM_FIRST_TOKEN_TIMEOUT_SECONDS", "give up if no first token after this long"),
    Variable("LLM_STALL_TIMEOUT_SECONDS", "give up if no new token for this long"),
    Variable("LATENCY_TTFT_P95_TARGET_SECONDS", "pass mark: 95th-percentile time to first token"),
    Variable("LATENCY_MIN_TOKENS_PER_SECOND", "pass mark: median writing speed"),
    Variable("BENCH_MODEL", "model name as the server knows it"),
    Variable("BENCH_LABEL", "name of the measured situation, e.g. quiet or busy"),
    Variable("BENCH_LENGTHS", "approximate prompt lengths in tokens, comma-separated"),
    Variable("BENCH_RUNS", "measured requests per prompt length"),
    Variable("BENCH_CONCURRENCY", "simultaneous requests"),
    Variable("BENCH_CACHE_MODE", "fresh (new prompt opening each time) or repeated"),
    Variable("BENCH_WARMUP", "unrecorded requests before measuring each length"),
    Variable(
        "BENCH_FAIL_FAST_RUNS", "skip the rest of a length after this many failed runs; 0: never"
    ),
    Variable("BENCH_MAX_TOKENS", "answer length limit in tokens"),
    Variable("BENCH_TEMPERATURE", "randomness of the answers (0 = repeatable)"),
    Variable("BENCH_SEED", "random seed, for repeatable answers"),
    Variable("BENCH_EXTRA_BODY", "extra JSON request fields; empty for none", may_be_empty=True),
    Variable("BENCH_OUTPUT_DIR", "results folder (ignored by git)"),
    Variable("BENCH_OLLAMA_PS", "true to record Ollama's loaded-model sizes"),
)


@dataclass(frozen=True)
class BenchConfig:
    """All benchmark settings, validated."""

    base_url: str
    first_token_timeout_s: float
    stall_timeout_s: float
    marks: PassMarks
    model: str
    label: str
    lengths: list[int]
    runs: int
    concurrency: int
    cache_mode: str
    warmup: int
    fail_fast_runs: int
    max_tokens: int
    temperature: float
    seed: int
    extra_body: dict[str, Any]
    output_dir: Path
    ollama_ps: bool


def _lengths(text: str) -> list[int]:
    values = [int(part) for part in text.split(",") if part.strip()]
    if not values or any(not 50 <= v <= 32000 for v in values):
        raise ValueError("each length must be between 50 and 32000")
    return values


def _reject_constant(name: str) -> Any:
    # Python's JSON reader accepts NaN and Infinity, which are not valid JSON.
    raise ValueError(f"{name} is not allowed")


def _extra_body(text: str) -> dict[str, Any]:
    if not text.strip():
        return {}
    try:
        value = json.loads(text, parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        # The usual cause: in a .env file, `uv run --env-file` strips unquoted
        # double quotes (shell rules), so {"a":"b"} arrives as {a:b}.
        raise ValueError(
            f"not valid JSON ({exc.msg}); in a .env file, wrap the JSON in single quotes, "
            """for example BENCH_EXTRA_BODY='{"reasoning_effort":"none"}'"""
        ) from exc
    if not isinstance(value, dict):
        raise ValueError("must be a JSON object")
    return value


def _flag(text: str) -> bool:
    lowered = text.strip().lower()
    if lowered in ("true", "1", "yes", "on"):
        return True
    if lowered in ("false", "0", "no", "off"):
        return False
    raise ValueError("use true or false")


def _cache_mode(text: str) -> str:
    if text not in CACHE_MODES:
        raise ValueError(f"use one of: {', '.join(CACHE_MODES)}")
    return text


def _positive(convert: Callable[[str], float]) -> Callable[[str], float]:
    def check(text: str) -> float:
        value = convert(text)
        # isfinite: "nan" and "inf" pass a "<= 0" check but break timeouts and
        # make every pass-mark comparison silently false.
        if not math.isfinite(value) or value <= 0:
            raise ValueError("must be a positive number")
        return value

    return check


def _finite(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("must be a number")
    return value


def load_config(
    environ: Mapping[str, str], overrides: Mapping[str, str] | None = None
) -> BenchConfig:
    """Read and validate every variable; ``overrides`` (from the command line) win.

    Raises:
        ConfigError: listing every missing or invalid variable at once, so the
            operator can fix the settings file in one go.
    """
    raw = {v.name: (overrides or {}).get(v.name, environ.get(v.name)) for v in VARIABLES}
    problems: list[str] = []
    for var in VARIABLES:
        value = raw[var.name]
        if value is None or (not value.strip() and not var.may_be_empty):
            problems.append(f"{var.name} is not set (see .env.example)")

    def read(name: str, convert: Callable[[str], Any]) -> Any:
        text = raw[name]
        if text is None:
            return None
        try:
            return convert(text.strip())
        except (ValueError, json.JSONDecodeError) as exc:
            problems.append(f"{name} is invalid: {exc}")
            return None

    pos_float = _positive(float)
    values: dict[str, Any] = {
        "base_url": read("LLM_BASE_URL", str),
        "first_token_timeout_s": read("LLM_FIRST_TOKEN_TIMEOUT_SECONDS", pos_float),
        "stall_timeout_s": read("LLM_STALL_TIMEOUT_SECONDS", pos_float),
        "ttft_target": read("LATENCY_TTFT_P95_TARGET_SECONDS", pos_float),
        "tok_s_min": read("LATENCY_MIN_TOKENS_PER_SECOND", pos_float),
        "model": read("BENCH_MODEL", str),
        "label": read("BENCH_LABEL", str),
        "lengths": read("BENCH_LENGTHS", _lengths),
        "runs": read("BENCH_RUNS", int),
        "concurrency": read("BENCH_CONCURRENCY", int),
        "cache_mode": read("BENCH_CACHE_MODE", _cache_mode),
        "warmup": read("BENCH_WARMUP", int),
        "fail_fast_runs": read("BENCH_FAIL_FAST_RUNS", int),
        "max_tokens": read("BENCH_MAX_TOKENS", int),
        "temperature": read("BENCH_TEMPERATURE", _finite),
        "seed": read("BENCH_SEED", int),
        "extra_body": read("BENCH_EXTRA_BODY", _extra_body),
        "output_dir": read("BENCH_OUTPUT_DIR", Path),
        "ollama_ps": read("BENCH_OLLAMA_PS", _flag),
    }
    if problems:
        raise ConfigError("; ".join(dict.fromkeys(problems)))
    marks = PassMarks(
        ttft_p95_max_s=values.pop("ttft_target"),
        tok_s_min=values.pop("tok_s_min"),
        # The assistant gives up after these limits, so a model that needs
        # longer fails the benchmark too.
        max_gap_max_s=values["stall_timeout_s"],
        ttft_any_max_s=values["first_token_timeout_s"],
    )
    return BenchConfig(marks=marks, **values)
