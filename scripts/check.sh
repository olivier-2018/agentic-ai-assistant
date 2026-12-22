#!/usr/bin/env bash
# Run the fast checks that CI runs, on this computer, and stop at the first failure.
#
# Why: one command instead of six, so a contributor runs exactly what CI's
# `python` and `hooks` jobs run before pushing. Keep this file in step with
# .github/workflows/ci.yml (those two jobs) and docs/ci-process.md, section 3.
#
# What, in order: install the locked versions, lint, format check, strict types,
# tests with a coverage report, then the git-hook file checks on every tracked
# file. Tests that need Docker services or a real model are left out, as in CI
# (pytest markers; see README.md, "Tests and checks").
#
# Changes it can make: `uv sync` updates .venv to the locked versions; coverage
# writes .coverage (ignored by git); the hooks that fix files (line endings,
# trailing spaces, end of file) correct them in place: review and commit those.
# Network: only `uv sync`, to download locked packages that are not installed.
#
# Must not: run the security scans that need Docker or downloads (secret
# history, dependency audit, semgrep, trivy: docs/ci-process.md, sections
# 3.3-3.6), or change git history.
#
# Usage: scripts/check.sh   (from anywhere inside the repository; no options)

set -euo pipefail

if [[ $# -gt 0 ]]; then
    echo "usage: scripts/check.sh (no options; to run part of the tests, see README.md)" >&2
    exit 2
fi

# Run from the repository root, where pyproject.toml and the tool settings are.
cd "$(dirname "${BASH_SOURCE[0]}")/.."

step() {
    local title="$1"
    shift
    printf '\n==> %s\n' "$title"
    "$@"
}

step "Install the locked versions (uv sync)" uv sync --locked
step "Lint: style, likely bugs, security and docstring rules (ruff)" uv run --locked ruff check
step "Format check (ruff format)" uv run --locked ruff format --check
step "Strict type check (mypy)" uv run --locked mypy
step "Tests, with the lines no test runs (pytest --cov)" \
    uv run --locked pytest --cov --cov-report=term-missing
# Same two hooks skipped as in CI: gitleaks has its own CI job over the whole
# history, and the refusal of commits on main only makes sense when committing.
step "File checks (git hooks)" \
    env SKIP=gitleaks,no-commit-to-branch \
    uv run --locked pre-commit run --all-files --show-diff-on-failure

printf '\nAll fast checks passed. Security scans: docs/ci-process.md, section 3.\n'
