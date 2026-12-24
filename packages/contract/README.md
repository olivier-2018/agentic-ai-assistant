# packages/contract: the API contract

The machine-readable description of the assistant's API, shared with every client:

- `openapi.json`: generated from the API code; the **source of truth** for clients.
- Generated TypeScript types, for the widget, the admin UI and the portfolio.
- `assistant.schema.json`: the JSON Schema of an assistant's settings file.

**Status:** placeholder. `openapi.json` arrives in milestone M0 PR 9 (contract v0, ADR 0003); `assistant.schema.json` in PR 10 (ADR 0004).

**Licence:** MIT ([LICENSE](LICENSE)), unlike the server (AGPL-3.0-only): anyone may build a client on the contract without obligations. Commercial help with integrations: [LICENSING.md](../../LICENSING.md#commercial-services).

## Rules

- Files here are **generated**, never edited by hand. Regenerate them from the code in the same PR that changes the API.
- Contract tests fail when the code and these files differ.
- Once clients use `/v1`, changes are additions only; a breaking change needs `/v2` and an ADR.

See [docs/contract.md](../../docs/contract.md).
