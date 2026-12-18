# ADR 0001: Foundational decisions

- **Status:** Accepted
- **Date:** 2026-12-18
- **Deciders:** repository owner
- **Related:** [vision](../vision.md), [architecture](../architecture.md), [contract outline](../contract.md), [concepts](../concepts.md)

This ADR records, in one place, the decisions taken before any code was written, with their reasons. Each later architectural choice gets its own ADR. To change one of the decisions below, write a new ADR that supersedes the relevant section.

## Context

The portfolio website's chat assistant depended on a hosted vendor service that is no longer available. Rather than a one-off replacement, the owner wants a **self-hosted assistant platform**: assistants defined by configuration, swappable small language models, answers grounded in the owner's documents (RAG), guardrails, a record of every session, monitoring, and an admin UI. The portfolio is its first client, not its definition.

Constraints that shape every decision:

- **Hardware:** production is a small, CPU-only virtual server shared with other services. Models must be small (about 2-3 billion parameters), and memory is tight. Development happens on a more capable computer, so speed measured there says nothing about production.
- **People:** one maintainer, who is also the only admin.
- **Privacy:** conversations and client IP addresses are personal data under Swiss (nDSG) and EU (GDPR) law.
- **Exposure:** the assistant will be reachable from the internet, and each request costs scarce CPU time, which makes it a target for abuse.
- **Publication:** the repository is written as if public: no server details or unfixed weaknesses in tracked files.

## Decisions

Each section gives the decision, the main alternatives, and the consequences.

### 1. Product scope and name

**Decision.** The repository `agentic-ai-assistant` holds a platform that can run several assistants. The portfolio's assistant (id `portfolio`) is the first. No generic plugin system or abstraction is built before a second assistant needs it.

- *Alternatives:* a portfolio-only bot inside the portfolio repository (fast, but couples two products and cannot be reused); adopting a complete hosted or self-hosted assistant builder (see section 11).
- *Consequences:* two repositories to maintain, joined by a versioned contract (section 14). A second assistant (milestone M6) proves the platform is generic.

### 2. Language

**Decision.** English first. Multilingual support comes later as a new assistant version.

- *Alternatives:* English, French and German from the start.
- *Consequences:* model and embedding choices are judged on English quality; prompts, refusal texts and test questions are English. Before adding a language, the embedding model's language coverage must be checked.

### 3. Administration

**Decision.** Exactly one admin, who logs in with a password (hashed with Argon2) and a one-time code (TOTP). No roles or user management. Authentication sits behind a small interface so it can be replaced later.

- *Alternatives:* multi-user with roles (RBAC); single sign-on (OIDC) from the start.
- *Consequences:* no user tables or invitation flows. The audit log still records what changed and when. Moving to OIDC or several users later is a contained change.

### 4. Run modes

**Decision.** One image, two modes, set by the environment variable `APP_MODE` and changed only by a restart:

- `portfolio`: only the portfolio backend may call the API, with a service key.
- `standalone`: a public chat page with strict visitor limits.

The admin UI is never served on the public hostname, in either mode.

- *Alternatives:* two separate applications; a mode switch in the admin UI.
- *Consequences:* the mode changes what is exposed to the internet, so switching it is deliberately slow (a redeploy) and never a click. The AI pipeline, recording and guardrails are identical in both modes.

### 5. Visitor limits

**Decision.** Defaults for the standalone mode:

| Limit | Default |
| --- | --- |
| Messages per session per minute | 10 |
| Active sessions, all visitors together | 3 |
| Active sessions per client IP | 1 |
| Session length, counted from the first message | 15 minutes (does not extend with activity) |
| Idle time before a session ends | 60 seconds (a generation in progress is not idle) |

Defaults come from the environment. From the admin UI (milestone M4) the admin can change them live within validated bounds; a value stored in the database then overrides the environment, and every change is written to the audit log.

The limits are enforced inside the assistant, not only at the reverse proxy, **in both modes**. In `portfolio` mode they are keyed on the trusted `X-Client-IP`, with defaults set in the M1 plan, and the portfolio backend adds its own limits.

Ending a session and starting a new one must not reset the limits. Starting new sessions is therefore also limited per client address (a rate and a cooldown after a session ends; defaults set in the M1 plan). For every per-address limit, IPv6 addresses are grouped by their /64 prefix, because one person usually controls a whole /64.

- *Alternatives:* limits only at the reverse proxy (behaviour would depend on where it is deployed); message limits per IP instead of per session (per-session counting plus the limits on sessions per address gives the same protection without counting twice).
- *Consequences:* visitors behind a shared IP address (office, university, mobile carrier) share one slot. This is acceptable for a small public page and can be changed.

### 6. Conversation persistence

**Decision.** The server owns the history. The browser keeps only an opaque `session_id`: in `localStorage` in standalone mode (shared by the browser's tabs, so a second tab resumes rather than being refused), in `sessionStorage` when embedded. The prompt includes only a window of the last N turns.

- *Alternatives:* the browser sends the whole history (larger requests, and a client could forge earlier "assistant" turns); no persistence (a reload loses the conversation).
- *Consequences:* the session id is a bearer secret: whoever holds it can read the conversation. It is generated server-side from a secure random source, sent in a request header, and never placed in a URL. It is not bound to an IP address, because mobile clients change address.

### 7. Recording

**Decision.** Every session is recorded, append-only. The record covers messages, the exact prompts sent to the model, step-by-step traces, guardrail decisions and the client IP, with how the IP was determined.

- *Alternatives:* sampling; storing no IP; logs only.
- *Consequences:* records serve security defence, traceability and debugging: a production problem can be replayed locally. Records are personal data (section 17), so a visible recording notice, a retention limit and deletion on request are required features. The runtime database account cannot change or delete records (section 10).

### 8. Retention

**Decision.** Records are kept for `RECORD_RETENTION_DAYS` days, **30 by default**. A daily purge deletes whole sessions (IP and transcript together). Anonymous aggregate metrics, without IP or text, may be kept longer.

- *Alternatives:* separate retention periods for IPs and transcripts; pseudonymised IPs kept longer. The design allows both later.
- *Consequences:* backups must not keep records longer than the retention period, or the privacy promise is broken. The notice tells visitors the period.

### 9. Latency budget

**Decision.**

| Measure | Target |
| --- | --- |
| Time to first token (TTFT), 95th percentile | 5 s or less |
| Writing speed | at least 8-10 tokens per second |
| Total answer time | no limit while tokens keep arriving |
| Stall timeout (no new token) | 20 s by default |
| Timeout before the first token | 30 s by default |

The `max_tokens` answer cap stays, to protect the CPU. When overloaded, the API answers `429` (busy) instead of letting waiting times grow.

- *Alternatives:* a total time limit per answer (would cut off legitimate long answers on a slow CPU).
- *Consequences:* the model is chosen by measuring against these targets on the production server (milestone M0b). The measurement also gives the longest prompt that still meets them, which limits how much history and document text a prompt can carry.

### 10. Storage

**Decision.**

- **Database:** PostgreSQL in a **dedicated container** used only by the assistant.
- **Network:** a private network shared only with the API, and no port published on the production host.
- **Accounts:**
  - a superuser for setup, used by hand only;
  - an owner account for schema migrations;
  - a runtime account that can add and read records but not rewrite them.
- **Code:** SQLAlchemy 2, with Alembic for migrations. Document vectors are stored in Qdrant.

| Option | Why it was not chosen |
| --- | --- |
| A separate database on the portfolio's existing database server | Shares that server's accounts, resources, upgrades and outages; a flaw in one application would be closer to the other's data |
| SQLite file | Whoever can open the file can change any record, so append-only cannot be enforced by permissions; one writer at a time. It stays the fallback if memory proves too tight (it is mainly a connection-string change) |
| pgvector instead of Qdrant | Would add a second way to do the same job; Qdrant is available in the target environment |

- *Consequences:* one more service to run, with an estimated 50-200 MB of memory (to be measured). Deleting records (the retention purge, and deletion on request from the admin API) uses its own narrowly scoped database role, defined in milestone M1 and never used by the chat request path. Staging gets its own database container.

### 11. Orchestration

**Decision.** Each assistant runs a **deterministic LangGraph graph**: `guard_input → route → retrieve → generate → guard_output`. LangChain is used only for adapters (model, vector store). The rest of the code depends on thin interfaces: `LLMProvider`, `Retriever`, `Guard`, `Tracer`.

| Option | Why it was not chosen |
| --- | --- |
| A free agent that chooses its own tools (ReAct-style) | Models of 2-3B parameters are unreliable at choosing and formatting tool calls |
| LlamaIndex or Haystack | RAG-centred, fewer workflow features for branching guardrails |
| Pydantic AI or plain Python | Simplest, but would rebuild state handling, branching and checkpointing |
| Visual builders (Langflow, Flowise) | Evaluated separately in a later ADR, with evidence |

- *Consequences:* each step can be tested alone with a fake model. The thin interfaces limit lock-in to the framework. Agent-like behaviour can be added later where it is proven to work.

### 12. Model access

**Decision.** The assistant talks to Ollama through its **OpenAI-compatible API**. The model name and its parameters are configuration, not code.

- *Alternatives:* Ollama's native API (more features, but ties the code to one runtime); a cloud model (cost, and conversations would leave the server).
- *Consequences:* swapping to another runtime or provider is a configuration change. The context window cannot be set per request through this API, so each model gets a small Ollama settings file (Modelfile). Ollama is shared with other services, so its memory and loading settings are chosen deliberately.

### 13. Tools available to public assistants

**Decision.** Public assistants have **no tools with side effects**: no sending email, writing to databases or running code.

- *Alternatives:* limited tools with confirmation steps.
- *Consequences:* a successful prompt injection can make the model say something wrong, but cannot make it act. This removes most of the "excessive agency" risk.

### 14. Integration with the portfolio and other clients

**Decision.**

- A **versioned HTTP contract**, described in OpenAPI, with answers streamed as Server-Sent Events (SSE).
- The portfolio's backend acts as a **BFF proxy**: it passes chat requests on and forwards the client IP. In `portfolio` mode its requests carry a **service key**.
- The chat interface is a framework-agnostic **Web Component**, `<assistant-chat>`, with a thin React wrapper.
- Contract version 0 may still change until the portfolio adopts it (milestone M2). After that, `/v1` only gets additions, and breaking changes need `/v2` and an ADR.

| Option | Why it was not chosen |
| --- | --- |
| Shared code between the repositories | Couples release cycles; a contract is smaller and testable |
| Browser calls the assistant directly | Needs cross-origin rules and a key in the browser; rate limits and IP trust would depend on proxy configuration |
| An iframe | Harder to style and size; poorer accessibility |
| Adopting an existing agent-UI protocol now | Its integrations were not mature when checked; event names are kept similar to ease a later move |

- *Consequences:* contract tests in both repositories fail on drift. Contract changes follow this order: assistant (backward-compatible), deploy, client adopts, old path removed.

### 15. Observability

**Decision.**

- Structured JSON logs with a request id, and traces stored in the database.
- A `/metrics` endpoint, with instrumentation through OpenTelemetry.
- Phoenix (a trace viewer) is optional.
- **No self-hosted Langfuse.**

- *Alternatives:* self-hosted Langfuse, whose recommended production setup needs several services and more CPU and memory than the server can spare.
- *Consequences:* the basics cost almost no memory. The admin UI shows traces from the database. Logs carry no secrets or personal data beyond what the recording itself holds.

### 16. Development and deployment

**Decision.**

- Code is developed on a laptop or desktop, against a fake model for tests. A `compose.vps-like.yml` file mimics the server's CPU and memory limits.
- CI builds the image and pushes it to a registry, and the server pulls it. **Images are never built on the server.**
- A staging stack on the server comes before production.

- *Alternatives:* building on the server (uses its scarce CPU and memory, and makes builds unreproducible).
- *Consequences:* the same image runs in staging and production. Rollback means redeploying the previous image tag. Database migrations must stay backward-compatible so rollback works.

### 17. Security and privacy baseline

**Decision.** These rules apply to every change:

- **Admin access:** the admin UI and API live on a separate private hostname, behind a network restriction (proxy access list or VPN) and the admin login.
  - The API refuses admin routes unless the request arrives through the admin listener (its own port, routed only from the private hostname). The public route forwards only `/v1/*`, `/health` and `/version`.
  - The service key never grants admin access.
  - Login attempts are throttled, and each one-time code works only once.
  - Secrets are write-only in the UI.
  - `/metrics` is never routed publicly, and `/version` gives details only to identified callers.
- **Forwarded addresses:** forwarded-address headers are believed only from known proxy addresses. The resolved IP, its source and the forwarding chain are recorded, and `X-Request-Id` is propagated.
- **Portfolio-mode trust:** the visitor address sent by the portfolio backend (`X-Client-IP`) is believed only with a valid service key, compared in constant time, from a trusted address. If the key is valid but the address is missing or malformed, the request is refused (fail closed). In `standalone` mode the header is ignored.
- **Request ids:** a client-supplied `X-Request-Id` is accepted only if it matches a strict format; otherwise a new one is generated, so it cannot inject text into logs.
- **Untrusted content:** user input, retrieved documents and model output are data, never instructions. Output is shown as sanitized text or Markdown only: links must use `https` and open with `rel="noopener noreferrer"`, and images from model output are never loaded (a remote image can send data away without a click).
- **Security checklist:** the OWASP Top 10 for LLM Applications guides design and review.
- **Secrets and images:** secrets come only from the environment or Docker secrets. Production images run as non-root with a read-only file system; debug tooling lives only in separately named debug images.
- **Personal data:** a recording notice is shown, and acknowledged in standalone mode before the first message. Retention is honoured, admin access is audited, and records can be deleted by session or by IP. Audit log entries contain no visitor IPs or message content, so a deletion is not undone by the audit log.
- **Before any public exposure:** rate limits, the active-session cap, a kill switch and the notice exist and work.
- **Public-repository standard:** tracked files hold no server details and no description of unfixed weaknesses.
- **Reviews:** every PR gets a security review, and every milestone ends with a security verification run by a session that did not write the code. A milestone is not done until it passes.

- *Consequences:* some features (notice, retention, deletion, audit log) are mandatory rather than optional. Until the admin UI exists (M4), limits, the kill switch and basic guardrails must work from code and settings alone.

### 18. Stack and layout

**Decision.**

- **API:** Python 3.12, uv, FastAPI, LangGraph, pydantic-settings, SQLAlchemy 2, Alembic, pytest, ruff, mypy.
- **Admin UI:** React, Vite, TypeScript, Tailwind and shadcn/ui, with pnpm (the same stack as the portfolio).
- **Layout:** one repository with `apps/api`, `apps/admin`, `packages/widget`, `packages/contract`, `evals/` and `deploy/`. The Python parts form one uv workspace with a single lock file.
- **Assistant definitions:** validated configuration files first. The admin UI later reads and writes the same schema.

- *Alternatives:* TypeScript for the API (LLM orchestration, vector-store and tracing libraries are most mature in Python); building the admin UI before the data model settles.
- *Consequences:* two languages in one repository, joined by the OpenAPI contract and generated types.

## Earlier planning points superseded by this ADR

Planning notes written before this ADR (kept outside the repository) said otherwise on these points. This ADR wins:

| Earlier note | Now |
| --- | --- |
| A separate database on another application's PostgreSQL server | A dedicated PostgreSQL container (section 10) |
| A fixed database port opened for the container | No port published on the production host; private network only (section 10) |
| Standalone limit of 2 messages per minute per session | 10 per minute (section 5) |
| Retention example of 90 days | 30 days by default (section 8) |
| Session history read with `GET /v1/assistants/{id}/sessions/{session_id}` | `GET /v1/assistants/{id}/session` with the id in the `X-Session-Id` header (section 6) |
| `sessionStorage` everywhere | `localStorage` in standalone mode, `sessionStorage` when embedded (section 6) |
| Contract v0 "frozen" at the end of M0 | Version 0 may change until the portfolio adopts it in M2 (section 14) |
| No authentication between the portfolio backend and the assistant | Service key required in `portfolio` mode (section 14) |
| No way for a visitor to end a session | `POST /v1/assistants/{id}/session/end` frees the slot; the record is kept |
| Notice acknowledgement shown but not checked by the server | `notice_ack_version` in the chat request lets the server enforce it |
| Settings example named `.env.sample` | `.env.example` |
| Planning notes as the source of decisions | This ADR and its successors are the authoritative history |

## Consequences

- Reviewers can trace every major design choice to a reason without access to private notes.
- Several points still depend on measurements: model choice, prompt length limit, database memory use. Each gets its own ADR when measured.
- Follow-up ADRs planned for milestone M0: the contract (0002), the assistant configuration file (0003), visual builders (0004), and the model choice after measurements on the server (0005).
