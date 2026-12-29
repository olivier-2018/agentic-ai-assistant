# Roadmap

Milestones are thin vertical slices: each one works end to end and is deployed internally on the server before anything is made public. **Every milestone ends with a security verification** (see [CONTRIBUTING.md](../CONTRIBUTING.md#security-rules)); it is not done until that passes.

Last updated: 2026-12-22.

## Milestones

| Milestone | What you get at the end | Status |
| --- | --- | --- |
| **M0a** | Repository setup, documentation, CI, benchmark tool, evaluation strategy and first evaluation packs, contract v0, assistant settings file, visual-builder evaluation, security verification | **In progress** |
| **M0b** | Models measured on the production server, for speed and answer quality; model chosen (ADR 0006) | Waiting for server access |
| M1 | Runtime core: FastAPI + LangGraph, assistant defined in YAML, streamed answers, session recording to PostgreSQL, run modes and visitor limits, fake-model tests, container image | Planned |
| M2 | Answers from documents (RAG): ingestion, retrieval evaluation, embedding benchmark, score thresholds, Qdrant, and a repeatable process to customize an assistant's documents | Planned |
| M3 | Portfolio integration: widget, backend proxy, feature flag; the new assistant, answering from the portfolio's documents, replaces the old chat | Planned |
| M4 | Admin API and UI, first version: login, assistants and versions, playground, sessions and traces, access and limits panel | Planned |
| M5 | Guardrails and evaluations in the admin UI, optional trace viewer, model profiles | Planned |
| M6 | Hardening: load test, backups, runbooks, a second assistant, optional OpenAI-compatible interface | Planned |

M1 can be built against a fake model before M0b, but is not ready to deploy until the model is chosen. RAG (M2) comes before the portfolio integration (M3) because the portfolio's facts change over time, and RAG is how those changes reach the assistant without code changes ([ADR 0002, section 11](adr/0002-evaluation-strategy.md#11-milestone-order-rag-before-portfolio-integration)).

## M0a progress

| PR | Topic | Status |
| --- | --- | --- |
| 1 | Protect the repository: ignore rules, git hooks, contributing rules | Merged |
| 2 | Documentation and ADR 0001 | Merged |
| 3 | Empty applications | Merged |
| 4 | Automatic checks on GitHub (CI) | Merged |
| 5 | Benchmark tool and test structure | Merged |
| 6 | Evaluation strategy (ADR 0002) | Merged |
| 7 | Benchmark: thinking switched off by default | Merged |
| PR_licencing | Licensing: AGPL-3.0-only for the platform (also under a commercial licence), MIT for the widget and the contract, Contributor License Agreement | Merged |
| 8 | Evaluation packs: format, level-0 smoke pack, review and approval tool | Merged |
| 9 | Contract v0 (ADR 0003): `packages/contract/openapi.json` generated from the code, every endpoint answering 501, contract tests | Merged |
| 10 | Assistant settings file (ADR 0004): validated YAML per assistant (real files private, public example), model profiles, suggestions, published JSON Schema, contract 0.2.0 | In review |
| 11 | Visual builders evaluated (ADR 0005) | Planned |
| 12 | Minimal answer-quality runner and a level-1 public sample (needed for M0b) | Planned |
| 13 | Security verification of M0a | Planned |
| 14 | Model choice (ADR 0006, M0b) | Waiting for server access |

## Before anything is public

These must exist and work before the assistant is reachable from the internet:

- [ ] Visitor rate limits and the active-session cap
- [ ] Client addresses taken only from trusted proxies
- [ ] Kill switch
- [ ] Recording notice (acknowledged before the first message in standalone mode) and the retention purge
- [ ] Admin login in place before the admin UI is reachable anywhere
- [ ] Portfolio switched to the new assistant
- [ ] Security verification of the milestone passed
