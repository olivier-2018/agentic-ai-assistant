# agentic-ai-assistant

A self-hosted, extensible AI assistant platform. It runs small language models on a CPU, answers over a streaming HTTP API, records every session, and enforces visitor limits. It can run standalone as a public chat page, or be embedded into a website as its chat assistant through a framework-agnostic web component.

## Status

Early setup (milestone M0). Nothing runs yet: the repository currently holds its rules, tooling and decisions. Features arrive milestone by milestone.

## Documentation

- [Vision](docs/vision.md): what the platform is for, and what it is not
- [Architecture](docs/architecture.md): the parts, the request flow and the trust boundaries
- [Roadmap](docs/roadmap.md): milestones and their status
- [Decisions (ADRs)](docs/adr/): why things are the way they are, starting with [ADR 0001](docs/adr/0001-foundational-decisions.md)
- [Contract outline](docs/contract.md): the API clients use
- [Concepts](docs/concepts.md): glossary of the terms used
- [Security](docs/security.md): every security measure, CI check and review, in one place

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, commands, the PR workflow and the security rules.

## License

[MIT](LICENSE)
