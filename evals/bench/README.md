# evals/bench: the benchmark tool

Measures how a model feels to visitors on a given server: time to first token, writing speed, longest pause and total time, at several prompt lengths and loads. It talks to the model server through the same OpenAI-compatible streaming API the assistant uses.

Uses only the Python standard library, so it runs on a server with a plain Python 3.12 and nothing installed.

**Settings:** all of them, with their defaults, are in section 5 (and 1-2) of the root [`.env.example`](../../.env.example); the code has none. Run with `uv run --env-file .env python -m llm_bench`; a command-line option overrides one setting for one run (`--help` lists them).

How to run it, the situations to measure and how to read the results: [docs/runbooks/benchmark.md](../../docs/runbooks/benchmark.md).

| Path | Contents |
| --- | --- |
| `src/llm_bench/client.py` | Streaming request and arrival times of each chunk |
| `src/llm_bench/metrics.py` | Formulas and pass marks |
| `src/llm_bench/prompts.py` | Neutral synthetic prompts of controlled length |
| `src/llm_bench/runner.py` | Warm-up, repetitions, simultaneous requests |
| `src/llm_bench/progress.py` | Log line per request and a live progress bar (terminal only) |
| `src/llm_bench/report.py` | Result files (`runs.jsonl`, `summary.json`, `summary.md`) |
| `src/llm_bench/config.py` | Reads and validates the settings from the environment |
| `src/llm_bench/cli.py` | Command line: overrides, run, output |
| `tests/` | Tests against a fake model server; no real model needed |
| `results/` | Output, ignored by git |
