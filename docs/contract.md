# API contract (outline, version 0)

The interface between the assistant and its clients (the portfolio backend, the chat widget, the admin UI). This page is an **outline** in plain language. From milestone M0 PR 9 (contract v0, ADR 0003), the generated `packages/contract/openapi.json` becomes the **source of truth**, and tests fail if the code and that file differ.

Decision record: [ADR 0001](adr/0001-foundational-decisions.md), section 14. The detailed contract will get its own ADR.

## Versioning

- **Version 0** is what milestone M1 builds against. It may still change until the portfolio adopts it (milestone M3).
- After that, paths under `/v1` only get **additions**. A breaking change needs `/v2` and an ADR.
- Change order across repositories: assistant first (backward-compatible), deploy, client adopts, old path removed.

## Endpoints

| Method and path | Purpose |
| --- | --- |
| `POST /v1/assistants/{id}/chat` | Send one message and receive the answer as a stream |
| `GET /v1/assistants/{id}/session` | Get the conversation so far (session id in a header) |
| `POST /v1/assistants/{id}/session/end` | End the session and free its place; the record is kept |
| `GET /v1/assistants/{id}/info` | Public metadata: name, welcome message, recording notice and its version, retention period |
| `GET /health` | Health of the service and its dependencies. Unidentified callers see only the overall status |
| `GET /version` | Code version, configuration version, model. Details only for identified callers (service key or admin); others get a minimal reply |
| `GET /metrics` | Measurements for monitoring. Never routed publicly |
| `/admin/v1/*` | Admin API: private, authenticated, never on a public hostname |

### Chat request body

| Field | Required | Meaning |
| --- | --- | --- |
| `session_id` | no | Omitted on the first message; the server creates the session and returns its id |
| `message` | yes | Only the new message; the server owns the history |
| `locale` | yes | Visitor language, `en` for now |
| `notice_ack_version` | standalone: yes | Version of the recording notice the visitor accepted; the server refuses the first message without it |

Messages have a maximum length, set per assistant.

## Headers

| Header | Direction | Meaning |
| --- | --- | --- |
| `Authorization: Bearer <service key>` | client → API | Required in `portfolio` mode on every `/v1` request. Never accepted on `/admin/v1/*` |
| `X-Session-Id` | client → API | The session id when reading or ending a session. **Never put a session id in a URL**: URLs end up in logs |
| `X-Client-IP` | portfolio backend → API | The visitor's address; believed only with a valid service key from a trusted address. Missing or malformed with a valid key: the request is refused. Ignored in `standalone` mode |
| `X-Request-Id` | both ways | Joins logs and traces across services. A client's value is kept only if it matches a strict format (a UUID); otherwise a new one is generated |
| `X-Accel-Buffering: no` | API → proxies | Tells nginx-based proxies not to hold back the stream |

## Streamed answer (Server-Sent Events)

The response to a chat request is `text/event-stream`, a sequence of events:

| Event | When | Content |
| --- | --- | --- |
| `session` | First | The session id (new or existing) |
| `token` | Repeatedly | The next piece of the answer |
| `sources` | After the answer, if documents were used | Titles and `https` links of the passages used |
| `done` | Last, on success | Token counts and timings |
| `error` | Instead of `done`, on failure | Same fields as an error reply (below) |

While the model is still reading the prompt, the server sends empty keep-alive comments so proxies do not cut the connection. Closing the stream stops the generation and frees the CPU.

## Error replies

Every error carries a machine-readable `code`, a readable `message`, the `request_id` and, where useful, `retry_after` in seconds. Error messages never reveal internal details.

| HTTP status | Meaning |
| --- | --- |
| 401 | Missing or wrong service key |
| 403 | Recording notice not accepted |
| 404 | Unknown assistant or session |
| 409 | This visitor already has an active session |
| 410 | The session has ended |
| 422 | The request is badly formed (for example, a message that is too long) |
| 429 | Too many messages, or the assistant is busy |
| 503 | All session places are taken, or the assistant is switched off |

## Session ids

- Created by the server from a secure random source. Not guessable, not derived from the IP.
- A **bearer secret**: whoever holds it can read the conversation. Sent only in the `X-Session-Id` header or the request body, never in a URL.
- Belongs to one assistant. Not bound to an IP address, because mobile clients change address.
- Ends after the absolute session length or the idle timeout, or on `session/end`. The record stays until the retention purge.
- Ending a session does not reset the visitor limits: starting new sessions is limited per client address too.
