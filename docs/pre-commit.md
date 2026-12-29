# Git hooks with pre-commit

How this repository checks every commit before it is recorded, how to set the checks up, and what to do when one refuses a commit.

## What it is and why we use it

[pre-commit](https://pre-commit.com) is a tool that runs a list of checks, called *hooks*, each time you run `git commit`. If a check fails, the commit is refused and nothing enters the history.

We use it because some mistakes cannot be undone once pushed. A secret that reaches a pushed commit must be treated as leaked: deleting the file later does not remove it from the history, and the only fix is to replace the secret everywhere it is used. Stopping it before the commit is far cheaper.

The hooks are the first line of defence. Continuous integration (CI) on GitHub repeats the scans on every pull request, in case a commit was made without them.

The list of hooks lives in [`.pre-commit-config.yaml`](../.pre-commit-config.yaml).

## Setup (once per clone)

Requirements: Python 3.12 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync --locked               # installs pre-commit (and the other developer tools) into .venv
uv run pre-commit install      # tells git to run the hooks on every commit
```

`pre-commit install` writes a small script into `.git/hooks/pre-commit`. It must be run again in every new clone of the repository, because the `.git` folder is not shared.

**First run:** the first commit (or the first `pre-commit run`) takes a few minutes. pre-commit downloads each hook at its pinned version and builds it into a cache in your home folder. The secret scanner, gitleaks, is written in Go, so pre-commit also downloads a Go toolchain for the build. You do not need to install Go yourself. Later runs take a second or two.

### Check that it works

Run every hook on every tracked file:

```sh
uv run pre-commit run --all-files
```

Every line should end in `Passed` or `Skipped`.

To see the secret scanner refuse a commit, make a file containing a fake token, stage it, try to commit, then clean up:

```sh
python3 -c "import secrets,string;a=string.ascii_letters+string.digits;print('token = \"ghp_'+''.join(secrets.choice(a) for _ in range(36))+'\"')" > leak-test.py
git add leak-test.py
git commit -m "test: must be refused"      # expected: "Detect hardcoded secrets ... Failed"
git restore --staged leak-test.py
rm leak-test.py
```

The token is random and belongs to no account. Never use a real secret for this test.

## Daily use

Nothing changes: you commit as usual. The hooks check only the files you staged.

When a hook fails, the commit does not happen. Read the message, fix the cause, stage again and commit again. Some hooks fix the problem themselves (line endings, trailing spaces, final newline): they report `Failed` with "files were modified", and you only need to stage the changed files and commit again.

## The hooks and what to do when one fails

| Hook | What it checks | When it fails |
| --- | --- | --- |
| Detect hardcoded secrets (gitleaks) | Staged changes for anything that looks like a key, token, password or private key. Matches are hidden in the output | Remove the secret from the file and read it from the environment instead. If it was ever real, replace it at its source: assume it is compromised |
| don't commit to branch | You are not committing on `main` or `master` | Create a branch and commit there. `main` changes only through reviewed pull requests |
| detect private key | Private key blocks (SSH, TLS) in any staged file | Remove the key from the repository. Keys belong in a secret store |
| check for added large files | No file over 500 KB is added | Models, datasets and dumps do not belong in git. Keep them outside the repository |
| check for merge conflicts | No leftover `<<<<<<<` / `>>>>>>>` markers | Finish resolving the conflict |
| check for case conflicts | No two files whose names differ only in upper/lower case | Rename one; such files break on some operating systems |
| check yaml / json / toml | Each file of these types can be parsed | Fix the syntax error shown |
| fix end of files, trim trailing whitespace, mixed line ending | Files end with one newline, no spaces at line ends, Unix line endings | Fixed automatically; stage the files again |
| refuse environment files | No `.env`, `.env.something`, `name.env` or `.envrc` file is committed. Only `.env.example`, which holds safe defaults and empty secrets, is allowed | Unstage the file: `git restore --staged <file>`. Settings with real values stay local |
| refuse local-only files | Files meant to stay on the author's machine (local assistant guidance, planning notes, AI-tool settings, private assistant settings in `assistants/private/`) are not committed, even if forced past `.gitignore` | Unstage them: `git restore --staged <file>` |

### If the secret scanner is wrong

Sometimes gitleaks flags something that is not a secret, such as a random-looking test value. Do not bypass the hook. Instead:

- Prefer changing the value so it no longer looks like a secret (for example an obvious placeholder such as `<SET_IN_SECRET_MANAGER>`).
- If the value must stay, add the comment `gitleaks:allow` at the end of that line, and explain why in the pull request. The reviewer must agree.

## Rules

- **Never use `git commit --no-verify`.** It skips every hook, including the secret scan.
- **Do not edit the hook list or weaken a hook to get a commit through.** Changes to `.pre-commit-config.yaml` go in their own pull request, with the reason.

## Keeping the hooks up to date

Each hook source is pinned to an exact commit, with its release number as a comment. This makes sure a changed or moved release tag cannot silently change what runs on your machine.

To update, in a dedicated pull request:

```sh
uv run pre-commit autoupdate --freeze     # moves each hook to its latest release, pinned by commit
uv run pre-commit run --all-files         # check that everything still passes
```

Read the release notes of each updated hook before merging, and check that each new pin matches the release it claims to be.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| Hooks do not run on commit | `uv run pre-commit install` was not run in this clone |
| `pre-commit: command not found` | Use `uv run pre-commit …`, or activate the environment first: `source .venv/bin/activate` |
| First run fails while downloading | The first run needs internet access to GitHub (hook sources) and to the Go download servers (to build gitleaks). Retry on a working connection; later runs need no network |
| Everything says `(no files to check)` | Nothing is staged, or the file names passed to `--files` were not found |
| You want to clear the cache | `uv run pre-commit clean`, then run the hooks again |
