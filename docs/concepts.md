# Concepts

A glossary of the terms used in this repository, each with what it is and why it matters here. Kept current as new terms appear; add a term in the same PR that starts using it.

## Language models

| Term | What it is | Why it matters here |
| --- | --- | --- |
| LLM (large language model) | A neural network that writes text by repeatedly predicting the next piece of text | The part that writes the answers; we run a small one ourselves |
| Parameters, "3B" | The learned numbers inside a model; 3B means 3 billion | 2-3B is the practical ceiling for a shared CPU-only server; smaller models reason less well, so we keep the scope narrow and ground the answers |
| Token | A piece of text, about three quarters of an English word | Speed, prompt length and answer length are all counted in tokens |
| Prompt | Everything sent to the model: instructions, documents, history and question | Prompt length drives the waiting time on a CPU |
| System prompt | The hidden instructions at the start of a prompt, setting role and rules | Versioned as configuration, not hard-coded |
| Context window | The most tokens a model can consider at once (prompt plus answer) | Larger windows need more memory and slow the start; we cap it (about 4,000 tokens) |
| TTFT (time to first token) | How long until the first word appears | On a CPU it is dominated by reading the prompt; target 5 s at the 95th percentile |
| tok/s | Tokens per second: how fast the answer is written | Target at least 8-10; people read at about 5 |
| p50, p95 | The value 50% or 95% of requests stay under | p95 describes the slow cases, which visitors remember |
| Quantization | Storing a model's numbers with fewer bits to save memory and gain speed, at a small quality cost | Required to fit models on the server |
| Ollama | A program that downloads and runs models and offers an HTTP API | Our model runtime, used through its OpenAI-compatible API |
| OpenAI-compatible API | A widely copied HTTP format for talking to models | Lets us change runtime or provider by configuration |
| Modelfile | A small Ollama settings file that defines a model variant | Needed to fix the context window, which this API cannot set per request |
| Hallucination | A model confidently inventing facts | The main quality risk of small models; reduced by RAG and "say you don't know" rules |
| Embedding | A list of numbers representing a text's meaning; similar texts get nearby lists | The basis of document search; changing the embedding model means re-indexing everything |

## Orchestration and retrieval

| Term | What it is | Why it matters here |
| --- | --- | --- |
| Workflow vs agent | A workflow follows steps fixed by the developer; an agent lets the model decide which tools to use | Small models are unreliable agents, so assistants run fixed workflows |
| LangGraph | A library that models a workflow as a graph of steps sharing a state | Our orchestration layer: each step is testable on its own |
| LangChain | A library of building blocks for language-model applications | Used only for adapters (model, vector store) |
| Graph, node | The workflow and one of its steps | Our main graph: `guard_input → route → retrieve → generate → guard_output` |
| RAG (retrieval-augmented generation) | Searching documents for relevant passages and adding them to the prompt | How the assistant knows facts about the owner without retraining a model |
| Ingestion, chunk | Splitting documents into passages (chunks) and storing their embeddings | Chunk size trades context against prompt length |
| Vector database, Qdrant | A database that finds the stored embeddings nearest to a question's embedding | Where document passages are searched |
| Retrieval score threshold | The minimum similarity for a passage to be used | Below it the assistant says it does not know, instead of guessing |
| Golden set | A fixed list of test questions with expected behaviour | Generalised into evaluation packs ([ADR 0002](adr/0002-evaluation-strategy.md)); run before any model, prompt or document change is published |
| Fake LLM | A deterministic stand-in for a model, used in tests | Fast, repeatable tests without a real model |

## Safety and privacy

| Term | What it is | Why it matters here |
| --- | --- | --- |
| Guardrails | Checks before and after the model: length limits, topic checks, injection heuristics, output cleaning, refusal texts | Layered, cheapest first, configurable per assistant |
| Prompt injection | Text (from a user or a document) that tries to override the assistant's instructions | The top risk for LLM applications; limited by guardrails and by giving the model no dangerous tools |
| Excessive agency | A model able to take harmful actions | Avoided: public assistants have no tools with side effects |
| Insecure output handling | Showing model output as raw HTML or code | Output is shown as sanitized text or Markdown only |
| OWASP Top 10 for LLM Applications | A widely used list of the main security risks of LLM applications | Our design and review checklist |
| Kill switch | A setting that turns an assistant off without redeploying | Required before any public exposure |
| Personal data, nDSG, GDPR | Data about an identifiable person; the Swiss and EU data-protection laws | IP addresses and conversations are personal data: notice, retention and deletion are required |
| Retention | How long records are kept before deletion | `RECORD_RETENTION_DAYS`, 30 by default |
| Append-only | Records are only added, never edited | The runtime database account cannot rewrite history |
| Pseudonymisation | Replacing an identifier, such as an IP, with a derived value | An option for keeping statistics longer than raw records |
| Audit log | A record of every admin access and change | Required for accountability |

## Web and integration

| Term | What it is | Why it matters here |
| --- | --- | --- |
| API | The web addresses and formats programs use to talk to each other | The assistant's only interface |
| Contract, OpenAPI | The agreed description of the API; OpenAPI is its standard file format | The source of truth between this repository and its clients |
| SSE (Server-Sent Events) | A way for a server to send an answer piece by piece over one HTTP response | How answers stream to the browser |
| BFF (backend for frontend) | A website's own server, passing requests on for its frontend | The portfolio's backend passes chat requests to the assistant |
| Reverse proxy | The front door of a server: terminates HTTPS and routes requests | Determines which forwarded-address headers can be believed |
| `X-Forwarded-For`, `X-Client-IP` | Request headers carrying the visitor's address through proxies | Easy to fake, so believed only from known senders |
| `X-Request-Id` | A header that follows one request through every component | Joins logs and traces across services |
| Service key (bearer key) | A shared secret one program sends to prove its identity to another | Required from the portfolio backend in `portfolio` mode |
| Bearer secret | Anything that grants access to whoever holds it | The session id is one, so it never appears in a URL |
| Control character | An invisible character that steers a terminal or printer (for example NUL, escape, backspace) rather than showing a letter | Removed from visitor messages, except tabs and line breaks ([ADR 0003](adr/0003-api-contract-v0.md), section 4) |
| YAML, anchors and aliases | A text format for settings. Anchors (`&name`) and aliases (`*name`) let one part of a file repeat another | Refused in settings files: a tiny file could expand into a huge one ("billion laughs"), and they make files hard to review ([ADR 0004](adr/0004-assistant-settings-file.md)) |
| JSON Schema | A standard, machine-readable description of what a valid data file contains | `assistant.schema.json` lets editors check settings files as they are typed |
| Model profile | One model with all of its own settings (creativity, answer length, context window, time limits) | An assistant keeps several ready; `active_model` chooses one, so switching model is one line ([ADR 0004](adr/0004-assistant-settings-file.md)) |
| Drift (contract drift) | The code and the published contract no longer matching | A test regenerates the contract and fails on any difference |
| Web Component, Shadow DOM | A browser-native custom element; Shadow DOM isolates its styles | `<assistant-chat>` works in React, plain HTML or any other site |
| CORS, CSP | Browser rules for cross-site requests and for allowed page content | The BFF design avoids cross-site calls; the widget must work under a strict CSP |
| Feature flag | A setting that turns a feature on or off | Lets the portfolio switch to the new assistant, and back |

## Operations and process

| Term | What it is | Why it matters here |
| --- | --- | --- |
| Container, image, compose | Packaging that runs each program in its own box; compose describes several together | Same image in development, staging and production |
| Registry | A store for built images | CI pushes images there; the server pulls them |
| Staging | A copy of production for final checks | Each release runs there first |
| Migration, Alembic | Versioned scripts that change the database structure step by step | Applied at deploy, written so rollback stays possible |
| Logs, metrics, traces | Event records; numeric measurements over time; the step-by-step record of one request | Together they answer "what happened and why" |
| OpenTelemetry | A vendor-neutral standard for emitting logs, metrics and traces | Keeps the choice of viewer open |
| Phoenix | A self-hostable viewer for LLM traces | Optional |
| ADR (architecture decision record) | A short document: context, decision, alternatives, consequences | How reviewers learn why the code is the way it is ([docs/adr](adr/)) |
| Runbook | Step-by-step instructions for an operational task | Listed in [docs/runbooks](runbooks/README.md) |
| CI (continuous integration) | Checks that run automatically on every pull request | Same checks for everyone |
| pre-commit, gitleaks | A tool that runs checks before each commit; a secret scanner | See [pre-commit.md](pre-commit.md) |
| uv | A tool that installs Python and its libraries from a lock file | One environment and one lock file for the repository |
| AGPL-3.0 | An open-source licence: anyone may use and change the software, but whoever distributes it or runs a modified version as a network service must publish its source | The platform's licence: closed hosted copies are not allowed ([LICENSING.md](../LICENSING.md)) |
| MIT licence | A permissive open-source licence: any use, including closed and commercial, keeping the copyright notice | The widget's and the contract's licence, so anyone can embed or build on them |
| Dual licensing | The same code offered under two licences, the user choosing: here the AGPL, or a paid commercial licence without its obligations | Allows commercial use without the AGPL while staying open source |
| CLA (Contributor License Agreement) | An agreement contributors sign before their code is merged; here it assigns the copyright to the owner | Keeps one copyright holder, which dual licensing requires ([CLA.md](../CLA.md)) |

## Testing

How to run each kind: [README, "Tests and checks"](../README.md#tests-and-checks).

| Term | What it is | Why it matters here |
| --- | --- | --- |
| Unit test | A test of one part alone, with fakes for everything around it | Fast and repeatable; runs on every commit and in CI |
| Contract test | A test that the API still matches its published description (OpenAPI) | Clients such as the portfolio break if the API drifts silently |
| Integration test | A test of several parts together, for example the API with its real database | Catches what fakes hide; needs Docker, so it is a separate category |
| Test marker (category) | A label on a test, such as `integration` or `needs_model`, used to select or leave out tests | Tests needing Docker or a real model never run by accident |
| Test coverage | The share of code lines (and both outcomes of each `if`) that the tests run | Shows untested code; a hint, not a proof of good tests |
| Flaky test | A test that sometimes passes and sometimes fails with no code change | Destroys trust in CI; fixed at once, never retried until it passes |
| Benchmark | A measurement of a real model's speed under set conditions | Model choices are made from numbers, not impressions ([runbook](runbooks/benchmark.md)) |
| Load test | Several simultaneous users simulated against the running service | Shows when the server must answer "busy" (M6) |
| Evaluation pack | A small document collection with questions, each with its expected behaviour (answer, "I don't know", decline, refuse) and the passages holding the answer | The unit of evaluation data for any assistant ([ADR 0002](adr/0002-evaluation-strategy.md)) |
| Evaluation level | How much effort a pack costs: 0 smoke test, 1 public sample, 2 generated, 3 private and hand-made | Effort grows only when a lighter level is not enough |
| Recall@k, mean reciprocal rank | Retrieval scores: how often the right passage is among the first *k* results, and how high it ranks | Measure the search layer without any language model, so tuning is cheap |
| LLM judge | A strong model asked to mark another model's free-text answers | Scores what simple checks cannot; recorded and checked against a person's marks |
| Contamination | Test data that a model saw during training, so it answers from memory | Inflates scores on public datasets; countered with unanswerable questions and unseen documents |
| Quarantine, vetting gate | Downloaded or generated data waits apart until a person has reviewed and approved it | No unreviewed text (which may hide prompt injection) reaches a model |
| Fingerprint (SHA-256) | A short code computed from a file's exact bytes; one changed character gives a completely different code | An approval records a pack's fingerprint, so any change after approval is detected ([evals/packs](../evals/packs/README.md)) |
