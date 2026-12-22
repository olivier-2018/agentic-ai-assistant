# agentic-ai-assistant

A self-hosted, extensible AI assistant platform. It runs small language models on a CPU, answers over a streaming HTTP API, records every session, and enforces visitor limits. It can run standalone as a public chat page, or be embedded into a website as its chat assistant through a framework-agnostic web component.

## Status

Early setup (milestone M0). Nothing runs yet: the repository currently holds its rules, tooling and decisions. Features arrive milestone by milestone.

## Configuration

All settings and their default values are in [`.env.example`](.env.example), grouped by section (model server, latency targets, assistant API, secrets, benchmark tool). The code has no built-in defaults: a missing setting stops the program with a message naming it.

Copy the file to `.env` (never committed), adjust the values for your machine, and run tools with `uv run --env-file .env …`. Secrets stay empty in `.env.example`; set them only in `.env` or the server's environment.

## Tests and checks

This section is the entry point for every kind of test; each links to its detailed description. Kinds marked *(planned)* arrive with the milestone named; this section grows with them.

### Kinds of tests

| Kind | What it checks | Where it runs | When | Details |
| --- | --- | --- | --- | --- |
| Static checks | Style, likely bugs, security rules, docstrings (ruff); types (mypy) | Your computer, CI | Before each push; every PR | [CI process](docs/ci-process.md#31-lint-format-types-tests-python) |
| File checks | Secrets, keys, forbidden files, file hygiene (git hooks) | Your computer, CI | Each commit; every PR | [pre-commit](docs/pre-commit.md) |
| Unit tests | Each part alone, with a **fake model** (no real model, no network) | Your computer, CI | Before each push; every PR | Per part: [benchmark tool](evals/README.md#where-and-when-each-part-runs); API *(M1)* |
| Contract tests *(planned, M0a/M1)* | The API matches its published contract (OpenAPI) | Your computer, CI | Every PR | `apps/api` *(M1)* |
| Integration tests *(planned, M1)* | The API with its database and vector store, fake model | Your computer (Docker), CI | Every PR | `apps/api` *(M1)* |
| Frontend tests *(planned, M2/M4)* | Chat widget and admin UI | Your computer, CI | Every PR | `packages/widget`, `apps/admin` |
| Security scans | Secrets in the history, vulnerable dependencies, risky code and configuration | CI, and locally on demand | Every PR, every merge, weekly | [CI process](docs/ci-process.md) |
| Benchmark | A **real model's** speed at several prompt lengths and loads | Your computer, the server | By hand, when choosing or changing a model | [evals](evals/README.md) |
| Golden-set evaluation *(planned, PR 6 / M3)* | A **real model's** answer quality on fixed questions | Your computer, the server | By hand, before publishing a model, prompt or document change | [evals](evals/README.md) |
| Load test *(planned, M6)* | Two or three simultaneous visitors on the server | The server (staging) | By hand, before a release | Runbook *(M6)* |

**Never in CI:** anything that needs a real model (benchmark, golden set, load test). CI has no model, and timings measured on CI machines say nothing about the server.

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

## Documentation

- [Vision](docs/vision.md): what the platform is for, and what it is not
- [Architecture](docs/architecture.md): the parts, the request flow and the trust boundaries
- [Roadmap](docs/roadmap.md): milestones and their status
- [Decisions (ADRs)](docs/adr/): why things are the way they are, starting with [ADR 0001](docs/adr/0001-foundational-decisions.md)
- [Contract outline](docs/contract.md): the API clients use
- [Concepts](docs/concepts.md): glossary of the terms used
- [Security](docs/security.md): every security measure, CI check and review, in one place
- [CI process](docs/ci-process.md): what CI runs, how to run each check locally, and how to fix a failure
- [Evaluations](evals/README.md): measuring models with a real model server: the benchmark (and, planned, the golden set)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, commands, the PR workflow and the security rules.

## License

[MIT](LICENSE)
