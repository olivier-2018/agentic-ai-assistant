# Vision

What this project is for, who it serves, and what it deliberately is not. The decisions behind it are in [ADR 0001](adr/0001-foundational-decisions.md).

## The problem

A portfolio website had a chat assistant that depended on a hosted vendor service. When that service became unavailable, the assistant stopped working, and nothing about it could be fixed or changed locally.

## The goal

A **self-hosted, extensible AI assistant platform** that the owner controls end to end:

- **Runs anywhere it is needed:** standalone, as a public chat page with strict limits, or embedded into a website as its chat assistant.
- **Swappable models:** small language models (about 2-3 billion parameters) running on a CPU. Changing the model is a configuration change, not a rewrite.
- **Grounded answers:** the assistant answers from the owner's own documents (RAG) and says "I don't know" rather than inventing.
- **Guardrails:** checks on what goes into and comes out of the model, configurable per assistant.
- **Every session recorded:** for security, traceability and improvement, with a visible notice and a retention limit.
- **Monitoring:** logs, metrics and step-by-step traces of every answer.
- **One admin UI** to configure, control, monitor and test assistants.

The portfolio website is the **first client** (assistant `portfolio`). A second assistant will prove the platform is generic.

## Who it serves

| Who | What they need |
| --- | --- |
| Visitors | A fast, honest assistant that answers questions about the owner's work, and tells them clearly that the conversation is recorded |
| The owner (single admin) | Control over assistants, models, limits and data; insight into what was asked and answered; a kill switch |
| Client websites | A small, stable, documented contract and an embeddable chat component |
| Reviewers and future contributors | Code whose intent is documented, decisions recorded as ADRs, and tests named after behaviour |

## What success looks like

- The portfolio's assistant is live again, served by this platform.
- First words appear within 5 seconds for 95% of questions, on the production server's CPU.
- Answers about the owner are correct or honestly declined; the assistant never invents facts about people or contacts.
- A misbehaving assistant can be switched off in one step.
- Any production problem can be investigated by replaying its recorded session locally.

## Deliberately out of scope

- **Large models or GPUs.** The platform is designed for a small, shared, CPU-only server.
- **Tools with side effects** on public assistants (sending email, writing data, running code).
- **Multiple admins, roles or sign-up.** Exactly one admin.
- **A general plugin system** before a second assistant needs one.
- **Languages other than English** in the first version.

## Where to go next

- [Architecture](architecture.md): the parts and how they connect.
- [Concepts](concepts.md): the terms used throughout.
- [Roadmap](roadmap.md): milestones and their status.
