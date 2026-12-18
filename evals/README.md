# evals: measuring speed and quality

Tools and data that judge a model, a prompt or a document index by measurement rather than impression.

**Status:** placeholder.

| Folder (planned) | Contents | Arrives in |
| --- | --- | --- |
| `bench/` | Benchmark tool: time to first token, writing speed, pauses, memory, at several prompt lengths and loads | M0 PR 5 |
| `golden/` | Golden set: about 30 English test questions (answerable, not answerable, off topic, prompt injection) with expected behaviour and a scoring guide | M0 PR 6 |
| Runner | Runs the golden set against an assistant version and compares results between versions | M3 |

## Rules

- **Public material only.** Facts about people come from public sources and are verified by the owner. No private data, no recorded visitor conversations.
- **No server details in tracked results.** Benchmark outputs are written to `evals/bench/results/` and `evals/results/`, which git ignores; only summaries without hostnames or addresses go into ADRs.
- Speed measured on a development computer does not predict production; model choices are made from measurements on the production server.
