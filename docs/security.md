# Security

Every security measure of this repository in one place: what it protects against and where it is configured. How to run the CI checks locally and fix a failure: [ci-process.md](ci-process.md). Design rules for the assistant itself (authentication, limits, personal data, safe display of output) are in [ADR 0001, section 17](adr/0001-foundational-decisions.md#17-security-and-privacy-baseline). New security measures and each milestone's security review summary are added to this file.

## Contents

1. [Overview](#1-overview)
2. [Before a commit](#2-before-a-commit)
3. [CI checks](#3-ci-checks)
   - [Dependency audit (pip-audit)](#31-dependency-audit-pip-audit)
   - [Source-code scan (semgrep)](#32-source-code-scan-semgrep)
   - [Files and settings scan (trivy)](#33-files-and-settings-scan-trivy)
   - [Secret scan of the history (gitleaks)](#34-secret-scan-of-the-history-gitleaks)
4. [How CI itself is protected](#4-how-ci-itself-is-protected)
5. [GitHub settings](#5-github-settings)
6. [Pinned versions and how they are updated](#6-pinned-versions-and-how-they-are-updated)
7. [Adding a dependency](#7-adding-a-dependency)
8. [Reporting a vulnerability](#8-reporting-a-vulnerability)
9. [Milestone security reviews](#9-milestone-security-reviews)

## 1. Overview

| Layer | Measure | Protects against | Details |
| --- | --- | --- | --- |
| Before a commit | Ignore rules and git hooks | A secret, personal-data export or local-only file entering the history | [Section 2](#2-before-a-commit) |
| On every PR | CI checks | Mistakes and known flaws reaching `main`, also when local hooks were skipped | [Section 3](#3-ci-checks) |
| Over time | Dependabot proposals | Pinned versions going stale while flaws are published | [Section 6](#6-pinned-versions-and-how-they-are-updated) |
| On GitHub | Branch protection, secret scanning, private vulnerability reporting | Unreviewed changes; secrets pushed despite the hooks; public disclosure of flaws | [Section 5](#5-github-settings) |
| Evaluation data | Vetting gate: quarantine, safe display (hidden and control characters written out), approval by fingerprint, use of approved packs only, checked in CI for tracked packs | Prompt injection or hidden text in downloaded or generated data reaching a model; terminal escape sequences in displayed text | [ADR 0002, section 5](adr/0002-evaluation-strategy.md#5-human-vetting-gate), [evals/packs](../evals/packs/README.md) |
| Public API edge | Contract rules enforced before anything else runs: bounded and cleaned messages, strict formats for every id, unknown fields refused, session ids never in a URL (query strings refused), single-value headers refused when repeated, no redirects built from the `Host` header, request ids replaced when malformed, one error format that never echoes the request, no documentation pages served, admin API and `/metrics` left out of the public contract; tested from version 0 | Oversized or malformed input reaching the runtime; log injection through request ids; session ids leaking through URLs; error replies revealing input or internals | [ADR 0003, section 11](adr/0003-api-contract-v0.md#11-security-summary), [contract](contract.md) |
| Assistant settings | Real files private (separate repository, ignored and refused by the hooks here); reader allows only plain YAML (size limit, no links, safe loader, no anchors, aliases, merge keys or repeated keys, one document, strict types); every entry required and bounded; secret-looking text, placeholders and invisible characters refused in every text; problems and errors never repeat values | Prompt instructions and limits published; a hostile or broken file building objects, exhausting memory or changing meaning silently; secrets pasted into settings; text that reads differently from what a reviewer sees | [ADR 0004](adr/0004-assistant-settings-file.md) |
| Each milestone | Security verification by a session that did not write the code | Blind spots of the author | [Section 9](#9-milestone-security-reviews) |

## 2. Before a commit

- **[`.gitignore`](../.gitignore)** keeps secret files (environment files, keys, certificates, registry tokens), personal-data exports (database dumps, backups, `local-data/`), local-only notes and the private assistant settings (`assistants/private/`, a separate private repository; [ADR 0004](adr/0004-assistant-settings-file.md)) out of git.
- **Git hooks** ([`.pre-commit-config.yaml`](../.pre-commit-config.yaml)) run before each commit:
  - a secret scan of the staged changes (gitleaks);
  - private-key detection;
  - refusal of environment files and local-only files, even when forced past `.gitignore`;
  - refusal of commits on `main`;
  - file checks (syntax, large files, merge-conflict leftovers).

  Setup, the meaning of each hook and what to do when one fails: [pre-commit.md](pre-commit.md).

## 3. CI checks

Every pull request and every merge to `main` runs [`.github/workflows/ci.yml`](../.github/workflows/ci.yml), and so does a weekly scheduled run, which reports vulnerabilities published while the repository is quiet. All jobs must pass. This section says *why* each check exists; how to run each one locally and what to do when one fails: [ci-process.md](ci-process.md).

| Job | Tool | What it checks | Fails when |
| --- | --- | --- | --- |
| `python` | ruff, mypy, pytest | Style and likely bugs, including ruff's **security rules** (for example `eval`, shell commands built from strings, weak hashing, binding to all network interfaces); strict types; tests | Any finding or failing test |
| `hooks` | pre-commit | The same file checks as on a contributor's machine | Any hook fails |
| `secrets` | gitleaks | **Every commit in the history** for keys, tokens and passwords | Any secret found |
| `dependencies` | pip-audit | Each **locked** Python package against public vulnerability databases | Any known vulnerability |
| `sast` | semgrep | **Source code and workflow files** for risky patterns | Any finding |
| `files` | trivy | **Repository files**: vulnerable dependencies, risky configuration, secrets | A high or critical finding |

### 3.1 Dependency audit (pip-audit)

- **What:** the Python Packaging Authority's tool for finding libraries with known security flaws.
- **How it runs:** the exact versions in `uv.lock` are exported with their hashes, and pip-audit checks that list, not whatever happens to be installed. `--strict` turns any audit problem into a failure.
- **What it sends:** package names and versions, to public vulnerability services. Nothing from the code.
- **When it fails:** update the affected package (`uv lock --upgrade-package <name>`) in its own PR. If no fixed version exists yet, record the risk and the reason in the PR. Never silence the check.
- **Locally:** [ci-process.md, section 3.4](ci-process.md#34-dependency-audit-dependencies).

### 3.2 Source-code scan (semgrep)

- **What:** static analysis. It reads source code for risky patterns without running it.
- **How it runs:**
  - The official container image, pinned by digest, with the repository mounted **read-only**.
  - Rule sets from the public semgrep registry: `p/python`, `p/security-audit`, and `p/github-actions` (which catches, for example, untrusted text injected into workflow commands).
  - `--metrics=off`: no usage data is sent. `--error`: any finding fails the job.
- **When it fails:** fix the code. For a false positive, add `# nosemgrep: <rule-id>` on that line (or the line above it) with the reason, and explain it in the PR. The reviewer must agree. Each accepted suppression is listed here:

  | Where | Rule | Why it does not apply |
  | --- | --- | --- |
  | `evals/bench/src/llm_bench/client.py`, `https_connection()` | `httpsconnection-detected` | The rule warns that old Python versions (before 3.4.3) did not check certificates. The project runs Python 3.12 and passes `ssl.create_default_context()`, which requires a valid certificate and a matching hostname; a test checks both. |
- **Locally:** [ci-process.md, section 3.5](ci-process.md#35-source-code-scan-sast).

### 3.3 Files and settings scan (trivy)

- **What:** a scanner for known-vulnerable dependencies, risky configuration (for example Dockerfiles, from milestone M1) and secrets in files.
- **How it runs:** the official container image, pinned by digest, with the repository mounted read-only. It downloads its vulnerability database at each run. Only high and critical findings fail the job.
- **When it fails:** fix the finding. An accepted exception goes in a `.trivyignore` file, one entry per line with the reason, added in a reviewed PR.
- **Locally:** [ci-process.md, section 3.6](ci-process.md#36-files-and-settings-scan-files).

### 3.4 Secret scan of the history (gitleaks)

- The `secrets` job downloads gitleaks, **checks the download against a recorded checksum**, and scans the **full history**, not only the change. Matches are hidden in the log.
- If it finds a secret, treat the secret as leaked: replace (rotate) it at its source first, then remove it from the change.
- **Locally:** [ci-process.md, section 3.3](ci-process.md#33-secret-scan-of-the-history-secrets).

## 4. How CI itself is protected

The repository is public, so anyone can open a pull request and trigger CI. The workflow is built so that this is safe:

- **Fork code gets no power:** it runs on `pull_request`, never `pull_request_target`. Code from a fork gets only a read-only token and no secrets.
- **Read-only token:** `permissions: contents: read`, and checkouts do not keep the token (`persist-credentials: false`).
- **The tools cannot be swapped:**
  - every third-party action is pinned to a **commit hash**;
  - every container image is pinned to a **digest**;
  - every downloaded program (uv, gitleaks) is checked against a **checksum**.

  A moved tag or a replaced file therefore cannot change which tools run.
- **What is fetched fresh at each run** (so results can change without a change in the repository): the semgrep rule sets, trivy's vulnerability database, and the Python libraries the git-hook checks install for themselves. They come from the tools' official sources; a surprise failure after such an update is investigated, not silenced.
- **Nothing shared, nothing deployed:** no cache shared between runs, no secrets, no deployment.
- **Review:** changes to workflow files need a security review, stated in the PR.

## 5. GitHub settings

- **Branch protection:** protected branches change only through reviewed pull requests, and the CI checks are required before merging.
- **Secret scanning:** GitHub scans pushed content for known secret formats.
- **Private vulnerability reporting:** enabled; see [section 8](#8-reporting-a-vulnerability).

## 6. Pinned versions and how they are updated

| What | Pinned in | Updated by |
| --- | --- | --- |
| Python libraries and developer tools | `uv.lock` (exact versions and hashes) | Dependabot (`uv`), one week after a release |
| GitHub Actions | Commit hashes in `ci.yml` | Dependabot (`github-actions`), one week after a release |
| uv (0.14.x; CI uses 0.14.0) | `required-version` in `pyproject.toml`, `uv_build` in the `pyproject.toml` of every workspace member (`apps/api`, `evals/bench`, `evals/packs`; same range), `UV_VERSION` and `UV_SHA256` in `ci.yml` | By hand, all together, in their own PR |
| gitleaks in CI | Version and checksum in `ci.yml` | By hand, from the release's checksums file |
| semgrep and trivy images | Digests in `ci.yml` | By hand, from the image registry |
| Git hooks | Commit hashes in `.pre-commit-config.yaml` | By hand: `uv run pre-commit autoupdate --freeze` |

The one-week delay ([`.github/dependabot.yml`](../.github/dependabot.yml)) leaves time for a compromised or broken release to be noticed and withdrawn before it is proposed.

## 7. Adding a dependency

- Confirm the package exists on the official registry under **that exact name**, is maintained, and is not a look-alike of a popular package.
- Prefer the standard library or a dependency already in use.
- Add it with `uv add` (or `uv add --dev`), so it is pinned and hashed in `uv.lock`, and commit the lock file.
- Justify it in the PR: why it is needed, and why existing code is not enough.

## 8. Reporting a vulnerability

Do not open a public issue. Use GitHub's private vulnerability reporting for this repository (Security tab, "Report a vulnerability").

## 9. Milestone security reviews

Each milestone ends with a security verification: automated scans, a manual review, misuse tests and a repository-hygiene check, run by a session that did not write the code. Pass rule: no open critical or high findings; medium ones fixed, or accepted in writing with a reason; low ones recorded.

A summary of each review is added below: date, code version, scope, tools, number of findings by severity, what was fixed, and accepted risks. Attack details of open findings are never published here.

*No review completed yet. The first is the M0a review (M0 PR 13).*
