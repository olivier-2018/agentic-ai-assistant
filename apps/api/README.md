# apps/api: the assistant API

Python 3.12 application: the chat API (answers streamed as Server-Sent Events), the private admin API, the LangGraph orchestration of each assistant, session recording to PostgreSQL, visitor limits and guardrails. See [docs/architecture.md](../../docs/architecture.md).

**Status:** the contract, version 0 ([ADR 0003](../../docs/adr/0003-api-contract-v0.md)): every public endpoint is declared and checks its request, then answers 501 `not_implemented`. Behaviour arrives in milestone M1 (runtime core). There is no server program yet. The assistant settings files are read and validated ([ADR 0004](../../docs/adr/0004-assistant-settings-file.md)); the server will load them at start-up from M1.

## Layout

| Path | Contents |
| --- | --- |
| `src/assistant_api/` | The package. `py.typed` marks it as typed for mypy |
| `src/assistant_api/contract/` | The public contract: data descriptions (`models.py`), the error format (`errors.py`), request ids (`request_id.py`), the rules checked on every request (`edge.py`), the endpoint declarations (`app.py`) and the builder of `packages/contract/openapi.json` (`openapi.py`; run with `uv run python -m assistant_api.contract export`) |
| `src/assistant_api/config/` | Assistant settings files ([ADR 0004](../../docs/adr/0004-assistant-settings-file.md)): the data descriptions (`models.py`), the checks every text gets (`content.py`: secrets, placeholders, invisible characters), the safe reader (`reader.py`), the JSON Schema (`schema.py`), and the `validate` and `schema` commands (`python -m assistant_api.config`) |
| `src/assistant_api/publish.py` | Writes generated files into the repository safely (refuses symbolic links, swaps the file in); used by both export commands |
| `tests/` | Tests, named as behaviours; they use a fake model, never a real one. `config_samples.py` holds the valid settings document the settings tests start from |
| `pyproject.toml` | Package metadata and runtime libraries only |

Developer tools (ruff, mypy, pytest) and their settings live in the root `pyproject.toml`; there is one lock file (`uv.lock`) and one environment (`.venv`) for the whole repository.

## Commands

Run from the repository root; see [CONTRIBUTING.md](../../CONTRIBUTING.md#commands).

## Must not

- Expose admin routes on the public listener, or trust forwarded headers from unknown senders.
- Read secrets from anywhere but the environment or Docker secrets.
- Treat user input, retrieved documents or model output as instructions.
