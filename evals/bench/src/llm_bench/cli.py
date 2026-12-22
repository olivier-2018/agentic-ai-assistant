"""Command-line interface: ``uv run --env-file .env python -m llm_bench [options]``.

Purpose: load the settings (llm_bench.config), run the benchmark, write the
results and print the summary table.

Options: one per environment variable, generated from config.VARIABLES
(``BENCH_RUNS`` -> ``--runs``, ``LLM_BASE_URL`` -> ``--llm-base-url``). An
option overrides its variable for one run; there are no defaults here, all
values come from the environment (see the root .env.example).

Exit codes: 0 when the benchmark ran (whether or not it met the pass marks: the
table says), 1 when every request failed or the benchmark stopped because its
first request gave no visible answer, 2 for missing or invalid settings or
a results folder that cannot be created (both checked before any request).

Security notes: settings are validated before any request is sent; the server
address is used for requests only and never written to the results.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from typing import Any

from llm_bench.client import Endpoint, RequestSettings
from llm_bench.config import VARIABLES, BenchConfig, ConfigError, load_config
from llm_bench.metrics import NO_VISIBLE_ANSWER
from llm_bench.progress import ProgressDisplay
from llm_bench.report import (
    create_results_folder,
    render_markdown,
    summarize_records,
    write_results,
)
from llm_bench.runner import BenchmarkStoppedError, Scenario, ollama_loaded_models, run_scenario


def option_name(variable: str) -> str:
    """Command-line option for a variable: BENCH_RUNS -> --runs, LLM_X -> --llm-x."""
    return "--" + variable.lower().removeprefix("bench_").replace("_", "-")


def build_parser() -> argparse.ArgumentParser:
    """One optional override per environment variable; no defaults."""
    parser = argparse.ArgumentParser(
        prog="llm-bench",
        description="Measure time to first token, writing speed and pauses of a model server. "
        "Settings come from environment variables (see .env.example); an option overrides "
        "its variable for one run.",
    )
    for var in VARIABLES:
        parser.add_argument(option_name(var.name), dest=var.name, metavar="VALUE", help=var.help)
    return parser


def recorded_settings(config: BenchConfig) -> dict[str, Any]:
    """Settings written to the results. The server address is left out on purpose."""
    return {
        "model": config.model,
        "max_tokens": config.max_tokens,
        "temperature": config.temperature,
        "seed": config.seed,
        "concurrency": config.concurrency,
        "cache_mode": config.cache_mode,
        "runs_per_length": config.runs,
        "warmup_per_length": config.warmup,
        "fail_fast_runs": config.fail_fast_runs,
        "first_token_timeout_s": config.first_token_timeout_s,
        "stall_timeout_s": config.stall_timeout_s,
        "ttft_p95_target_s": config.marks.ttft_p95_max_s,
        "min_tokens_per_second": config.marks.tok_s_min,
        "extra_body": json.dumps(config.extra_body) if config.extra_body else "",
    }


#: The switch that turns a thinking model's thinking off through Ollama's
#: OpenAI-compatible API (confirmed with qwen3.5 and gemma4). In a .env file it
#: must be in single quotes: `uv run --env-file` reads values like a shell and
#: would otherwise remove the double quotes, leaving invalid JSON.
THINKING_OFF = '{"reasoning_effort":"none"}'


def thinking_hint(config: BenchConfig) -> str:
    """What to change when a model only thought and never answered.

    Two cases, because the fix differs: no extra fields were sent (the usual
    mistake: thinking was never switched off), or they were sent and the
    server ignored them for this model.
    """
    if not config.extra_body:
        return (
            f"fix: switch thinking off with BENCH_EXTRA_BODY='{THINKING_OFF}' in .env, "
            f"or --extra-body '{THINKING_OFF}' for one run (docs/runbooks/benchmark.md)"
        )
    return (
        "fix: BENCH_EXTRA_BODY is set, but the model still only thought: the server may ignore "
        "that switch for this model; check the model's own thinking switch, or raise "
        "BENCH_MAX_TOKENS (docs/runbooks/benchmark.md)"
    )


def main(argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    """Run the benchmark described by the environment and ``argv``."""
    parser = build_parser()
    args = vars(parser.parse_args(argv))
    overrides = {name: value for name, value in args.items() if value is not None}
    try:
        config = load_config(os.environ if environ is None else environ, overrides)
        endpoint = Endpoint.parse(config.base_url)
        settings = RequestSettings(
            model=config.model,
            max_tokens=config.max_tokens,
            temperature=config.temperature,
            seed=config.seed,
            first_token_timeout_s=config.first_token_timeout_s,
            stall_timeout_s=config.stall_timeout_s,
            extra_body=config.extra_body,
        )
        scenario = Scenario(
            lengths=config.lengths,
            runs=config.runs,
            concurrency=config.concurrency,
            cache_mode=config.cache_mode,
            warmup=config.warmup,
            fail_fast_runs=config.fail_fast_runs,
        )
    except (ConfigError, ValueError) as exc:
        parser.error(str(exc))  # exits with code 2
    try:
        # Before any request, so an unwritable folder costs seconds, not a run.
        folder = create_results_folder(config.output_dir, config.label)
    except OSError as exc:
        parser.error(f"cannot create the results folder: {exc.strerror or exc}")

    # Progress goes to standard error, the summary table to standard output, so
    # `> summary.md` captures only the table. The live bar is drawn only on an
    # interactive terminal; in a log file each request still gets one line.
    display = ProgressDisplay(sys.stderr, live=sys.stderr.isatty())
    display.log(
        f"benchmark '{config.label}': model {config.model}, prompt lengths "
        f"{','.join(map(str, config.lengths))}, {config.runs} run(s) x {config.concurrency} "
        f"at once, {config.warmup} warm-up per length, cache mode {config.cache_mode}, "
        f"max_tokens {config.max_tokens}"
    )
    try:
        records = run_scenario(endpoint, settings, scenario, progress=display)
    except BenchmarkStoppedError as exc:
        display.log(f"stopped: {exc}")
        display.log(thinking_hint(config))
        # The folder was created by this run and nothing was written to it yet;
        # rmdir only removes an empty folder, so no result can be lost.
        folder.rmdir()
        return 1
    if config.ollama_ps:
        display.log("asking Ollama which models are loaded")
    loaded = (
        ollama_loaded_models(endpoint, config.first_token_timeout_s) if config.ollama_ps else []
    )
    shown = recorded_settings(config)
    summaries = summarize_records(records, config.marks)
    # Printed first: if writing the files fails, the summary is still on screen.
    print(render_markdown(config.label, shown, summaries), flush=True)
    unanswered = sum(1 for r in records if r.metrics.error == NO_VISIBLE_ANSWER)
    if unanswered:
        display.log(
            f"{unanswered} run(s) ended without a visible answer: the model spent "
            "max_tokens thinking"
        )
        display.log(thinking_hint(config))
    write_results(folder, config.label, shown, summaries, records, loaded)
    display.log(f"results written to {folder}")
    return 1 if records and all(r.metrics.error is not None for r in records) else 0
