# agentic-ai-assistant

A self-hosted, extensible AI assistant platform. It runs small language models on a CPU, answers over a streaming HTTP API, records every session, and enforces visitor limits. It can run standalone as a public chat page, or be embedded into a website as its chat assistant through a framework-agnostic web component.

## Status

Early setup (milestone M0). Nothing runs yet: the repository currently holds its rules, tooling and decisions. Features arrive milestone by milestone.

## Configuration

All settings and their default values are in [`.env.example`](.env.example), grouped by section (model server, latency targets, assistant API, secrets, benchmark tool, evaluation packs). The code has no built-in defaults: a missing setting stops the program with a message naming it.

Copy the file to `.env` (never committed), adjust the values for your machine, and run tools with `uv run --env-file .env …`. Secrets stay empty in `.env.example`; set them only in `.env` or the server's environment.

## External services and models

What this repository needs but does not run itself, and what it runs in its own containers. This list is updated in the same PR that adds a dependency.

| Service or model | Used for | Provided by | Needed from | How it is reached |
| --- | --- | --- | --- | --- |
| **Ollama** (model server) | Running the chat and embedding models | A container run separately, on your computer and on the server | Now (benchmark) | `LLM_BASE_URL` in `.env` (OpenAI-compatible API) |
| Chat model | Writing answers | Pulled into Ollama by you; chosen by measurement (M0b). Candidates and settings: [deploy/ollama](deploy/ollama/README.md) | Now (benchmark) | Named in the settings (`BENCH_MODEL` today) |
| Embedding model | Turning text into numbers for document search | Pulled into Ollama by you; chosen by measurement (M2). First candidate: `nomic-embed-text` | M2 (RAG) | Through Ollama, like the chat model |
| **Qdrant** (vector database) | Searching document passages | Deployed from a separate repository | M2, when the production search path is evaluated | A URL and an API key in `.env` *(added in M2)*; the client library version must match the server |
| **PostgreSQL** | Session records, settings, audit log | **This repository**, in its own container on a private network ([ADR 0001, section 10](docs/adr/0001-foundational-decisions.md#10-storage)) | M1 | Settings added in M1 |
| **Claude Code** with the owner's subscription | Generating and judging evaluation data only | Your computer, by hand; never CI, never the server | Generating level-2 evaluation packs, and optional judging ([ADR 0002](docs/adr/0002-evaluation-strategy.md)) | Your own Claude Code login; no API key |

## Tests and checks

This section is the entry point for every kind of test; each links to its detailed description. Kinds marked *(planned)* arrive with the milestone named; this section grows with them.

### Kinds of tests

| Kind | What it checks | Where it runs | When | Details |
| --- | --- | --- | --- | --- |
| Static checks | Style, likely bugs, security rules, docstrings (ruff); types (mypy) | Your computer, CI | Before each push; every PR | [CI process](docs/ci-process.md#31-lint-format-types-tests-python) |
| File checks | Secrets, keys, forbidden files, file hygiene (git hooks) | Your computer, CI | Each commit; every PR | [pre-commit](docs/pre-commit.md) |
| Unit tests | Each part alone, with a **fake model** (no real model, no network) | Your computer, CI | Before each push; every PR | Per part: [benchmark tool and evaluation packs](evals/README.md#where-and-when-each-part-runs); API *(M1)* |
| Contract tests | The API matches its published contract (`packages/contract/openapi.json`), the file is valid OpenAPI, and the request rules at the edge (limits, formats, error format, request ids) hold | Your computer, CI | Every PR | `apps/api/tests/test_contract_*.py`; layers added per milestone: [ADR 0003, section 10](docs/adr/0003-api-contract-v0.md#10-how-the-contract-is-verified) |
| Settings tests | Every entry of the assistant settings file (accepted and refused values, with a test that fails if an entry has none), the rules across entries, the checks on every text, the safe reader, the published schema (`assistant.schema.json`) and the public example | Your computer, CI | Every PR | `apps/api/tests/test_config_*.py`; [ADR 0004, section 10](docs/adr/0004-assistant-settings-file.md#10-how-it-is-verified) |
| Integration tests *(planned, M1)* | The API with its database and vector store, fake model | Your computer (Docker), CI | Every PR | `apps/api` *(M1)* |
| Frontend tests *(planned, M3/M4)* | Chat widget and admin UI | Your computer, CI | Every PR | `packages/widget`, `apps/admin` |
| Security scans | Secrets in the history, vulnerable dependencies, risky code and configuration | CI, and locally on demand | Every PR, every merge, weekly | [CI process](docs/ci-process.md) |
| Benchmark | A **real model's** speed at several prompt lengths and loads | Your computer, the server | By hand, when choosing or changing a model | [evals](evals/README.md) |
| Answer-quality evaluation *(planned, M0a/M0b)* | A **real model's** answers on an evaluation pack: correct, grounded in the passages, "I don't know" when they lack the answer, safe | Your computer, the server | By hand, before choosing a model or publishing a model, prompt or document change | [evals](evals/README.md), [ADR 0002](docs/adr/0002-evaluation-strategy.md) |
| Retrieval evaluation and embedding benchmark *(planned, M2)* | Whether the search finds the right passages; an embedding model's speed and quality | Your computer, the server | By hand, when tuning an assistant's documents or choosing an embedding model | [evals](evals/README.md), [ADR 0002](docs/adr/0002-evaluation-strategy.md) |
| Load test *(planned, M6)* | Two or three simultaneous visitors on the server | The server (staging) | By hand, before a release | Runbook *(M6)* |

**Never in CI:** anything that needs a real model or Claude (benchmark, answer-quality and retrieval evaluations, load test). CI has no model, and timings measured on CI machines say nothing about the server. Evaluation data is reviewed by a person before any model sees it ([ADR 0002, section 5](docs/adr/0002-evaluation-strategy.md#5-human-vetting-gate)).

### Rules for tests

- **Each part hosts its own tests**, in a `tests/` folder next to its code (for example `evals/bench/tests/`, later `apps/api/tests/`). Each such folder is listed in `testpaths` in the root `pyproject.toml`, so `uv run pytest` always runs all of them.
- **Categories (pytest markers).** A test without a marker is a unit or contract test: fake model, no network, no services. Others carry a marker:

  | Marker | Needs | Runs by default | How to run it |
  | --- | --- | --- | --- |
  | *(none)* | Nothing | Yes, everywhere | `uv run pytest` |
  | `integration` *(from M1)* | Services started with Docker | No | `uv run pytest -m integration` |
  | `needs_model` | A real model server | No, and **never in CI** | `uv run pytest -m needs_model` |

  Markers are registered in `pyproject.toml`, and an unregistered one fails the run, so a typo cannot silently turn a test off. A new category is registered in the PR that first uses it; how to run a part's marked tests is described in that part's README.
- **No flaky tests.** A test that sometimes fails without a code change is fixed or removed at once, never re-run until it passes. Tests do not depend on the wall clock or on timing margins where a fake clock can be used, and never on a real network or model.
- **Coverage is a hint, not a target.** The report shows which lines no test runs; there is no minimum percentage until the API code exists (M1).

### Run everything (the fast checks CI runs)

```sh
scripts/check.sh
```

It installs the locked versions, then runs lint, format check, strict types, the default tests with a **coverage report** (the lines no test runs are listed), and the git-hook file checks, and stops at the first failure. The security scans need downloads or Docker: [run them locally](docs/ci-process.md#3-run-the-checks-locally).

### Run only part of it

| To run | Command |
| --- | --- |
| The tests of one part | `uv run pytest evals/bench/tests` |
| One test file | `uv run pytest evals/bench/tests/test_bench_client.py` |
| One test | `uv run pytest "evals/bench/tests/test_bench_client.py::test_stops_when_the_answer_stalls"` |
| Tests whose name contains a word | `uv run pytest -k timeout` |
| Only the tests that failed last time | `uv run pytest --lf` |
| Stop at the first failure, with details | `uv run pytest -x -vv` |
| One category | `uv run pytest -m integration` (see the table above) |
| Coverage of one part | `uv run pytest evals/bench/tests --cov --cov-report=term-missing` |
| Coverage as a web page | `uv run pytest --cov --cov-report=html`, then open `htmlcov/index.html` (ignored by git) |
| One check on one file | `uv run ruff check <file>`, `uv run mypy <file>` |

## Updating Python packages

**How versions work.** Each `pyproject.toml` sets a **minimum** for a package (for example `fastapi>=0.168.4`). The lock file `uv.lock` records the **exact** version of every package, sub-dependencies included, with a fingerprint (hash) of each file. When the lock file is written, uv picks the **highest** version allowed. After that nothing changes by itself: `uv sync --locked` and CI install exactly what `uv.lock` says.

**Who proposes updates.** Dependabot opens a PR one week after a release ([security, section 6](docs/security.md#6-pinned-versions-and-how-they-are-updated)); CI runs every check on it. Review it like any other PR: look at the diff of `uv.lock` and at the package's changelog.

**By hand:**

| To | Command |
| --- | --- |
| See which packages have newer versions | `uv tree --outdated --depth 1` (every level: leave out `--depth 1`) |
| Upgrade one package, within its minimum | `uv lock --upgrade-package <name>`, then `uv sync --locked` |
| Upgrade everything | `uv lock --upgrade`, then `uv sync --locked` |
| Raise a minimum (for example to require a security fix) | `uv add --package assistant-api '<name>>=<version>'` for an API library, `uv add --dev '<name>>=<version>'` for a developer tool |

Then, for every upgrade:

1. Keep it in **its own branch and PR**, one package (or one related group) at a time.
2. Run `scripts/check.sh`. If FastAPI changed how it writes the contract, the drift test fails: regenerate with `uv run python -m assistant_api.contract export` and review the diff of `packages/contract/openapi.json`.
3. Check `git diff uv.lock`: only the packages you meant, plus their sub-dependencies.
4. Run the dependency audit ([how](docs/ci-process.md#34-dependency-audit-dependencies)).
5. Commit `uv.lock` (and `pyproject.toml` if a minimum changed).

A new package is a different step: it is checked first ([security, section 7](docs/security.md#7-adding-a-dependency)). **uv itself** is pinned in three places that move together, in their own PR: `required-version` in the root `pyproject.toml`, the `uv_build` range in each member's `pyproject.toml`, and the uv version and checksum in the CI workflow (see the comments there).

## Documentation

- [Vision](docs/vision.md): what the platform is for, and what it is not
- [Architecture](docs/architecture.md): the parts, the request flow and the trust boundaries
- [Roadmap](docs/roadmap.md): milestones and their status
- [Decisions (ADRs)](docs/adr/): why things are the way they are, starting with [ADR 0001](docs/adr/0001-foundational-decisions.md)
- [Contract](docs/contract.md): the API clients use, with diagrams of a conversation in each run mode; the source of truth is [`packages/contract/openapi.json`](packages/contract/openapi.json) ([ADR 0003](docs/adr/0003-api-contract-v0.md))
- [Concepts](docs/concepts.md): glossary of the terms used
- [Security](docs/security.md): every security measure, CI check and review, in one place
- [CI process](docs/ci-process.md): what CI runs, how to run each check locally, and how to fix a failure
- [Evaluations](evals/README.md): measuring models with a real model server: the benchmark now; answer-quality and retrieval evaluations planned ([ADR 0002](docs/adr/0002-evaluation-strategy.md))

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, commands, the PR workflow and the security rules. Contributions from others are merged after their author signs the [Contributor License Agreement](CLA.md).

## Commercial support

Integration help, custom development (including on the MIT-licensed widget and contract), RAG customisation, support subscriptions, training, and a commercial licence for the platform: see [LICENSING.md](LICENSING.md#commercial-services). To get in touch, start with the pinned Discussions post [How to make a commercial enquiry](https://github.com/olivier-2018/agentic-ai-assistant/discussions/9).

## License

Open source, in two parts ([LICENSING.md](LICENSING.md)):

- the platform: [GNU AGPL-3.0-only](LICENSE), also available under a commercial licence;
- the chat widget and the API contract: [MIT](packages/widget/LICENSE).

Copyright (C) 2026 olivier-2018. Versions published before this licensing was introduced remain available under the MIT licence.
