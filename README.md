# agentic-ai-assistant

A self-hosted, extensible AI assistant platform. It runs small language models on a CPU, answers over a streaming HTTP API, records every session, and enforces visitor limits. It can run standalone as a public chat page, or be embedded into a website as its chat assistant through a framework-agnostic web component.

## Status

Early setup (milestone M0). Nothing runs yet: the repository currently holds its rules, tooling and decisions. Features arrive milestone by milestone.

## Configuration

All settings and their default values are in [`.env.example`](.env.example), grouped by section (model server, latency targets, assistant API, secrets, benchmark tool). The code has no built-in defaults: a missing setting stops the program with a message naming it.

Copy the file to `.env` (never committed), adjust the values for your machine, and run tools with `uv run --env-file .env …`. Secrets stay empty in `.env.example`; set them only in `.env` or the server's environment.

## Documentation

- [Vision](docs/vision.md): what the platform is for, and what it is not
- [Architecture](docs/architecture.md): the parts, the request flow and the trust boundaries
- [Roadmap](docs/roadmap.md): milestones and their status
- [Decisions (ADRs)](docs/adr/): why things are the way they are, starting with [ADR 0001](docs/adr/0001-foundational-decisions.md)
- [Contract outline](docs/contract.md): the API clients use
- [Concepts](docs/concepts.md): glossary of the terms used
- [Security](docs/security.md): every security measure, CI check and review, in one place
- [CI process](docs/ci-process.md): what CI runs, how to run each check locally, and how to fix a failure

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, commands, the PR workflow and the security rules.

## License

[MIT](LICENSE)
