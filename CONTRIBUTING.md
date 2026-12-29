# Contributing

How changes are made and reviewed in this repository. These rules apply to every pull request (PR), whoever wrote the change.

## Contributor License Agreement (CLA)

The platform is offered under the AGPL and under a commercial licence, and the widget and the contract under MIT ([LICENSING.md](LICENSING.md)). Offering both requires one copyright holder for all the code, so **a contribution from anyone other than the repository owner is merged only after its author has signed the [CLA](CLA.md)**. It assigns the copyright of the contribution to the owner, keeps the author's right to use their own work, and commits the owner to keep contributions available as open source.

To sign, read [CLA.md](CLA.md), then post this sentence as a comment on your pull request, from the GitHub account that made the commits:

> I have read the CLA in CLA.md (version 1.0) and I hereby agree to it for this and all my future contributions to this project.

- One signature covers all your later contributions, until the CLA's version changes.
- Contributing on behalf of an employer or another organisation: ask first (see [LICENSING.md](LICENSING.md#contact)); the organisation may need to sign.
- Not needed for: the repository owner's own commits, and automated dependency updates by Dependabot (version numbers only).
- A pull request whose author has not signed is not merged. Opening issues and discussing needs no signature.

## Setup

Requirements: Python 3.12 and [uv](https://docs.astral.sh/uv/). Node.js and pnpm are added when the JavaScript parts start.

```sh
uv sync --locked                 # creates .venv with exactly the versions in uv.lock
uv run pre-commit install        # turns on the git hooks for this clone
```

The first commit after installing the hooks takes longer: pre-commit builds the secret scanner once and caches it. What each hook checks, and what to do when one refuses a commit: [docs/pre-commit.md](docs/pre-commit.md).

## Commands

This table is updated in the same PR that adds or changes a command.

| Task | Command |
| --- | --- |
| Install developer tools (exact locked versions) | `uv sync --locked` |
| Add or update a Python dependency (own PR, commit `uv.lock`) | `uv add <package>` / `uv lock --upgrade-package <package>` |
| Turn on git hooks | `uv run pre-commit install` |
| Run all hooks on all tracked files | `uv run pre-commit run --all-files` |
| Update hook versions (own PR) | `uv run pre-commit autoupdate --freeze` |
| Lint (style, bugs, security, docstrings) | `uv run ruff check` |
| Format code | `uv run ruff format` (check only: `uv run ruff format --check`) |
| Type-check (strict) | `uv run mypy` |
| Run all fast checks CI runs (lint, format, types, tests with coverage, hooks) | `scripts/check.sh` |
| Run tests (default categories) | `uv run pytest`; parts, single tests, categories and coverage: see [README, "Tests and checks"](README.md#tests-and-checks) |
| Audit dependencies for known vulnerabilities | See [docs/ci-process.md](docs/ci-process.md#34-dependency-audit-dependencies) |
| Run any CI check locally | See [docs/ci-process.md](docs/ci-process.md#3-run-the-checks-locally) |
| Regenerate the API contract after changing it (commit the file in the same PR) | `uv run python -m assistant_api.contract export`; see [docs/contract.md](docs/contract.md#changing-the-contract) |
| Check assistant settings files (the public example, or files in `assistants/private/`) | `uv run python -m assistant_api.config validate <file> [<file> ...]`; see [ADR 0004](docs/adr/0004-assistant-settings-file.md) |
| Regenerate the settings schema after changing the format (commit the file in the same PR) | `uv run python -m assistant_api.config schema` |
| Upgrade Python packages | See [README, "Updating Python packages"](README.md#updating-python-packages) |
| Review and approve an evaluation pack | `uv run --env-file .env python -m eval_packs <validate\|show\|approve\|check> <pack folder>`; see [evals/packs/README.md](evals/packs/README.md#reviewing-a-pack) |
| Benchmark a model (settings in `.env`) | `uv run --env-file .env python -m llm_bench`; see [docs/runbooks/benchmark.md](docs/runbooks/benchmark.md) |

All Python commands run from the repository root; the settings for ruff, mypy and pytest are in the root `pyproject.toml`. The repository requires **uv 0.14.x** (`required-version` in `pyproject.toml`); any other version stops with a clear message. Running the API, image builds and database migrations: added as each part is created.

## Automatic checks (CI)

Every pull request, every merge to `main` and a weekly scheduled run execute [.github/workflows/ci.yml](.github/workflows/ci.yml): lint, format, types and tests; the git-hook file checks; a secret scan of the full history; a dependency audit; a source-code scan (semgrep); and a scan of the repository's files and settings (trivy). All must pass before merging. Changes to workflow files need a security review, stated in the PR. How to run each check locally and what to do when one fails: [docs/ci-process.md](docs/ci-process.md); why each check exists: [docs/security.md](docs/security.md#3-ci-checks).

## Branches and pull requests

Step-by-step commands, from creating a branch to cleaning up after the merge: [docs/git-process.md](docs/git-process.md).

- `main` changes only through a reviewed PR. Never commit or push to `main` directly. The local hooks refuse commits on `main`; GitHub branch protection enforces the rule for pushes.
- One topic per PR, with small commits.
- Branch names: `<type>/<topic>`, for example `feat/benchmark-tool`, `docs/adr-model-choice`, `chore/repo-hygiene`. Types: `feat`, `fix`, `docs`, `chore`, `ci`, `security`, `refactor`, `test`.
- Fill in every section of the PR template: Why, What, How to review, Risks, Security impact, Tests, Annexes used, Assumptions.
- Never bypass the hooks (`--no-verify`) or weaken a CI check to make a PR pass.
- Every PR gets a security review before merge.

## Documentation standard

Reviewers must be able to understand *why* code exists, not only *what* it does.

- Every module (and every file that allows comments) starts with a header: purpose, why it exists, where it fits, what it must **not** do, and a link to the relevant ADR or document.
- Every non-trivial function or class has a docstring: intent, inputs, outputs, invariants, failure modes and security notes.
- Inline comments explain choices and trade-offs, especially those forced by running small models on CPU, and every guardrail or security decision where it is implemented.
- Architectural choices get an ADR (Architecture Decision Record) in `docs/adr/NNNN-title.md`, written before the change: context, decision, alternatives, consequences.
- Types are documentation: type hints and pydantic models everywhere.
- Tests are named as behaviours, for example "refuses an out-of-scope question". Unit and contract tests use a deterministic fake model, never a real one.
- Each part hosts its own tests in a `tests/` folder next to its code, listed in `testpaths` in the root `pyproject.toml`. Tests needing Docker services or a real model carry a registered marker (`integration`, `needs_model`); see [test rules](README.md#rules-for-tests).
- **No flaky tests:** a test that sometimes fails without a code change is fixed or removed in the same PR that notices it, never re-run until it passes. Prefer a fake clock to real waiting.
- New behaviour comes with tests; the coverage report (`scripts/check.sh`) shows lines no test runs. There is no minimum percentage until M1.

## Security rules

- **Secrets** come only from the environment or Docker secrets. Never commit them, never bake them into images, never write them in logs, tests or PR text. Use placeholders that cannot work.
- **If a secret was committed or pushed:** replace (rotate) it at its source first; it is compromised. Removing it from the history afterwards is not enough on its own.
- **Personal-data files:** database dumps, backups and exported sessions stay out of git. Keep local copies only in `local-data/`, which is ignored.
- **Public-repository standard:** tracked files contain no real hostnames, IP addresses, network names, local paths, or descriptions of unfixed weaknesses.
- **Untrusted input:** user messages, retrieved documents and model output are data, not instructions. Model output is shown as sanitized text or Markdown only.
- **Client address:** forwarded-address headers are believed only from known proxy addresses. In `portfolio` mode, the visitor address sent by the portfolio backend is believed only with a valid service key (compared in constant time) from a trusted address.
- **Session ids** are bearer secrets: never put them in a URL.
- **Personal data:** conversations and client IP addresses are personal data. Recording notice, retention period, audit log of admin access and deletion by session or IP are required features, not options.
- **Before any public exposure:** rate limits, active-session cap, kill switch and recording notice must exist and work.
- **Least privilege:** the public assistant has no tools with side effects. Containers run as non-root with a read-only file system; debug tooling lives only in separately named debug images.
- **Dependencies:** confirm a package exists on the official registry under that exact name and is maintained before adding it; pin versions and commit the lock file; justify each new dependency in the PR.
- **Milestones** end with a security verification (automated scans, manual review, misuse tests, repository hygiene). A milestone is not done until it passes; the summary is recorded in [docs/security.md](docs/security.md#9-milestone-security-reviews).

## Reporting a vulnerability

Do not open a public issue. Use GitHub's private vulnerability reporting for this repository (Security tab, "Report a vulnerability").

## Changing the API contract

The OpenAPI contract is the source of truth for clients. Contract tests fail when code and contract drift apart.

1. Change the assistant in a backward-compatible way, and deploy it.
2. Clients adopt the new behaviour.
3. Remove the old path.

Once the contract is in use, a breaking change requires a new version prefix (`/v2`) and an ADR.
