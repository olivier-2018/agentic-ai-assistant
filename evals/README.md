# evals: measuring speed and quality

Tools and data that judge a model, a prompt or a document index by measurement rather than impression. The strategy (three layers, evaluation packs, four levels, the human vetting gate, the subscription budget) is in [ADR 0002](../docs/adr/0002-evaluation-strategy.md). Every kind of test in the repository, and how to run it: [README, "Tests and checks"](../README.md#tests-and-checks).

| Part | Contents | Status |
| --- | --- | --- |
| [`bench/`](bench/README.md) | Benchmark tool: time to first token, writing speed, pauses, memory, at several prompt lengths and loads | Available (M0a, PR 5) |
| [`packs/`](packs/README.md): evaluation packs | Documents, questions with expected behaviour, and quotes showing where each answer is; levels 0 (smoke test) to 3 (private) | Available: format and the level-0 smoke pack (M0a, PR 8) |
| [`packs/`](packs/README.md): review and approval tool | Shows quarantined data safely, records the owner's approval by fingerprint; nothing unapproved can be used | Available (M0a, PR 8) |
| Answer-quality runner | Runs a pack against a model (generation layer) and scores it | Planned: minimal version and a level-1 public sample before M0b (M0a, PR 12) |
| Retrieval evaluation and embedding benchmark | Scores the search layer; measures embedding models' speed and quality | Planned (M2) |
| Load test | Two or three simultaneous visitors against the running service | Planned (M6) |

## Where and when each part runs

Two different things live here: the **tools' own tests**, which check that the tools work, and the **evaluations**, which measure a real model with those tools.

| What | Needs | Where | When | How |
| --- | --- | --- | --- | --- |
| Tools' tests (`bench/tests/`, `packs/tests/`) | Nothing: fakes only (the benchmark tests start a fake model server on 127.0.0.1; the pack tests use temporary packs) | Your computer, CI (`python` job) | Every `uv run pytest` and `scripts/check.sh`; every PR | `uv run pytest evals/bench/tests evals/packs/tests` |
| Reviewing a pack | You, reading it | Your computer | Before any model may use a new or changed pack | [Review workflow](packs/README.md#reviewing-a-pack) |
| Benchmark | A real model server (Ollama) | Your computer (to check the tool and settings, and rank models roughly); the server (the numbers that decide) | By hand, when choosing or changing a model | [Benchmark runbook](../docs/runbooks/benchmark.md) |
| Answer-quality and retrieval evaluations *(planned)* | A real model; approved packs; optionally Claude Code as a judge | Your computer, the server | By hand, before choosing a model or publishing a model, prompt or document change | Described when the runner arrives |
| Load test *(planned)* | The running service on the server | The staging server | By hand, before a release | Defined in M6 |

**Evaluations never run in CI:** CI has no model server or Claude login, and speed measured on CI machines says nothing about the server. Tests in this folder that need a real model carry the `needs_model` marker, which `uv run pytest` leaves out ([test categories](../README.md#rules-for-tests)).

## Rules

- **Nothing unreviewed reaches a model.** Downloaded or generated data waits in quarantine until the owner has reviewed and approved it ([ADR 0002, section 5](../docs/adr/0002-evaluation-strategy.md#5-human-vetting-gate)).
- **Public material only in this repository.** Private evaluation packs (level 3) live outside it. No recorded visitor conversations, and no personal data sent to an external model.
- **Dataset licences are respected:** public datasets are downloaded at run time and checked against a recorded checksum; copies are committed only when the licence allows and the sample is small.
- **Licence of the packs:** evaluation packs committed to this repository fall under the repository's licence (AGPL-3.0-only, [LICENSING.md](../LICENSING.md)). Private packs are not part of the repository and are not covered.
- **No server details in tracked results.** Outputs go to `evals/bench/results/` and `evals/results/`, which git ignores; only summaries without hostnames or addresses go into ADRs.
- Speed measured on a development computer does not predict production; model choices are made from measurements on the production server.
