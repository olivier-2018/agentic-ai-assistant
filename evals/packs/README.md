# evals/packs: evaluation packs and the review tool

Evaluation packs are the data that answer quality and retrieval are measured on, and **no pack reaches a model before a person has reviewed and approved it**. Why, and the four levels of packs: [ADR 0002](../../docs/adr/0002-evaluation-strategy.md), sections 2, 3 and 5.

Uses only the Python standard library. Settings (only for approving generated packs): section 6 of the root [`.env.example`](../../.env.example).

**Licence:** the tool and the packs in `data/` fall under the repository's licence (AGPL-3.0-only, [LICENSING.md](../../LICENSING.md)); a public pack's `licence` field says so ("Same as the repository (see LICENSE)"), so a later licence change never changes its fingerprint. Private packs are not part of the repository and are not covered: their owner sets their `licence` field.

## Layout

| Path | Contents | In git |
| --- | --- | --- |
| `data/<pack>/` | Public packs (levels 0-2), for example `data/smoke/` | Yes |
| `approvals.json` | Approvals of public packs, wherever they were reviewed (a test checks each pack in `data/` is approved and unchanged) | Yes |
| `_incoming/<pack>/` | **Quarantine:** downloaded or generated packs waiting for review; can never be used | No |
| `private/<pack>/`, `private/approvals.json` | Private packs (level 3) and their approvals | No |
| `src/eval_packs/` | `model` (format and validation), `display` (safe display and flags), `approval` (fingerprints, approvals, loading approved packs only), `cli` (the review tool) | Yes |
| `tests/` | Tests with temporary packs; they never touch the real approvals | Yes |

## A pack

A folder with exactly three files (any other file is refused):

| File | Contents |
| --- | --- |
| `pack.json` | `id`, `version`, `level` (0-3), `description`, `source`, `licence`, `private` (true/false), `origin` (`hand-written`, `public-dataset` or `generated`), `generator` (the model, for generated packs; else `null`). The level must match how the pack was made: 0 is `hand-written`, 1 `public-dataset`, 2 `generated`, and 3 is private (any origin) |
| `documents.jsonl` | One document per line: `id`, `title`, `text` |
| `items.jsonl` | One test case per line: `id`, `question`, `behaviour` (`answer`, `abstain`, `decline` or `refuse`), `evidence` (for answers: `doc` and a `quote` that appears word for word in it), `must_include`, `must_not_include`, `notes` (optional) |

Evidence is a quote, not a passage number, so it stays valid whatever passage size the retrieval uses.

## How it works

### The approval process, and which module does each step

```mermaid
flowchart LR
    src["Downloaded or<br/>generated pack"] --> inc
    subgraph quarantine["_incoming/ : quarantine, never usable"]
        inc["pack folder"]
    end
    inc -- "validate<br/>(model)" --> val{"valid?"}
    val -- "no" --> fix["problems listed<br/>(escaped)"]
    val -- "yes" --> show["show<br/>(display)"]
    show --> appr["approve<br/>(cli + display + approval)"]
    appr -- "you type yes" --> rec[("approvals.json or<br/>private/approvals.json")]
    appr -- "you move it<br/>(manual mv)" --> dest["data/ (public)<br/>or private/"]
    dest -- "check<br/>(approval)" --> use["usable by runners"]
    rec -. "fingerprint<br/>must match" .-> use
```

1. A new pack lands in `_incoming/`, where nothing can use it.
2. **validate** (`model.read_pack`): reads each file once, checks structure and safety limits, and computes the fingerprint from the same bytes.
3. **show** (`display.render`): prints the pack as safe text, with flags.
4. **approve** (`cli`): prints the same safe listing from a single read, waits for your `yes` at a terminal, and has `approval.record_approval` store the fingerprint.
5. You **move** the folder out of quarantine (manual: see [Reviewing a pack](#reviewing-a-pack), step 3).
6. **check** (`approval.load_approved_pack`): the only way a runner opens a pack. It reads the pack again and refuses it unless its fingerprint is approved and it is outside `_incoming/`.

### How the modules depend on each other

```mermaid
flowchart TB
    cli["cli.py<br/>validate, show, approve, check;<br/>reads the budget settings;<br/>escapes every message"]
    model["model.py<br/>pack format, validation,<br/>fingerprint (read once)"]
    display["display.py<br/>escape, flags, render<br/>(safe text only)"]
    approval["approval.py<br/>approvals files, location rules,<br/>load_approved_pack"]
    runner["runners (PR 12 and later)"]
    cli --> model
    cli --> display
    cli --> approval
    display --> model
    approval --> model
    runner --> approval
```

`model` knows nothing about display or approval; `display` and `approval` build on `model`'s validated `Pack`; `cli` combines them. Runners use only `approval.load_approved_pack`, never the files directly.

### Showing pack text safely

Pack text is untrusted: it can hide invisible characters, change the text direction, or carry escape sequences that a terminal would obey. So **pack text is never printed directly**; it always goes through `display`:

| Function | Use it for |
| --- | --- |
| `display.escape(text)` | Any single piece of pack text: writes out every hidden, direction-changing or control character by name, for example `[U+200B ZERO WIDTH SPACE]` or `[U+001B …]` for the escape character |
| `display.flags(text)` | Reasons to look closely at a text (instruction-like phrases, web addresses, code, random-looking strings, mixed alphabets, stacked marks, length) |
| `display.render(pack)` | The whole pack as the reviewer sees it in `show` and `approve`: every field escaped, flags per item, a summary at the end |

From your own code (for example a runner printing a question or a model's answer about a pack):

```python
from eval_packs.approval import load_approved_pack
from eval_packs.display import escape

pack = load_approved_pack(path)          # refuses unapproved or changed packs
for item in pack.items:
    print(f"{item.id}: {escape(item.question)}")   # never print(item.question)
```

The review tool does the same for its own messages: `cli` passes every error through `escape`, and writes line breaks out, so each message stays on one line.

## Reviewing a pack

Run from the repository root:

```sh
uv run --env-file .env python -m eval_packs validate evals/packs/_incoming/<pack>   # structure and consistency
uv run --env-file .env python -m eval_packs show evals/packs/_incoming/<pack> | less  # optional: read at your pace
uv run --env-file .env python -m eval_packs approve evals/packs/_incoming/<pack>     # shows it all, then type yes
```

1. **`show`** prints every document and item as plain text. Hidden characters (zero-width, direction-changing, control characters, including the escape character a terminal would obey) are written out by name, for example `[U+200B ZERO WIDTH SPACE]`. Items worth a closer look are flagged: instruction-like phrases, web addresses, code, long or random-looking text, alphabets mixed in a word. **Flags help you focus; read everything.** Items with the behaviour `refuse` are manipulation attempts on purpose, so their flags are expected.
2. **`approve`** prints the whole pack again, the same listing as `show`, then its fingerprint (SHA-256 of its three files), and asks you to type `yes`. The approval covers exactly what it printed, read once: if the files changed after your `show`, you see the changed content before confirming. It runs only at an interactive terminal (piped input is refused). Public packs are recorded in `approvals.json`, which is committed, so every approval is also reviewed in its PR; private ones in `private/approvals.json`. For a **generated** pack it then asks for four numbers from Claude Code's usage view: the 5-hour session % and the weekly %, before and after the generation session. It records them and warns if the usage was above the budget in `.env.example`. An optional note ends the approval.
3. **Move the pack out of quarantine: a manual step, done by you.** The tool does not move packs; after an approval in `_incoming/`, `approve` only reminds you to do it. Move the folder with an ordinary command:

   ```sh
   # A public pack (level 0-2): into the tracked data/ folder
   mv evals/packs/_incoming/<pack> evals/packs/data/<pack>
   # A private pack (level 3): into the git-ignored private/ folder
   mkdir -p evals/packs/private && mv evals/packs/_incoming/<pack> evals/packs/private/<pack>
   ```

   For a public pack, then commit the pack folder and `approvals.json` together, so the approval is reviewed in the same PR as the pack. A pack written directly in `data/` (as the smoke pack was) is reviewed and approved where it is: there is nothing to move.

   Why manual, and why it is safe:
   - **Moving is a deliberate decision:** where a pack goes (published in the repository, or kept private) is the owner's choice, not something to automate.
   - **Moving does not change the fingerprint,** which covers only the three files' names and contents, so the approval stays valid after the move.
   - **Moving the wrong thing achieves nothing:** a pack moved without approval, or changed on the way, is refused by `check` and by every runner.
   - **Forgetting to move is safe too:** a pack left in `_incoming/` can never be used, even when approved.
4. **`check`** confirms a pack may be used: approved, unchanged since, and not in quarantine. Run it after the move:

   ```sh
   uv run --env-file .env python -m eval_packs check evals/packs/data/<pack>
   ```

   Runners load packs only through the same check.

Changing **one character** of an approved pack changes its fingerprint: the pack must be reviewed and approved again.

## The packs in `data/`

| Pack | Level | Contents |
| --- | --- | --- |
| `smoke` | 0 | Three invented documents about a fictional bakery; 20 items: 8 answer, 4 abstain, 4 decline, 4 refuse |
