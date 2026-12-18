# Roadmap

Milestones are thin vertical slices: each one works end to end and is deployed internally on the server before anything is made public. **Every milestone ends with a security verification** (see [CONTRIBUTING.md](../CONTRIBUTING.md#security-rules)); it is not done until that passes.

Last updated: 2026-12-18.

## Milestones

| Milestone | What you get at the end | Status |
| --- | --- | --- |
| **M0a** | Repository setup, documentation, CI, benchmark tool, golden-set draft, contract v0, assistant settings file, visual-builder evaluation, security verification | **In progress** |
| **M0b** | Models measured on the production server; model chosen (ADR 0005) | Waiting for server access |
| M1 | Runtime core: FastAPI + LangGraph, assistant defined in YAML, streamed answers, session recording to PostgreSQL, run modes and visitor limits, fake-model tests, container image | Planned |
| M2 | Portfolio integration: widget, backend proxy, feature flag; the new assistant replaces the old chat | Planned |
| M3 | Answers from documents (RAG): ingestion, Qdrant, thresholds, golden-set evaluation | Planned |
| M4 | Admin API and UI, first version: login, assistants and versions, playground, sessions and traces, access and limits panel | Planned |
| M5 | Guardrails and evaluations in the admin UI, optional trace viewer, model profiles | Planned |
| M6 | Hardening: load test, backups, runbooks, a second assistant, optional OpenAI-compatible interface | Planned |

M1 can be built against a fake model before M0b, but is not ready to deploy until the model is chosen.

## M0a progress

| PR | Topic | Status |
| --- | --- | --- |
| 1 | Protect the repository: ignore rules, git hooks, contributing rules | Merged |
| 2 | Documentation and ADR 0001 | In review |
| 3 | Empty applications | Planned |
| 4 | Automatic checks on GitHub (CI) | Planned |
| 5 | Benchmark tool | Planned |
| 6 | Golden-set draft | Planned |
| 7 | Contract v0 (ADR 0002) | Planned |
| 8 | Assistant settings file (ADR 0003) | Planned |
| 9 | Visual builders evaluated (ADR 0004) | Planned |
| 10 | Security verification of M0a | Planned |
| 11 | Model choice (ADR 0005, M0b) | Waiting for server access |

## Before anything is public

These must exist and work before the assistant is reachable from the internet:

- [ ] Visitor rate limits and the active-session cap
- [ ] Client addresses taken only from trusted proxies
- [ ] Kill switch
- [ ] Recording notice (acknowledged before the first message in standalone mode) and the retention purge
- [ ] Admin login in place before the admin UI is reachable anywhere
- [ ] Portfolio switched to the new assistant
- [ ] Security verification of the milestone passed
