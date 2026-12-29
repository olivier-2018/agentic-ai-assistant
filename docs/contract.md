# API contract, version 0

The interface between the assistant and its clients (the portfolio backend, the chat widget), in plain language. The **source of truth** is the generated file [`packages/contract/openapi.json`](../packages/contract/openapi.json): it is built from the server code, and a test fails if the code and the file differ. When this page and the file disagree, the file is right.

Why each rule is the way it is: [ADR 0003](adr/0003-api-contract-v0.md). Earlier decisions it builds on: [ADR 0001](adr/0001-foundational-decisions.md), sections 6, 14 and 17.

**Version 0 is a skeleton:** every endpoint exists and checks its request, then answers 501 `not_implemented`. Behaviour arrives in milestone M1.

## Versioning

- The contract's version is `info.version` in `openapi.json`: **0.2.0** now (0.2.0 added `suggestions` to `getInfo`, ADR 0004). Each change before milestone M3 raises the middle number. When the portfolio adopts the contract (M3), it becomes **1.0.0**.
- Until M3 the contract may still change. After that, paths under `/v1` only get **additions**: new optional fields, new reply fields, new endpoints, new error codes. A breaking change needs `/v2` and an ADR.
- **Clients must be tolerant:** ignore reply fields and stream events they do not know, and handle an unknown error `code` by its HTTP status. That is what makes additions safe.
- Change order across repositories: assistant first (backward-compatible), deploy, client adopts, old path removed.

## Endpoints

| Method and path | Name in `openapi.json` | Purpose | Success |
| --- | --- | --- | --- |
| `POST /v1/assistants/{assistant_id}/chat` | `chat` | Send one message and receive the answer as a stream | `200`, `text/event-stream` |
| `GET /v1/assistants/{assistant_id}/session` | `getSession` | Get the conversation so far | `200`, JSON |
| `POST /v1/assistants/{assistant_id}/session/end` | `endSession` | End the session and free its place; the record is kept | `204` |
| `GET /v1/assistants/{assistant_id}/info` | `getInfo` | Name, welcome message, recording notice and its version, retention, message limit, up to four suggestions | `200`, JSON |
| `GET /health` | `getHealth` | `{"status": "ok"}` (200) or `{"status": "unavailable"}` (503) | `200` |
| `GET /version` | `getVersion` | The contract version; more only for identified callers | `200`, JSON |

`{assistant_id}` is 2 to 32 lowercase letters, digits and hyphens, starting with a letter, for example `portfolio`.

**Not in the public contract:** the admin API (`/admin/v1/*`, private, its own contract in M4) and `/metrics` (monitoring, never routed publicly). The server serves no documentation pages.

## How a conversation travels

### Portfolio mode: embedded in the portfolio website

The browser never talks to the assistant directly. The portfolio's backend passes each request on, proves who it is with the service key, and says who the visitor is.

```mermaid
sequenceDiagram
    autonumber
    participant B as Visitor's browser (chat widget)
    participant RP as Reverse proxy (nginx-based, HTTPS)
    participant PB as Portfolio backend
    participant API as Assistant API
    participant M as Model

    B->>RP: message (HTTPS)
    RP->>PB: passes it on, with the visitor's address
    Note over PB: own rate limit
    PB->>API: POST /v1/assistants/portfolio/chat<br/>Authorization: Bearer (service key)<br/>X-Client-IP, X-Request-Id<br/>body: session_id (if any), message, locale
    Note over API: request id kept or replaced<br/>service key checked, from a trusted sender only<br/>X-Client-IP believed only then<br/>request rules, then visitor limits
    alt refused
        API-->>PB: 401, 403, 409, 410, 422, 429 or 503<br/>error JSON + X-Request-Id
    else accepted
        API-->>PB: 200 text/event-stream, X-Accel-Buffering: no
        API-->>PB: event: session (session id)
        API->>M: prompt
        loop while the model reads the prompt
            API-->>PB: keep-alive comment
        end
        loop each piece of the answer
            M-->>API: next words
            API-->>PB: event: token
        end
        API-->>PB: event: sources (if documents were used)
        API-->>PB: event: done (or event: error)
    end
    PB-->>RP: passes the stream on unchanged
    RP-->>B: stream, not held back
```

On a reload, the widget asks for the conversation so far (`getSession`) through the same path, with the session id in the `X-Session-Id` header.

### Standalone mode: the assistant's own public page

The assistant serves its own chat page through the reverse proxy, with strict visitor limits. The reverse proxy is the only sender whose forwarded-address header is believed. The public route forwards only `/v1/*`, `/health`, `/version` and the page; the admin UI lives on a separate private hostname and is not shown here.

```mermaid
sequenceDiagram
    autonumber
    participant B as Visitor's browser (assistant's page)
    participant RP as Reverse proxy (nginx-based, HTTPS)
    participant API as Assistant API
    participant M as Model

    B->>RP: GET /v1/assistants/{assistant_id}/info
    RP->>API: passes it on, with the visitor's address
    API-->>B: name, welcome message, recording notice and its version
    Note over B: the visitor reads and accepts the notice
    B->>RP: POST .../chat<br/>message, locale, notice_ack_version
    RP->>API: passes it on, with the visitor's address
    Note over API: address believed only from the proxy<br/>notice accepted? request rules<br/>limits: sessions per address, messages per minute,<br/>active sessions in total
    alt refused
        API-->>B: 403, 409, 422, 429 or 503, error JSON
    else accepted
        API->>M: prompt
        API-->>B: stream: session, keep-alive comments, token events,<br/>sources, done (same as portfolio mode)
    end
    B->>RP: POST .../session/end, X-Session-Id
    RP->>API: passes it on
    API-->>B: 204: place freed, the record is kept
```

Trying and measuring guardrails is **not** done on this public page: that happens privately in the admin playground (M4) and the evaluations in the admin UI (M5).

## Chat request body

JSON. **Unknown fields are refused** (422).

| Field | Required | Rule |
| --- | --- | --- |
| `session_id` | no | Omitted on the first message; the server creates the session and sends its id in the `session` event |
| `message` | yes | At most **2,000 characters** as received. Control characters other than tab and line breaks are removed, and line breaks are written as `\n`. What remains must contain at least one character that is not a space |
| `locale` | yes | `en` for now |
| `notice_ack_version` | in standalone mode, on a session's first message | The version of the recording notice the visitor accepted (up to 32 letters, digits, `.`, `_`, `-`); without it the reply is 403 |

- **Characters** are Unicode code points. A browser's `string.length` counts most emoji twice, so a client that checks with it is stricter than the server, never looser.
- **2,000 is the ceiling,** fixed in code; no setting changes it. Each assistant may set a lower limit, reported as `max_message_chars` by `getInfo`. A message over the limit gets 422 `message_too_long`.
- **Suggestions** (`getInfo`): up to four starters, each a `label` (button text, at most 60 characters) and a `text` (at most 300 characters). Clicking one only fills the message box; the visitor edits and sends it, so nothing is sent automatically. Show suggestions, like `display_name`, `welcome_message` and the notice text, as plain text, never as HTML or Markdown.
- **Invisible formatting characters** (such as zero-width spaces) are kept here; the input guard decides about them in M1.
- A request body over **32 KiB** is refused with 413 (enforced from M1).

## Headers

| Header | Direction | Rule |
| --- | --- | --- |
| `Authorization: Bearer <service key>` | portfolio backend → API | Required on every `/v1` request in `portfolio` mode. Not used in `standalone` mode. Never accepted for the admin API |
| `X-Session-Id` | client → API | Required on `getSession` and `endSession`. **Never put a session id in a URL**: URLs end up in logs |
| `X-Client-IP` | portfolio backend → API | The visitor's address. Believed only with a valid service key from a trusted sender; missing or malformed with a valid key, the request is refused. Ignored in `standalone` mode |
| `X-Request-Id` | both ways | Optional on requests; kept only if it is a UUID in lowercase, otherwise replaced (never refused). **Every** reply carries one |
| `X-Accel-Buffering: no` | API → proxies | On the chat stream, so nginx-based proxies pass each event on at once |
| `Retry-After` | API → client | On 429 and 503 when waiting helps; the same number as `retry_after` |

**Rules for every request:**

- **No query strings.** No endpoint takes one, and a request with any query string is refused (422). A session id put in a URL by mistake therefore fails at once.
- **`Authorization`, `X-Session-Id` and `X-Client-IP` at most once each.** Sent twice, the request is refused (422), so no component can read a different value from the one the server checked.
- **No trailing-slash redirects.** `/health/` gets 404 `not_found`.

## Session ids

- Created by the server: 256 random bits, written as 43 URL-safe characters (letters, digits, `-`, `_`). Not guessable, not derived from the address.
- A **bearer secret**: whoever holds it can read the conversation. Sent only in the `X-Session-Id` header or the chat body.
- Belongs to one assistant; presented to another, it gets the same 404 as an unknown id. Not bound to an address, because mobile clients change address.
- Ends after the session length or the idle timeout, or on `endSession`. After that, **every request with it gets 410**: the visitor can no longer read the conversation. The record stays, for the admin, until the retention purge.
- Ending a session does not reset the visitor limits: starting new sessions is limited per client address too.

## The chat stream

Each message of the stream has an `event:` line (its name) and a `data:` line (one line of JSON). In `openapi.json` this is the schema `ChatStreamEvent`.

| Event | When | Data |
| --- | --- | --- |
| `session` | First, exactly once | `session_id` |
| `token` | Repeatedly | `text`: the next piece of the answer |
| `sources` | At most once, after the answer, if documents were used | Up to 10 sources: `title` (up to 200 characters) and `url` (always `https://`, without spaces, quotes, angle brackets or similar characters; still parse and encode it before showing it) |
| `done` | Last, on success | `input_tokens`, `output_tokens`, `first_token_ms`, `total_ms` |
| `error` | Last, instead of `done`, on failure | The error format below |

- Errors **before** the stream starts are ordinary error replies; only failures after the `200` arrive as an `error` event.
- Comment lines (starting with `:`) are keep-alive signals sent while the model reads the prompt: ignore them.
- Streams are not resumed. After a dropped connection, reload the conversation with `getSession`.
- Closing the stream stops the answer and frees the CPU.
- Read the stream with `fetch`: the browser's `EventSource` cannot send a request body or headers.

## Errors

Every error reply, and the `error` event, has the same JSON shape: `code` (machine-readable), `message` (a short sentence), `request_id`, and `retry_after` in seconds where waiting helps. **Messages never echo the request** and never show internal details; a refused request may name the field, never its value.

| Status | `code` values |
| --- | --- |
| 401 | `unauthorized` (missing or wrong service key) |
| 403 | `notice_not_accepted` |
| 404 | `assistant_not_found`, `session_not_found`, `not_found` (no endpoint at this address) |
| 405 | `method_not_allowed` (the `Allow` header lists the right method) |
| 409 | `session_already_active` (this visitor already has an active session) |
| 410 | `session_ended` |
| 413 | `request_too_large` |
| 422 | `invalid_request`, `message_too_long` |
| 429 | `rate_limited`, `busy` |
| 500 | `internal_error` |
| 501 | `not_implemented` (version 0) |
| 503 | `capacity_reached`, `assistant_disabled`, `unavailable` |

New codes may be added; a client that meets an unknown one falls back on the HTTP status.

## Changing the contract

1. Change the data descriptions or endpoint declarations in [`apps/api/src/assistant_api/contract/`](../apps/api/src/assistant_api/contract/).
2. Regenerate the file from the repository root: `uv run python -m assistant_api.contract export`.
3. Review the diff of `packages/contract/openapi.json`, update this page, and commit both in the same PR. Before M3, raise the middle number of `CONTRACT_VERSION`.

The tests (`apps/api/tests/test_contract_*.py`) check that the committed file matches the code, that it is valid OpenAPI, and every rule on this page that version 0 can enforce. Which tests arrive in later milestones: [ADR 0003, section 10](adr/0003-api-contract-v0.md#10-how-the-contract-is-verified). Security summary: [ADR 0003, section 11](adr/0003-api-contract-v0.md#11-security-summary).
