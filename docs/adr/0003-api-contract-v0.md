# ADR 0003: API contract, version 0

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** repository owner
- **Related:** [ADR 0001](0001-foundational-decisions.md) (sections 4, 6, 14, 17), [ADR 0002](0002-evaluation-strategy.md) (section 11), [contract outline](../contract.md), [packages/contract](../../packages/contract/README.md)

## Context

ADR 0001 (section 14) decided that clients talk to the assistant through a **versioned HTTP contract** described in OpenAPI, with answers streamed as Server-Sent Events (SSE). [`docs/contract.md`](../contract.md) outlines it in plain language. Before milestone M1 builds the runtime, the contract has to be exact enough to be checked by a machine. That means fixed field names, types, length limits, formats, status codes and error shapes, so that the server, the chat widget and the portfolio backend can each be tested against the same file.

Terms used below:

- **OpenAPI:** a standard JSON format that describes an HTTP API: its paths, parameters, request and response bodies, and errors. Tools can check it and generate client code from it.
- **pydantic:** the Python library that describes data as classes and checks incoming data against them. **FastAPI** is the web framework that uses pydantic and produces the OpenAPI document from the code.
- **SSE (Server-Sent Events):** a simple streaming format over one HTTP response. Each message has an `event:` line (its name) and a `data:` line (here, JSON).
- **Bearer secret:** a value that grants access to whoever presents it, like a ticket. The session id is one.

Constraints:

- **Nothing runs yet.** M0 has no runtime. The contract must be testable without a model, a database or a deployment.
- **One maintainer, two repositories.** The portfolio repository will consume the contract in milestone M3 (ADR 0002, section 11 moved portfolio integration from M2 to M3). Until then the contract may still change. Afterwards it must not break.
- **Public repository, MIT-licensed contract.** `packages/contract` is MIT-licensed so anyone can build a client. Anything placed in it is a public map of the API.
- **Untrusted callers.** Every field is input from the internet. Limits on size and format are part of the contract, not an afterthought.

## Decision

The contract is generated from **pydantic models and FastAPI route declarations** in `apps/api/src/assistant_api/contract/`. It is written to `packages/contract/openapi.json` by one command and committed. Tests fail if the committed file and the code differ. In version 0 every endpoint exists but answers **501 Not Implemented** in the standard error format. The rules below are part of the contract and are checked by tests.

### 1. Source of truth and generation

- **Code first, file committed.** The pydantic models are what the server will validate requests with, so the OpenAPI document is generated from them (`uv run python -m assistant_api.contract export`) instead of being written by hand. The generated `packages/contract/openapi.json` is the **source of truth for clients**, and it is never edited by hand.
- **Deterministic output:** same code, same file, byte for byte (fixed indentation and key order, UTF-8, final line break), so a change to the contract shows up as a readable diff in the PR.
- **Drift test:** a test generates the document in memory and compares it with the committed file. If they differ, it fails and names the command that regenerates the file.
- **Validity test:** the committed file is checked against the OpenAPI specification with `openapi-spec-validator`.
- **Stable operation names:** every endpoint has an explicit `operationId` (`chat`, `getSession`, `endSession`, `getInfo`, `getHealth`, `getVersion`), so code generated from the file later (TypeScript, section 9) has readable names that do not change when a path changes.
- **No documentation pages served.** FastAPI can serve the document and interactive documentation pages (`/openapi.json`, `/docs`, `/redoc`). These are switched off in the application. The document is published as a file in the repository, not by the running server, so the server exposes nothing beyond the listed endpoints.

### 2. Versioning

- The contract's own version is in `info.version`. It starts at **`0.1.0`**. Every PR that changes the contract before M3 raises the middle number (`0.2.0`, …). When the portfolio adopts it in M3, it becomes **`1.0.0`**.
- Paths already carry `/v1`, so clients do not have to change URLs at M3. The `/v1` in a path names the API generation. `info.version` says how mature the contract is.
- **Until M3:** changes may break compatibility. Each one regenerates `openapi.json` in the same PR and updates `docs/contract.md`.
- **From M3:** `/v1` gets only additions (new optional request fields, new response fields, new endpoints, new error codes). A breaking change needs `/v2` and a new ADR (ADR 0001, section 14).
- **Tolerant clients:** clients must ignore response fields and SSE events they do not know, and handle an unknown error `code` by its HTTP status. This is what makes additions safe.

### 3. Endpoints in the public contract

| Operation | Method and path | Success reply |
| --- | --- | --- |
| `chat` | `POST /v1/assistants/{assistant_id}/chat` | `200`, `text/event-stream` (section 6) |
| `getSession` | `GET /v1/assistants/{assistant_id}/session` | `200`, JSON: the conversation so far |
| `endSession` | `POST /v1/assistants/{assistant_id}/session/end` | `204`, no body |
| `getInfo` | `GET /v1/assistants/{assistant_id}/info` | `200`, JSON: public metadata |
| `getHealth` | `GET /health` | `200` if healthy, `503` if not; JSON `{"status": "ok" \| "unavailable"}` |
| `getVersion` | `GET /version` | `200`, JSON (below) |

**Not in the public contract:**

- **`/admin/v1/*`:** the admin API is private, served only on the admin listener (ADR 0001, section 17). Publishing its map in an MIT file would help attackers and no public client needs it. It gets its own private contract in M4.
- **`/metrics`:** an operational endpoint in the Prometheus text format, never routed publicly. It is not part of the client interface.

**Reply bodies** (field names are final for v0. Fields marked *identified only* are left out for unidentified callers. How a caller is identified is settled in M1):

- `getSession`: `assistant_id`, `turns` (a list of `{role: "user" | "assistant", content, sources?}`, oldest first). The session id is **not** echoed back, because the caller already has it.
- `getInfo`: `assistant_id`, `display_name`, `welcome_message`, `locale`, `notice` (`version`, `text`), `retention_days`, `max_message_chars` (lets a client check the length before sending).
- `getHealth`: `status` only in v0. More detail for identified callers can be added later.
- `getVersion`: `contract` (the `info.version` above), plus `build`, `assistant_config_version` and `model` (*identified only*).

**Assistant id** (`{assistant_id}` in the path): 2 to 32 characters, lowercase letters, digits and hyphens, starting with a letter (pattern `^[a-z][a-z0-9-]{1,31}$`). Example: `portfolio`. An unknown id is answered with 404.

### 4. Chat request body

JSON. **Unknown fields are refused** (422), so a typo or an injected field never passes unnoticed.

| Field | Required | Rule |
| --- | --- | --- |
| `session_id` | no | Omitted on the first message. Otherwise the session id format (section 5) |
| `message` | yes | At most **2,000 characters** as received. Control characters other than tab and line breaks are **removed** (below). What remains must contain at least one character that is not a space |
| `locale` | yes | One of a fixed list. **v0: only `en`**. Adding a language later is an addition |
| `notice_ack_version` | no, in the schema | Up to 32 characters: letters, digits, `.`, `_`, `-`. **Required by the server in `standalone` mode on a session's first message**; without it the reply is 403 |

Notes:

- **"Characters"** means Unicode code points, as Python counts them. A browser's `string.length` counts some characters (most emoji) twice, so a client that checks with it is stricter than the server, never looser.
- **Control characters are removed, not refused.** They are invisible, so a visitor who pasted text containing them could neither see nor fix the cause of a refusal. The rules:
  - Removed: every Unicode control character (category `Cc`: U+0000 to U+001F, U+007F, U+0080 to U+009F) except tab (U+0009), line feed (U+000A) and carriage return (U+000D). Line breaks are then written one way: `\r\n` and a lone `\r` become `\n`.
  - The length limit is checked **before** removal, so removal can only shorten a message and never lets more text through.
  - A message that is empty or only spaces **after** removal is refused with 422 (`invalid_request`).
  - The server records and processes the cleaned message. From M1 the trace notes **how many** characters were removed, not which, so probing stays visible to the admin.
  - The schema cannot express "removed", so the field's description in `openapi.json` states it.
  - **Not removed here:** invisible formatting characters (category `Cf`, for example zero-width spaces and right-to-left override marks). They matter for prompt injection but also appear in honest text (emoji sequences, some languages). Whether to remove, flag or refuse them is a guardrail decision for the input guard (`guard_input`) in M1.
- **2,000 is the contract's ceiling, fixed in code by design.** About 380 words of English, or 450-500 tokens: enough for any genuine question, while keeping the worst-case prompt short on a CPU server. It is a named constant published in `openapi.json`, not a setting, and no environment variable changes it. If it came from the environment, the generated file would depend on the machine that exported it, and clients built against the published file could not rely on it. Like the limits of the evaluation packs, it is a safety bound, not a default.
- **The adjustable value is each assistant's own limit.** Its settings file may set a lower one (reported as `max_message_chars` by `getInfo`), changed by editing the file (M1) and later in the admin UI (M4). A lower limit also means a shorter prompt, which on a CPU server shortens the wait for the first word. A message over the assistant's limit gets 422 with code `message_too_long`.
- **Changing the ceiling later:** raising it does not break clients (everything they could send is still accepted); lowering it does, and after M3 needs `/v2`.
- **Rules that depend on the run mode** (`notice_ack_version`, the service key) cannot be expressed in one OpenAPI file, because the same file describes both modes. They are written in the field descriptions and enforced by the server at run time.
- **Request size:** a request body over **32 KiB** is refused with 413 before it is parsed. That is enough for 2,000 characters even in the worst case, where each one (an emoji, for example) is written as two JSON escapes (`\uXXXX\uXXXX`, 12 bytes): 24,000 bytes plus the other fields.

### 5. Headers and the session id

| Header | Direction | Rule |
| --- | --- | --- |
| `Authorization: Bearer <service key>` | client to API | Declared as the security scheme `serviceKey`. Required on every `/v1` request in `portfolio` mode; not used in `standalone` mode |
| `X-Session-Id` | client to API | **Required** on `getSession` and `endSession`. Session id format (below) |
| `X-Client-IP` | portfolio backend to API | Optional in the schema. Believed only with a valid service key from a trusted address. Missing or malformed with a valid key: refused (ADR 0001, section 17). Ignored in `standalone` mode |
| `X-Request-Id` | both ways | Optional on requests. Kept only if it is a UUID written in lowercase (pattern `^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`). Any other value is **replaced, never refused**. **Every** reply carries one |
| `X-Accel-Buffering: no` | API to proxies | On the chat stream, so nginx-based proxies pass each event on at once |
| `Retry-After` | API to client | On 429 and 503 when waiting helps. Same number of seconds as `retry_after` in the body |

**Rules for every request** (added while implementing version 0, after the security review, before this ADR was merged):

- **No query strings.** No endpoint declares a query parameter, and a request with any query string is refused with 422. Otherwise FastAPI would ignore it silently, and a client that put the session id in the URL would never notice while the secret lands in logs.
- **Single-value headers once.** A request with `Authorization`, `X-Session-Id` or `X-Client-IP` sent twice is refused with 422: a proxy that adds `X-Client-IP` instead of replacing it would otherwise let the visitor's own value come first. (`X-Request-Id` sent twice is replaced, not refused, like any malformed request id.)
- **No trailing-slash redirects.** `/health/` gets 404 rather than a redirect, which would be built from the caller's `Host` header and fall outside the error format.

**Session id:**

- Generated by the server from the operating system's secure random source: **256 random bits**, written as **43 URL-safe characters** (letters, digits, `-`, `_`), as Python's `secrets.token_urlsafe(32)` produces.
- Strict pattern: `^[A-Za-z0-9_-]{43}$`. Anything else is refused with 422 before any lookup.
- It is a **bearer secret.** It travels only in the `X-Session-Id` header or the chat body, and **never in a URL**: no path or query parameter of any endpoint may carry it, and a test checks this. URLs end up in proxy logs, browser history and the `Referer` header.
- 256 bits rather than a UUID (122 random bits): longer costs nothing, and the different format means a session id can never be mistaken for a request id in logs.
- A session belongs to one assistant. Presenting it to another assistant gives the same 404 as an unknown id, so the reply does not reveal that the session exists elsewhere.
- **After a session ends** (time limit, idle timeout or `endSession`), every request with its id is answered with 410: the visitor can no longer read it. The record itself is kept for the admin until the retention purge (ADR 0001, sections 7 and 8). A client treats 410 on `endSession` as "already ended".

### 6. The chat stream

The `chat` reply is `text/event-stream`. Each SSE message has `event:` set to one of the names below and `data:` set to one line of JSON. In `openapi.json` this is one schema, `ChatStreamEvent`: a choice between the event types, told apart by the field `event`, each with its own `data` schema. Generated client code then gets one clear type per event.

| `event` | When | `data` |
| --- | --- | --- |
| `session` | First, exactly once | `{"session_id"}` (new or existing) |
| `token` | Repeatedly | `{"text"}`: the next piece of the answer |
| `sources` | At most once, after the answer, if documents were used | `{"sources": [{"title", "url"}]}`. `title` up to 200 characters; `url` must start with `https://` and contain no spaces, control characters, quotes, angle brackets, backslash, caret, backtick or braces, up to 2,048 characters; at most 10 sources |
| `done` | Last, on success | `{"input_tokens", "output_tokens", "first_token_ms", "total_ms"}` |
| `error` | Last, instead of `done`, on failure | The error format of section 7 |

- **Errors before the stream starts** (a bad request, a missing key, a limit reached) are ordinary HTTP error replies with a JSON body. Only failures **after** the `200` was sent arrive as an `error` event.
- **Keep-alive:** while the model is still reading the prompt, the server sends SSE comment lines (starting with `:`) at a regular interval, so proxies do not cut the connection. The interval is set in M1. Clients ignore comments.
- **No resuming:** events carry no `id:` and the server does not support `Last-Event-ID`. After a dropped stream, the client reloads the conversation with `getSession`.
- **Closing the stream stops the generation** and frees the CPU.
- **Clients read the stream with `fetch`,** not the browser's `EventSource`, which cannot send a POST body or custom headers.

### 7. Errors

Every error reply, and the `error` stream event, has the same JSON shape:

| Field | Type | Meaning |
| --- | --- | --- |
| `code` | string | Machine-readable reason (list below) |
| `message` | string | A short readable sentence. **Never** internal details, stack traces, or the caller's own input echoed back. For a badly formed request it may name the field, never its value |
| `request_id` | string | The request's `X-Request-Id` |
| `retry_after` | integer or absent | Seconds to wait before retrying, when waiting helps |

| Status | `code` values |
| --- | --- |
| 401 | `unauthorized` (missing or wrong service key) |
| 403 | `notice_not_accepted` |
| 404 | `assistant_not_found`, `session_not_found`, `not_found` (no endpoint at this address) |
| 405 | `method_not_allowed` (the endpoint exists, but not with this method; the `Allow` header lists the right one) |
| 409 | `session_already_active` (this visitor already has an active session) |
| 410 | `session_ended` |
| 413 | `request_too_large` |
| 422 | `invalid_request`, `message_too_long` |
| 429 | `rate_limited`, `busy` |
| 500 | `internal_error` |
| 501 | `not_implemented` (version 0 only) |
| 503 | `capacity_reached`, `assistant_disabled`, `unavailable` |

- FastAPI's own validation reply (`{"detail": [...]}`, which echoes the rejected input) is replaced by this format.
- `not_found` and `method_not_allowed` come from the router itself, before any endpoint runs, and are answered in the same format with the same `X-Request-Id`. They were added while implementing version 0, before this ADR was merged.
- `code` is a string with documented values, **not** a closed list in the schema, so adding a code after M3 is an addition and not a break. Clients that meet an unknown code fall back on the HTTP status.

### 8. Version 0 answers 501 everywhere

The v0 application declares every endpoint with its real parameters and reply schemas, so `openapi.json` is complete. Each one answers **501** with code `not_implemented`, a `request_id` and the `X-Request-Id` header. That includes `/health` and `/version`: a health check that said "ok" would suggest something works when nothing does. Request validation (the rules of sections 4 and 5) runs first, so a badly formed request already gets 422. That way the validation rules are tested now, before M1 adds behaviour. The application is not deployed, and no server program (such as uvicorn) is added in this PR.

### 9. TypeScript types: deferred to M3

`packages/contract` will hold TypeScript types generated from `openapi.json`, but not before M3.

- **For deferring:** no Node.js toolchain exists in the repository yet (a second package manager, a lock file and CI steps would arrive before any JavaScript does). Nothing uses the types before the widget and the portfolio integration in M3. The contract may still change until then. The types can be regenerated from `openapi.json` at any time, so nothing is lost.
- **Against deferring:** no drift check for TypeScript clients until M3. A portfolio session cannot import ready-made types if it starts early. Awkward generated shapes would show up late. This is reduced by the explicit event schema in section 6 and the explicit operation names in section 1.

### 10. How the contract is verified

The contract is checked in layers. Each layer arrives with the milestone that first makes it possible. Version 0 has no running server, so only the first layer exists in this PR. The others are requirements for the milestones named. Every layer uses the deterministic fake model, except the measurements with real models. None needs the internet.

| Layer | What it proves | Runs where | From |
| --- | --- | --- | --- |
| **Contract conformance** | The committed file matches the code and is valid OpenAPI. Every rule of sections 4, 5 and 7 is enforced (a passing and a failing case each). Every reply uses the error format and carries `X-Request-Id`. No path or query parameter can carry a session id | In-process test client, in CI | M0 (this PR) |
| **Client conformance** | Real replies and stream events match the schemas in `openapi.json`, in the order section 6 gives; unknown fields and events are ignored by the client | Python test client in CI (M1); TypeScript client in the widget and portfolio repositories (M3) | M1, M3 |
| **Through a real proxy** | With the server and an nginx-based proxy in containers: events are passed on at once (not held back), keep-alive comments get through before the first token, closing the stream stops the generation, forwarded addresses are believed only from the proxy, the public route serves only `/v1/*`, `/health` and `/version` | Development containers, tests marked `integration` | M1 |
| **In a browser** | Reading the stream with `fetch`, the headers a browser sends, where the session id is stored, safe display of hostile model output. M1: a **test page for development only** (plain HTML and JavaScript, served by the development proxy, never part of the production image). M3: the widget's own test page and automated browser tests | Development containers | M1, M3 |
| **Performance** | With the fake model: the server's own cost (time to the first event, time between events, 2-3 conversations at once), so a later slowdown is visible. With real models: time to the first word and words per second on the server (ADR 0001, section 9) | Development computer (fake model); the server (real models, by hand) | M1 baseline, M0b and M6 with real models |
| **Security** | A refusal test for every rule from this PR on: oversized, malformed, unknown fields, a session id in a URL, a forged request id; control characters removed, and a message that is empty after removal refused. From M1: missing or wrong service key, `X-Client-IP` from an untrusted sender, limits, ended sessions. Misuse tests at every milestone's security verification. An automatic attack scanner against the development stack is to be proposed in the M1 plan | CI, and the milestone security verification | M0 (this PR), extended each milestone |

Trying and measuring guardrails is not done through the public chat page. That happens privately in the admin playground (M4) and the evaluations in the admin UI (M5), following ADR 0002.

### 11. Security summary

**Scope.** Version 0 consists of data descriptions and a skeleton application whose endpoints all answer 501. It is not deployed and has no server program, database, model or secrets, so it adds no attack surface in production. Its security value is in the rules it fixes for all later code.

**Enforced and tested from version 0:**

- **Input bounds:** the message length limit, checked before control characters are removed. Strict formats for the assistant id, session id, request id, notice version and locale. Unknown fields refused.
- **Session id:** a strict format (43 URL-safe characters), accepted only in a header or the request body. A test proves that no declared path or query parameter can carry it, and any query string is refused, so a session id put in a URL by mistake fails at once instead of landing in logs.
- **Single-value headers:** `Authorization`, `X-Session-Id` and `X-Client-IP` sent twice are refused, so no component can read a different value from the one the server checked.
- **No redirects:** a path with a trailing slash gets 404, not a redirect built from the caller's `Host` header.
- **Request id:** anything but a strict UUID is replaced, so the header cannot inject text into logs.
- **Errors:** one format everywhere. No internal details, and never the caller's own input echoed back (FastAPI's default validation reply, which echoes it, is replaced).
- **Less exposure:** the server serves no documentation pages. The admin API and `/metrics` are left out of the public file. Source links in the stream must use `https`.

**Decided here, enforced in later milestones:**

| Milestone | Control |
| --- | --- |
| M1 | Session ids generated from 256 random bits of the operating system; a session presented to another assistant gets the same 404 as an unknown one; an ended session gets 410; service key (fails closed, compared in constant time); trust in `X-Client-IP` only with a valid key from a trusted sender; the 32 KiB body limit; visitor limits and the kill switch; recording-notice acceptance; closing the stream stops the generation; the proxy and security tests of section 10 |
| M3 | Safe display of model output in the widget (ADR 0001, section 17) |
| M4 | A separate, private contract for the admin API |
| M5 | Guardrails measured in the admin UI |

**Outside the contract, by design:**

- Hostile content inside a valid message (prompt injection): handled by the input guard and the rule that user text, documents and model output are data, never instructions (ADR 0001, section 17).
- Abuse by volume: handled by the visitor limits (ADR 0001, section 5).
- Encryption in transit: handled by the reverse proxy's HTTPS.

**Accepted risks:**

- `openapi.json` is a public map of the public API. Those endpoints can be discovered anyway, and the private parts are not in it.
- Whoever holds a session id can read that conversation until it ends. This is inherent to a bearer secret. It is reduced by the header-only rule, by 410 after the end, and by the widget's display rules against injected scripts.
- The contract may still change until M3. Each change regenerates the file and is reviewed in its PR.

**Supply chain:** the new libraries are verified on PyPI before they are added, pinned in the lock file and checked with pip-audit. The existing CI scans (secrets, dependencies, source code, files) cover them.

**Review:** this PR gets the read-only security review. The M0a security verification, in a session that did not write the code, covers the whole milestone.

## Alternatives considered

| Option | Why it was not chosen |
| --- | --- |
| Write the OpenAPI file by hand (design first) | Two descriptions of the same thing (the file and the validation code) that can drift. Code-first with a drift test keeps one source and still shows every change as a diff of the committed file |
| Generate the file in CI only, without committing it | Clients in other repositories need a fixed file to pin and review. A committed file also makes contract changes visible in PRs |
| Serve the document from the running server (`/openapi.json`, `/docs`) | Exposes extra endpoints on a public host for no client benefit. The file in the repository is enough |
| Session id in a cookie | Needs cross-site cookie rules and CSRF protection (protection against other sites sending requests in the visitor's name), and does not suit the portfolio backend proxying requests. A header is explicit |
| Session id in the URL | URLs end up in logs, browser history and `Referer` headers (ADR 0001, section 6) |
| UUID as the session id | 122 random bits is acceptable, but 256 bits costs nothing, and a distinct format keeps session ids and request ids apart |
| Refuse messages containing control characters | Stricter and simpler, but punishes honest visitors for characters they cannot see. Removal with the limit checked first gives the same protection |
| Free-form `locale` (any language tag) | Accepts values the assistant cannot honour. A fixed list fails clearly and can grow by addition |
| Closed list of error codes in the schema | Every new code would be a breaking change for strict clients after M3 |
| Include the admin API in the same file | Publishes the private surface in an MIT file that anyone can read. It gets its own private contract in M4 |
| WebSockets instead of SSE | Decided in ADR 0001, section 14: SSE is one-directional, passes through ordinary HTTP proxies, and is enough for streaming an answer |
| Generate TypeScript types now | See section 9 |

## Consequences

- **Positive:**
  - The server, the widget and the portfolio backend can all be tested against one committed file. Changes show up as diffs and fail tests until the file is regenerated.
  - Size and format limits are fixed at the edge, before any model or database is involved, and are tested from v0.
  - The session id rules (header only, strict format, 410 after the end) are checked by tests, not only written down.
- **Negative:**
  - The OpenAPI document depends on how FastAPI writes it. A FastAPI upgrade can change the file without any change in the contract; the drift test catches it, and the file is regenerated in the upgrade PR.
  - OpenAPI cannot describe SSE natively. The event schema in section 6 is a convention that generated clients have to follow by hand when they read the stream.
  - Mode-dependent rules live in descriptions and server code, not in the schema.
  - The server works on a slightly different message from the one sent when control characters are removed. This is accepted for invisible characters, and the trace notes it.
  - New dependencies: `fastapi` (brings `pydantic` and `starlette`) at run time, and `httpx2` (the HTTP client Starlette's test client uses) and `openapi-spec-validator` for tests. Each one is verified and justified in the PR that adds it.
- **Follow-up:**
  - M1: implement the endpoints behind this contract; decide how a caller is identified for `/version` details; set the keep-alive interval; enforce the 32 KiB body limit in the server; add the client-conformance, proxy, browser test page, performance baseline and service-key tests of section 10; propose an automatic attack scanner; record the count of removed control characters in the trace; decide how the input guard treats invisible formatting characters.
  - M3: generate the TypeScript types, add the contract test in the portfolio repository, add the widget's browser tests, and set `info.version` to `1.0.0`.
  - M4: a separate, private contract for `/admin/v1/*`.
  - Revisit if a client needs to resume streams, or a second language is added (both are additions).
