# evals: measuring speed and quality

Tools and data that judge a model, a prompt or a document index by measurement rather than impression. Every kind of test in the repository, and how to run it: [README, "Tests and checks"](../README.md#tests-and-checks).

| Folder | Contents | Status |
| --- | --- | --- |
| [`bench/`](bench/README.md) | Benchmark tool: time to first token, writing speed, pauses, memory, at several prompt lengths and loads | Available (M0, PR 5) |
| `golden/` | Golden set: about 30 English test questions (answerable, not answerable, off topic, prompt injection) with expected behaviour and a scoring guide | Planned (M0, PR 6) |
| Runner | Runs the golden set against an assistant version and compares results between versions | Planned (M3) |
| Load test | Two or three simultaneous visitors against the running service | Planned (M6) |

## Where and when each part runs

Two different things live here: the **tools' own tests**, which check that the tools work, and the **evaluations**, which measure a real model with those tools.

| What | Needs | Where | When | How |
| --- | --- | --- | --- | --- |
| Benchmark tool's tests (`bench/tests/`) | Nothing: a fake model server on 127.0.0.1, started by the tests | Your computer, CI (`python` job) | Every `uv run pytest` and `scripts/check.sh`; every PR | `uv run pytest evals/bench/tests` |
| Benchmark | A real model server (Ollama) | Your computer (to check the tool and settings, and rank models roughly); the server (the numbers that decide) | By hand, when choosing or changing a model | [Benchmark runbook](../docs/runbooks/benchmark.md) |
| Golden-set evaluation *(planned)* | A real model, the assistant | Your computer, the server | By hand, before publishing a model, prompt or document change | Defined in M3 |
| Load test *(planned)* | The running service on the server | The staging server | By hand, before a release | Defined in M6 |

**Evaluations never run in CI:** CI has no model server, and speed measured on CI machines says nothing about the server. Tests in this folder that need a real model carry the `needs_model` marker, which `uv run pytest` leaves out ([test categories](../README.md#rules-for-tests)).

## Rules

- **Public material only.** Facts about people come from public sources and are verified by the owner. No private data, no recorded visitor conversations.
- **No server details in tracked results.** Benchmark outputs are written to `evals/bench/results/` and `evals/results/`, which git ignores; only summaries without hostnames or addresses go into ADRs.
- Speed measured on a development computer does not predict production; model choices are made from measurements on the production server.
