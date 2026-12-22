# CI process: what runs, how to run it locally, what to do when it fails

CI (continuous integration) runs the same checks on GitHub for every change, whoever made it and whether or not their local git hooks are installed. This page is the practical guide: what each job does, how to repeat it on your own computer, and how to find and fix the cause of a failure. *Why* each check exists, how CI itself is protected and how pinned versions are updated: [security.md](security.md#3-ci-checks).

## Contents

1. [When CI runs](#1-when-ci-runs)
2. [The jobs](#2-the-jobs)
3. [Run the checks locally](#3-run-the-checks-locally)
   - [Lint, format, types, tests (`python`)](#31-lint-format-types-tests-python)
   - [File checks (`hooks`)](#32-file-checks-hooks)
   - [Secret scan of the history (`secrets`)](#33-secret-scan-of-the-history-secrets)
   - [Dependency audit (`dependencies`)](#34-dependency-audit-dependencies)
   - [Source-code scan (`sast`)](#35-source-code-scan-sast)
   - [Files and settings scan (`files`)](#36-files-and-settings-scan-files)
4. [When a check fails](#4-when-a-check-fails)
   - [Find the failing step](#41-find-the-failing-step)
   - [Common failures and their fixes](#42-common-failures-and-their-fixes)
   - [Failures without a code change](#43-failures-without-a-code-change)
   - [Never do this](#44-never-do-this)

## 1. When CI runs

The workflow is [`.github/workflows/ci.yml`](../.github/workflows/ci.yml). It runs:

- **on every pull request**, at each push to its branch;
- **after every merge to `main`**, so each merged state is checked as a whole;
- **every Monday at 05:00 UTC**, so vulnerabilities published while nothing changes are still reported.

A newer push to the same pull request **cancels** the older run still in progress; a cancelled run is not a failure. Runs on `main` are never cancelled.

On a pull request, GitHub checks out a temporary **merge** of the branch into `main`, not the branch alone. A check can therefore fail because of something that changed on `main` meanwhile; updating the branch from `main` shows it locally.

All six jobs must pass before a pull request can be merged (branch protection, [security.md section 5](security.md#5-github-settings)).

## 2. The jobs

| Job (name shown on GitHub) | What it does | Fails when |
| --- | --- | --- |
| `python` (Lint, format, types, tests) | Installs the exact locked versions, then ruff (style, likely bugs, security rules, docstrings), the format check, mypy (strict types) and pytest | `uv.lock` does not match `pyproject.toml`, or any finding or failing test |
| `hooks` (File checks) | The git hooks of [pre-commit.md](pre-commit.md) on every tracked file, except the two that only make sense on a local commit | Any hook fails or would change a file |
| `secrets` (Secret scan, full history) | Downloads gitleaks, verifies its checksum, scans **every commit** | Any secret found |
| `dependencies` (Dependency audit) | pip-audit on the exact locked versions and hashes | Any known vulnerability |
| `sast` (Source code scan) | semgrep with the `p/python`, `p/security-audit` and `p/github-actions` rule sets | Any finding |
| `files` (Files and settings scan) | trivy: vulnerable dependencies, risky configuration, secrets in files | A high or critical finding |

`pytest` in the `python` job runs the default test selection: tests that need Docker services (`integration`) or a real model (`needs_model`) are left out ([test categories](../README.md#rules-for-tests)). Tests needing a real model never run in CI, because CI has no model server; integration tests get their own job when they arrive (M1).

## 3. Run the checks locally

Run everything from the repository root, in the project's environment (`uv sync --locked`, see [CONTRIBUTING.md](../CONTRIBUTING.md#setup)). The commands below match the workflow; if the workflow changes, change this section, and [`scripts/check.sh`](../scripts/check.sh), in the same pull request.

**Shortcut for 3.1 and 3.2:** `scripts/check.sh` runs both, in order, stopping at the first failure, and adds a coverage report to the tests. The sections below give each command alone.

Sections 3.3, 3.5 and 3.6 read the pinned versions straight from `ci.yml`, so they always use exactly what CI uses. They need [Docker](https://docs.docker.com/) or a download, and network access to the tools' official sources (stated in each section).

### 3.1 Lint, format, types, tests (`python`)

```sh
uv sync --locked
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked mypy
uv run --locked pytest
```

`--locked` makes uv stop when `uv.lock` does not match `pyproject.toml` instead of silently rewriting it, exactly as in CI. Network: only `uv sync`, to download packages not yet installed.

### 3.2 File checks (`hooks`)

```sh
SKIP=gitleaks,no-commit-to-branch uv run --locked pre-commit run --all-files --show-diff-on-failure
```

`SKIP` leaves out the two hooks CI also skips: gitleaks (it has its own job, over the whole history) and the refusal of commits on `main` (CI also runs after merges to `main`). Hooks that fix files (line endings, trailing spaces, end of file) change them in place; commit those changes.

### 3.3 Secret scan of the history (`secrets`)

Downloads the same gitleaks release as CI into a temporary folder, checks it against the checksum recorded in `ci.yml`, scans every commit, then deletes the download. Network: `github.com` (the gitleaks release); nothing is sent.

```sh
ci=.github/workflows/ci.yml
version=$(sed -n 's/^ *GITLEAKS_VERSION: "\(.*\)"$/\1/p' "$ci")
sha=$(sed -n 's/^ *GITLEAKS_SHA256: "\(.*\)"$/\1/p' "$ci")
tmp=$(mktemp -d)
archive="gitleaks_${version}_linux_x64.tar.gz"
curl -fsSL -o "$tmp/$archive" "https://github.com/gitleaks/gitleaks/releases/download/v${version}/${archive}"
echo "${sha}  $tmp/$archive" | sha256sum --check --strict \
  && tar -xzf "$tmp/$archive" -C "$tmp" gitleaks \
  && "$tmp/gitleaks" git --redact --no-banner --exit-code 1 .
rm -rf "$tmp"
```

`--redact` hides what was found, so the output itself cannot leak a secret. The local gitleaks hook ([pre-commit.md](pre-commit.md)) only scans what you are about to commit.

### 3.4 Dependency audit (`dependencies`)

Exports the exact locked versions with their hashes and audits that list. Network: package names and versions are sent to public vulnerability services; nothing from the code.

```sh
req=$(mktemp)
uv export --locked --no-emit-project --no-emit-workspace --format requirements.txt -q > "$req"
uv run --locked pip-audit -r "$req" --require-hashes --disable-pip --strict
rm "$req"
```

### 3.5 Source-code scan (`sast`)

Runs the pinned semgrep image with the repository mounted read-only. semgrep only scans files tracked by git (including uncommitted changes to them). Network: Docker Hub (the image, the first time) and `semgrep.dev` (the rule sets); `--metrics=off` means no usage data is sent.

```sh
image=$(sed -n 's/^ *\(semgrep\/semgrep:[^ ]*\)$/\1/p' .github/workflows/ci.yml)
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/src:ro" -w /src "$image" \
  semgrep scan --metrics=off --error \
  --config p/python --config p/security-audit --config p/github-actions --exclude .venv
```

`--user` and `HOME=/tmp`: semgrep runs as you, so git accepts the mounted folder (otherwise it refuses it as "dubious ownership"), and writes its own files to a temporary place inside the container.

### 3.6 Files and settings scan (`files`)

trivy would also scan local-only files that CI never sees (`.venv`, your `.env`, benchmark results), and report findings CI cannot have. So the commands scan a clean copy of the **last commit** instead, like CI's checkout. Network: `ghcr.io` (the image, the first time, and trivy's vulnerability database at each run).

```sh
image=$(sed -n 's/^ *\(ghcr\.io\/aquasecurity\/trivy:[^ ]*\)$/\1/p' .github/workflows/ci.yml)
src=$(mktemp -d)
git archive HEAD | tar -x -C "$src"
docker run --rm -v "$src:/src:ro" -w /src "$image" \
  fs --scanners vuln,misconfig,secret --severity HIGH,CRITICAL --exit-code 1 --no-progress /src
rm -rf "$src"
```

Commit first: uncommitted changes are not in the copy.

## 4. When a check fails

### 4.1 Find the failing step

- **In the browser:** the pull request → **Checks** → the failed job (red cross) → the failed step. The log ends with the reason; for the scanners, look for the findings block (rule, file, line).
- **In a terminal** with the [GitHub CLI](https://cli.github.com/) (`gh`, logged in):

  ```sh
  gh pr checks                                   # status of every job of this branch's PR
  run=$(gh run list --branch "$(git branch --show-current)" --workflow ci.yml --limit 1 --json databaseId --jq '.[0].databaseId')
  gh run view "$run" --log-failed                # only the failed steps' log
  ```

Then reproduce it locally with the matching command of [section 3](#3-run-the-checks-locally): a fix you have seen pass locally is a fix you understand.

### 4.2 Common failures and their fixes

| Job | Symptom in the log | Cause | Fix |
| --- | --- | --- | --- |
| `python` | `The lockfile at uv.lock needs to be updated` or `Unable to find lockfile` | `pyproject.toml` changed without `uv lock`, or `uv.lock` was not committed | `uv lock`, check `git diff uv.lock` is what you expect, commit it |
| `python` | `Required uv version ... does not match the running version` | Local uv outside the range in `pyproject.toml` | Install a uv in that range; CI's version is `UV_VERSION` in `ci.yml` |
| `python` | `Would reformat: <file>` | Code not formatted | `uv run ruff format`, commit |
| `python` | ruff finding (rule code such as `S`, `D`, `B`) | Lint rule, including security and docstring rules | Fix the code; `uv run ruff check --fix` handles the safe cases. A `# noqa` needs a reason in the PR |
| `python` | mypy or pytest error | Type error or failing test | Fix the code or the test; never delete or skip a test to pass |
| `hooks` | A hook shows `Failed` and a diff | A fixer hook changed a file (line endings, end of file, spaces) | Run [3.2](#32-file-checks-hooks), commit the changed files |
| `secrets` | `leaks found` | A secret is in some commit | Treat it as **leaked**: replace (rotate) it at its source first, then remove it ([security.md 3.4](security.md#34-secret-scan-of-the-history-gitleaks)). Removing it from the history alone is not enough |
| `dependencies` | `Found N known vulnerabilities` | A locked package has a published flaw | Update it in its own PR (`uv lock --upgrade-package <name>`); if no fix exists, record the risk in the PR ([security.md 3.1](security.md#31-dependency-audit-pip-audit)) |
| `sast` | `Code Finding` with a rule id | A risky pattern, or a false positive | Fix the code. For a false positive: `# nosemgrep: <rule-id>` on (or above) that line, the reason in the code and the PR, and an entry in the suppressions table of [security.md 3.2](security.md#32-source-code-scan-semgrep) |
| `files` | A `HIGH` or `CRITICAL` finding | Vulnerable dependency, risky configuration or a secret in a file | Fix it; an accepted exception goes in `.trivyignore` with the reason, in a reviewed PR |
| any | Download or registry error, timeout | Temporary problem on GitHub's or a tool's side | Re-run the failed jobs once (**Re-run failed jobs**, or `gh run rerun "$run" --failed`). If it fails again, investigate |

### 4.3 Failures without a code change

Some inputs are fetched fresh at each run ([security.md section 4](security.md#4-how-ci-itself-is-protected)): semgrep's rule sets, trivy's vulnerability database, and the vulnerability services pip-audit asks. A check can therefore start failing, typically in the weekly run, although nothing in the repository changed. That is the purpose of the weekly run: a newly published flaw or a new rule. Investigate and fix it in its own PR, like any other finding.

### 4.4 Never do this

- Add `continue-on-error`, remove `--error` or `--exit-code`, drop a rule set or skip a job to make CI pass.
- Commit with `--no-verify`, or push past a failing required check.
- Replace a pinned version, hash or digest with a tag, or change one without its own reviewed PR.
- Suppress a finding without the reason in the code and the PR.

Changes to the workflow itself need a security review, stated in the PR ([CONTRIBUTING.md](../CONTRIBUTING.md#automatic-checks-ci)).
