# apps/api: the assistant API

Python 3.12 application: the chat API (answers streamed as Server-Sent Events), the private admin API, the LangGraph orchestration of each assistant, session recording to PostgreSQL, visitor limits and guardrails. See [docs/architecture.md](../../docs/architecture.md).

**Status:** empty package (`assistant_api`) with one test. Features arrive from milestone M0 PR 7 (contract) and M1 (runtime core).

## Layout

| Path | Contents |
| --- | --- |
| `src/assistant_api/` | The package. `py.typed` marks it as typed for mypy |
| `tests/` | Tests, named as behaviours; they use a fake model, never a real one |
| `pyproject.toml` | Package metadata and runtime libraries only |

Developer tools (ruff, mypy, pytest) and their settings live in the root `pyproject.toml`; there is one lock file (`uv.lock`) and one environment (`.venv`) for the whole repository.

## Commands

Run from the repository root; see [CONTRIBUTING.md](../../CONTRIBUTING.md#commands).

## Must not

- Expose admin routes on the public listener, or trust forwarded headers from unknown senders.
- Read secrets from anywhere but the environment or Docker secrets.
- Treat user input, retrieved documents or model output as instructions.
