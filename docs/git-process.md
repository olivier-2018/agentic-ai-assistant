# Git process: from branch to merged pull request

The steps every change follows in this repository, with the exact commands. The rules behind them are in [CONTRIBUTING.md](../CONTRIBUTING.md); the git hooks that check each commit are described in [pre-commit.md](pre-commit.md).

## Words used

| Term | Meaning |
| --- | --- |
| Branch | A separate line of work. `main` is the official one; every change starts on its own branch |
| Commit | A saved step in the history, with a message saying what changed and why |
| Staging | Choosing which changes go into the next commit (`git add`) |
| Push | Sending your commits to GitHub |
| PR (pull request) | A proposal on GitHub to merge a branch into `main`, reviewed and checked first |
| Merge | Adding the branch's commits to `main` once the PR is approved |

## Who does what

- **The maintainer** runs every git command that changes something (branch, add, commit, push, merge) and opens and merges every PR.
- **An AI assistant** may write files, run checks and reviews, and propose branch names, commit splits, commit messages and PR descriptions. It runs only read-only git commands (`status`, `diff`, `log`).
- One PR is finished, merged and cleaned up before the next one starts.

## The cycle, step by step

### 1. Start from an up-to-date `main`

```sh
git switch main
git pull --ff-only          # take GitHub's main; refuses if local main has diverged
```

`--ff-only` ("fast-forward only") makes sure local `main` never gains commits of its own. If it refuses, local `main` has a commit that should not be there: stop and sort it out before continuing.

### 2. Create a branch for one topic

```sh
git switch -c <type>/<topic>      # for example: git switch -c docs/skeleton-adr-0001
```

Types: `feat`, `fix`, `docs`, `chore`, `ci`, `security`, `refactor`, `test`. One topic per branch: if the work splits into two ideas, it becomes two PRs.

### 3. Make the change and run the checks

Write the change, its tests and its documentation. Run the checks listed in [CONTRIBUTING.md](../CONTRIBUTING.md#commands), at least:

```sh
uv run pre-commit run --all-files
```

Before the PR is opened, the change gets a security review.

### 4. Review what changed

```sh
git status          # which files changed or are new
git diff            # the exact changes in tracked files
```

Check that nothing unexpected appears: no `.env` file, no dumps, no local notes, no editor or tool settings.

### 5. Stage by name and commit in small steps

```sh
git add <file> <file> ...        # name each file; never "git add ." or "git add -A"
git diff --staged                # last look at exactly what will be committed
git commit
```

Naming files keeps accidental files out of the history. Group files that belong to the same idea into one commit; a PR may contain several small commits.

**Commit message format:**

```text
<type>: <short summary, imperative, under ~70 characters>

Why the change is made and anything a reviewer should know.
Wrap lines at about 72 characters.

Co-Authored-By: <name> <email>     (when someone else, or an AI assistant, co-wrote it)
```

The git hooks run at this point. If one refuses the commit, fix the cause, stage again and commit again ([what each hook means](pre-commit.md#the-hooks-and-what-to-do-when-one-fails)). Never use `--no-verify`.

**Note:** pre-commit refuses to run while `.pre-commit-config.yaml` has unstaged changes. When a PR changes that file, stage it in the first commit.

### 6. Push the branch

```sh
git push -u origin <type>/<topic>     # first push of a new branch
git push                              # later pushes
```

Never push to `main`, and never use `--force` on a branch someone else uses. If you must rewrite your own branch's history, use `git push --force-with-lease`, which refuses when the remote has commits you have not seen.

### 7. Open the pull request

On GitHub, open a PR from the branch into `main`. The [template](../.github/pull_request_template.md) asks for every required section: Why, What, How to review, Risks, Security impact, Tests, Annexes used, Assumptions. Write "None" rather than deleting a section, and say when an AI assistant helped.

The PR text follows the same rule as tracked files: no real hostnames, addresses, network names or descriptions of unfixed weaknesses.

### 8. Review, fix, merge

- Automatic checks (CI) must pass.
- Review comments are fixed with new commits on the same branch (repeat steps 3 to 6); the PR updates itself.
- When everything is green and approved, merge on GitHub.

### 9. Clean up after the merge

```sh
git switch main
git pull --ff-only                              # local main now contains the merged work
git branch -d <type>/<topic>                    # delete the local branch
git push origin --delete <type>/<topic>         # delete it on GitHub (skip if GitHub already did)
git fetch --prune                               # forget remote branches that no longer exist
```

`git branch -d` only deletes a branch whose commits are already in `main`, so it is safe. After a **squash** or **rebase** merge it refuses with "not fully merged", because those merges create new commits and git cannot see the branch's own commits in `main`. Before forcing the deletion with `git branch -D <type>/<topic>`, check that nothing would be lost:

1. On GitHub, the PR shows **Merged**.
2. `git log --oneline origin/main..<type>/<topic>` lists the branch's commits: each one must appear in the PR's **Commits** tab. A commit that is not there was made after the merge and is not in `main`.

Then start the next topic at step 2.

## Things that must never happen

| Never | Why |
| --- | --- |
| Commit or push directly to `main` | `main` changes only through reviewed PRs; the local hooks refuse commits there and GitHub branch protection refuses pushes |
| `git add .` or `git add -A` | Picks up files nobody meant to commit |
| `git commit --no-verify` | Skips every hook, including the secret scan |
| `git push --force` on a shared branch | Rewrites history other people rely on |
| Commit a secret, even "for a minute" | A pushed secret is leaked: rotate it at its source first ([CONTRIBUTING.md](../CONTRIBUTING.md#security-rules)) |

## Quick reference

```sh
git switch main && git pull --ff-only          # 1. up to date
git switch -c <type>/<topic>                   # 2. branch
uv run pre-commit run --all-files              # 3. checks
git status && git diff                         # 4. review
git add <files> && git commit                  # 5. commit (by name)
git push -u origin <type>/<topic>              # 6. push
#                                                7-8. PR on GitHub, review, merge
git switch main && git pull --ff-only \
  && git branch -d <type>/<topic> \
  && git push origin --delete <type>/<topic> \
  && git fetch --prune                         # 9. clean up
```
