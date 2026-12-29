# packages/contract: the API contract

The machine-readable description of the assistant's API, shared with every client.

| File | What it is | Status |
| --- | --- | --- |
| [`openapi.json`](openapi.json) | The API in OpenAPI 3.1, generated from the server code; the **source of truth** for clients | Contract version 0 (milestone M0, ADR 0003) |
| Generated TypeScript types | Types for the widget, the admin UI and the portfolio | From milestone M3 (below) |
| [`assistant.schema.json`](assistant.schema.json) | The JSON Schema of an assistant's settings file (`<id>.yaml`), generated from the server code: entry names, types and bounds, never any assistant's values | Version 1 of the format (milestone M0, ADR 0004) |

Plain-language guide, with diagrams of a conversation in each run mode: [docs/contract.md](../../docs/contract.md). Reasons: [ADR 0003](../../docs/adr/0003-api-contract-v0.md).

**Licence:** MIT ([LICENSE](LICENSE)), unlike the server (AGPL-3.0-only): anyone may build a client on the contract without obligations. Commercial help with integrations: [LICENSING.md](../../LICENSING.md#commercial-services).

## Rules

- Files here are **generated**, never edited by hand. From the repository root, regenerate `openapi.json` with `uv run python -m assistant_api.contract export` and `assistant.schema.json` with `uv run python -m assistant_api.config schema`, in the same PR that changes the API or the settings format.
- An editor can check a settings file against `assistant.schema.json` as you type, for example with a first line `# yaml-language-server: $schema=<path to assistant.schema.json>`. The server always validates with its own code, which also checks rules a schema cannot express (listed in the schema's description).
- Contract tests fail when the code and these files differ.
- Version 0 may still change until the portfolio adopts it (M3). After that, `/v1` gets additions only; a breaking change needs `/v2` and an ADR.

## TypeScript types: from milestone M3

The types will be generated from `openapi.json` when the first TypeScript clients arrive (the widget and the portfolio integration, M3).

- **Why wait:** the repository has no Node.js toolchain yet; adding a second package manager, lock file and CI steps before any JavaScript exists costs more than it gives. Nothing uses the types before M3, and the contract may still change until then. The types can be generated from `openapi.json` at any time, so nothing is lost.
- **What waiting costs:** no drift check for TypeScript clients until M3, and a client started earlier cannot import ready-made types. Awkward generated shapes would show up late; the explicit stream-event schema (`ChatStreamEvent`, told apart by its `event` field) and the stable operation names (`chat`, `getSession`, …) are there to keep the generated code clean.
