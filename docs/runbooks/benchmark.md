# Runbook: benchmark a model

**Use it when** choosing a model, after changing a model or its settings, or when answers feel slow. The numbers that decide anything come from the production server: speed on a development computer says nothing about it.

The tool: [evals/bench](../../evals/bench/README.md). Its settings, with defaults: sections 1, 2 and 5 of [`.env.example`](../../.env.example).

## Contents

1. [What it measures](#1-what-it-measures)
2. [Before you start](#2-before-you-start)
3. [Run on a development computer](#3-run-on-a-development-computer)
4. [Run on the server](#4-run-on-the-server)
5. [The situations to measure](#5-the-situations-to-measure)
6. [Read the results](#6-read-the-results)
7. [Record the outcome](#7-record-the-outcome)

## 1. What it measures

For each prompt length (about 300, 1000, 2000 and 3000 tokens), repeated `BENCH_RUNS` times:

| Measure | Meaning | Pass mark (from `.env.example`) |
| --- | --- | --- |
| TTFT | Time until the first visible word. Hidden "thinking" counts as waiting | 95th percentile ≤ `LATENCY_TTFT_P95_TARGET_SECONDS` |
| tok/s | Writing speed after the first token | median ≥ `LATENCY_MIN_TOKENS_PER_SECOND` |
| Longest pause | Largest gap between two tokens | < `LLM_STALL_TIMEOUT_SECONDS` |
| First token, any run | The slowest start | ≤ `LLM_FIRST_TOKEN_TIMEOUT_SECONDS` |
| Errors | Timeouts, server errors | none |

It also records total time, prompt and answer token counts, how many runs contained "thinking", and (with `BENCH_OLLAMA_PS=true`) the memory size of the loaded model.

## 2. Before you start

1. **The model is downloaded** in Ollama: `docker exec ollama ollama list`.
2. **Create the benchmark variant** with its fixed context window ([deploy/ollama](../../deploy/ollama/README.md)):

   ```sh
   docker cp deploy/ollama/Modelfile.qwen3.5-2b ollama:/tmp/Modelfile
   docker exec ollama ollama create bench-qwen3.5-2b -f /tmp/Modelfile
   ```

3. **Only the measured model is loaded.** A second model in memory competes for memory and processor and distorts the numbers (the first requests can take many times longer). List the loaded models and unload the others; nothing is deleted:

   ```sh
   docker exec ollama ollama ps
   docker exec ollama ollama stop <other model>
   ```

   Between two benchmarks of different models, unload the previous one the same way.
4. **Settings file:** `cp .env.example .env` (once), then set `BENCH_MODEL` to the variant name and `LLM_BASE_URL` to where Ollama listens.
5. **Thinking models** (qwen3.5 and gemma4 among the candidates) think before answering, which delays the first word. The hidden thinking counts towards `BENCH_MAX_TOKENS`; if it uses up the limit before the answer starts, the run fails with `no visible answer` (the visitor would see nothing). The thinking step is therefore **switched off by default**: a model that only answers in time while thinking is too slow for the assistant anyway.

   - The default in `.env.example` (copied to your `.env`) is `BENCH_EXTRA_BODY='{"reasoning_effort":"none"}'`. If you edit it, **keep the single quotes**: without them, `uv run --env-file` removes the double quotes (it reads values like a shell), and the tool stops with "not valid JSON".
   - To measure a model **with** its thinking on, set `BENCH_EXTRA_BODY=` (empty) in `.env`, or pass `--extra-body ''` for one run.
   - A `.env` copied before this default existed still has the old empty value: update that line.

   Sending this switch to a model that does not think does no harm. The summary's "Thinking runs" column shows how many runs still thought; it should be 0.

## 3. Run on a development computer

First a **check run** of about a minute: one request at the shortest length. It proves the settings (model name, thinking switch) before a run of 20 minutes or more. Its row must show no errors and "Thinking runs" 0.

```sh
uv run --env-file .env python -m llm_bench --lengths 300 --runs 1 --label check
```

Then the full run:

```sh
uv run --env-file .env python -m llm_bench
```

**Stopping early** (so a wrong setting or a hopeless case costs minutes, not the whole run):

- If the **very first request** ends without a visible answer, the tool stops at once, says how to fix it (usually: switch thinking off, step 5 above) and exits with code 1. Nothing is written.
- If the first `BENCH_FAIL_FAST_RUNS` measured runs (default 3) of a prompt length **all fail**, for example every request timing out on a 3000-token prompt, the rest of that length is skipped and the tool moves on to the next length. The failures are kept in the results: "every request too slow" is a result. `BENCH_FAIL_FAST_RUNS=0` never skips.

While it runs, the tool logs one timestamped line per request (warm-up included): time to first visible word, writing speed, tokens, whether the model thought, or the error. In an interactive terminal a progress bar below the log shows requests done, time elapsed and left, and whether text (answer or thinking) is arriving right now. Progress goes to standard error; the summary table is printed at the end and saved with the raw data in `evals/bench/results/<time>_<label>_<4 random characters>/` (ignored by git; the tool creates it before the first request, so an unwritable folder stops it at once). A command-line option overrides one setting for one run, for example `--runs 3 --label trial`. `--help` lists them.

This only proves the tool and the model work. **Do not compare these numbers with the targets.**

## 4. Run on the server

The tool needs only Python 3.12, no installation. Run it from the repository folder in a throwaway container on the network where Ollama is reachable. The code is mounted read-only; results go to `evals/bench/results/` (ignored by git), owned by you, not by root.

First pin the image to the exact version you pulled (a tag can later point at a different image):

```sh
docker pull python:3.12-slim
docker image inspect --format '{{index .RepoDigests 0}}' python:3.12-slim
```

Then run, with the printed `python@sha256:…` value in place of `<image digest>`:

```sh
mkdir -p evals/bench/results
docker run --rm --network <network where Ollama is reachable> \
  --user "$(id -u):$(id -g)" --read-only --cap-drop ALL \
  --security-opt no-new-privileges --memory 256m \
  --env-file bench.env \
  -v "$PWD/evals/bench/src:/bench:ro" -v "$PWD/evals/bench/results:/results" \
  -e PYTHONPATH=/bench -e PYTHONDONTWRITEBYTECODE=1 -e BENCH_OUTPUT_DIR=/results \
  <image digest> python -m llm_bench --label quiet
```

What the options do: the container runs as your user, cannot write anywhere except the results folder, has no extra Linux privileges and at most 256 MB of memory. `bench.env` is a copy of `.env.example` with `LLM_BASE_URL` pointing at Ollama's address on that network; it is ignored by git (`*.env`). Never commit it or the results.

## 5. The situations to measure

The tool measures; the operator sets up the situation and names it with `--label`.

| Label | Situation | How |
| --- | --- | --- |
| `quiet` | Nothing else uses the server | Default settings |
| `repeated` | Fixed opening text, as with the assistant's instructions | `--cache-mode repeated` |
| `busy-chat` | Another program uses another model at the same time | Start a long chat in that program, then run |
| `busy-job` | A scheduled job runs | Trigger the job, then run |
| `concurrent-2`, `concurrent-3` | Two or three visitors at once | `--concurrency 2` / `3` |
| `cold-start` | First request after the model was unloaded | `docker exec ollama ollama stop <model>`, then `--warmup 0 --runs 1` |

**Memory:** during a run, `docker stats --no-stream` shows the Ollama container's memory; the server must keep at least 1 GB free and must not swap.

**Order:** first pass with `BENCH_RUNS=10` for every candidate; then `BENCH_RUNS=30` for the two best.

## 6. Read the results

`summary.md` has one row per prompt length: target and measured prompt tokens, runs, errors, thinking runs, TTFT p50/p95/max, tok/s median/min, longest pause, total p95, and whether all pass marks are met (and if not, which failed). The kinds of error (for example `first token timeout`) are in `summary.json`, and the log names them as they happen.

- **"Runs" lower than `BENCH_RUNS`:** that length was cut short because its first runs all failed (see [stopping early](#3-run-on-a-development-computer)). It fails its pass marks.
- **Numbers shown as "-":** no successful run gave that number (every run of the row failed).
- **The longest prompt that still passes** sets how much history and document text the assistant may put into a prompt.
- **The concurrency that still passes** sets when the assistant answers "busy".
- `runs.jsonl` holds every request, for closer looks.

## 7. Record the outcome

Summarise in the model-choice ADR: model, licence, situations, the summary tables, memory, and the decision. Use the labels, never the server's address or other server details. Raw results stay out of git.
