"""Benchmark tool for small language models served through an OpenAI-compatible API.

Purpose: measure what visitors will feel (time to first token, writing speed,
longest pause, total time) at several prompt lengths and loads, so the model is
chosen by measurement (milestone M0b, ADR 0005).

Why it exists: speed on a CPU-only server depends on the model, the prompt
length, the load and the model runtime's caches; published figures do not
transfer. See docs/runbooks/benchmark.md for how to run it.

Where it fits: an operator tool in evals/, not part of the assistant API. It
talks to the model server exactly as the assistant will: streamed chat
completions on the OpenAI-compatible API.

Must not: use anything outside the Python standard library (it runs on the
server without installing anything); store or print server addresses in its
summaries (results may be quoted in ADRs); send anything but synthetic prompts.
"""

__all__: list[str] = []
