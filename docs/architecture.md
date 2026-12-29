# Architecture

The parts of the platform, how requests flow between them, and where the trust boundaries are. This describes the **target**: parts are built milestone by milestone ([roadmap](roadmap.md)). Reasons for each choice are in [ADR 0001](adr/0001-foundational-decisions.md).

## Overview

```mermaid
flowchart LR
    subgraph Internet
        V["Visitor's browser<br/>assistant-chat widget"]
        A["Admin's browser"]
    end

    subgraph Server["Production server (CPU only, shared)"]
        RP["Reverse proxy<br/>HTTPS, routing"]

        subgraph Portfolio["Portfolio (separate repository)"]
            PF["Frontend"]
            PB["Backend (BFF)<br/>rate limit, client IP, service key"]
        end

        subgraph Assistant["This repository"]
            API["Assistant API<br/>chat API (SSE) + admin API"]
            ADM["Admin UI"]
        end

        DB[("PostgreSQL<br/>assistant only")]
        Q[("Qdrant<br/>document vectors")]
        O["Ollama<br/>model runtime"]
    end

    V -->|"portfolio mode"| RP --> PF
    RP -->|"/api/..."| PB -->|"/v1 + service key"| API
    V -.->|"standalone mode: public chat page"| RP -.-> API
    A -->|"private hostname, access list or VPN"| RP --> ADM -->|"/admin/v1"| API
    API --> O
    API --> Q
    API -->|"private network"| DB
```

**Two run modes** (set by `APP_MODE`, restart to change):

- `portfolio`: browsers never reach the assistant directly. The portfolio backend calls it with a service key and forwards the visitor's address.
- `standalone`: the assistant also serves a public chat page through the reverse proxy, with strict visitor limits.

The admin UI is on a separate private hostname in both modes. The API serves admin routes only on its admin listener, which only the private hostname routes to; the public route forwards only `/v1/*`, `/health` and `/version`.

Step by step, with the headers each hop adds or checks and the stream events: [how a conversation travels](contract.md#how-a-conversation-travels), in each mode.

## Components

| Component | Folder | Role | Must not |
| --- | --- | --- | --- |
| Assistant API | `apps/api` | Chat API (streamed answers), admin API, session recording, limits, guardrails | Expose the admin API publicly; trust forwarded headers from unknown senders |
| Admin UI | `apps/admin` | Single-admin screens: assistants, limits, sessions and traces, playground, evaluations | Be reachable without network restriction and login |
| Chat widget | `packages/widget` | `<assistant-chat>` Web Component plus a thin React wrapper | Render model output as raw HTML; follow non-`https` links; load images from model output; keep anything but the session id in the browser; need `'unsafe-inline'` styles |
| Contract | `packages/contract` | `openapi.json` ([ADR 0003](adr/0003-api-contract-v0.md)) and `assistant.schema.json` ([ADR 0004](adr/0004-assistant-settings-file.md)), generated from the API code; generated TypeScript types from M3 | Drift from the API code (tests fail if it does); describe the admin API or `/metrics`; hold any assistant's values |
| Assistant settings | `assistants/` | One validated YAML file per assistant: texts, instructions, model profiles, limits ([ADR 0004](adr/0004-assistant-settings-file.md)). The real files are a private repository cloned into `assistants/private/`; only `example.yaml` is public | Be committed to this repository (ignored and refused by the hooks); contain secrets; be baked into the container image |
| Evaluations | `evals/` | Benchmark tool, evaluation packs, review and approval tool, runners ([ADR 0002](adr/0002-evaluation-strategy.md)) | Contain non-public facts (private packs live elsewhere); let unapproved data reach a model |
| Deployment | `deploy/` | Dockerfiles, compose files for development, VPS-like limits and debugging | Contain secrets or real server details |
| PostgreSQL | (container) | Sessions, messages, traces, settings, audit log | Publish a port on the production host; be reachable from other services; let the chat request path delete records |
| Qdrant | (target environment) | Vector search over document passages | Hold non-public documents |
| Ollama | (target environment) | Runs the language and embedding models | Be reachable from the internet |

## Inside one chat request

```mermaid
flowchart LR
    IN(["message"]) --> GI["guard_input<br/>length, rate, injection heuristics"]
    GI -->|"blocked"| REF["refusal text"]
    GI --> RT{"route<br/>in scope?"}
    RT -->|"no"| REF
    RT -->|"yes"| RET["retrieve<br/>top passages above threshold"]
    RET -->|"nothing relevant"| IDK["'I don't know' text"]
    RET --> GEN["generate<br/>grounded prompt, streamed"]
    GEN --> GO["guard_output<br/>clean output, length cap"]
    REF --> GO
    IDK --> GO
    GO --> OUT(["SSE events to client"])
```

Each box is a LangGraph node that can be tested alone with a fake model. The steps are fixed by the assistant's configuration; the model never chooses its own tools. A chat-only assistant skips `retrieve`.

Every request is recorded: the message, the exact prompt sent, each node's decision, timings, token counts and the answer.

## Trust boundaries

| Boundary | What crosses it | Protection |
| --- | --- | --- |
| Internet → reverse proxy | Visitor and admin requests | HTTPS; admin hostname restricted by access list or VPN |
| Portfolio backend → assistant | Chat requests with the visitor's address | Service key (compared in constant time), accepted only from a trusted address; `X-Client-IP` believed only then |
| Reverse proxy → assistant (standalone) | Public chat requests | Forwarded headers believed only from the proxy's address; visitor limits; recording notice acknowledged before the first message |
| Admin UI → admin API | Configuration and data access | Separate admin listener; password and one-time code login with throttled attempts and single-use codes; short sessions; CSRF protection; audit log |
| Assistant → model | Prompts | User text, retrieved documents and model output are treated as data, never instructions |
| Assistant → database | Records | Private network; runtime account can add and read, not rewrite; a separate role deletes (retention purge, deletion on request) |

## Networks

- A **shared proxy network**, which the reverse proxy and the services it routes to join. Its name comes from an environment variable, never from tracked files.
- A **private network** shared only by the assistant API and its database.

## Data kept

| Data | Where | How long |
| --- | --- | --- |
| Sessions, messages, prompts, traces, guard decisions, client IP | PostgreSQL | `RECORD_RETENTION_DAYS` (30 by default), then purged |
| Anonymous aggregate metrics | PostgreSQL / metrics | May be kept longer; no IP, no text |
| Settings changed in the admin UI, audit log (no visitor IPs or message content) | PostgreSQL | Kept |
| Document passages and their embeddings | Qdrant | Until re-indexed |
| In the browser | The opaque session id only | `localStorage` (standalone) or `sessionStorage` (embedded) |
