# ADR 0004: Assistant settings file

- **Status:** Accepted
- **Date:** 2026-12-29
- **Deciders:** repository owner
- **Related:** [ADR 0001](0001-foundational-decisions.md) (sections 9, 11, 12, 17, 18), [ADR 0002](0002-evaluation-strategy.md), [ADR 0003](0003-api-contract-v0.md) (`getInfo`, the message ceiling), [architecture](../architecture.md)

## Context

ADR 0001 (section 18) decided that assistants are defined by **validated configuration files first**, and that the admin UI (milestone M4) later reads and writes the same schema. Milestone M1 builds the runtime that runs an assistant, so the file's exact shape must be fixed now. Several facts it holds are also published: `getInfo` (ADR 0003) sends the name, the welcome message, the recording notice and the message limit to clients.

Terms used below:

- **YAML:** a text format for settings, readable by people, with long texts written naturally over several lines.
- **Schema:** a machine-readable description of what a valid file contains. Here it is generated from the code as a JSON Schema file, like `openapi.json` for the API.
- **Graph:** LangGraph's word for the chain of processing steps one message goes through (check the input, decide whether it is in scope, answer, check the output). It is not a chart.
- **Context window:** how many tokens a model can take in at once: instructions, recent conversation, the new message and the answer together.

Constraints:

- **No defaults in code** (owner's rule): every setting is written somewhere visible. Defaults for the environment live only in `.env.example`.
- **Public repository:** the files are tracked, so they hold no secrets, no real hostnames and nothing private.
- **Small models on a CPU:** limits on answer length, context and time protect a shared server.
- **Safety depends on the instructions reaching the model:** a prompt larger than the model's context window can be silently cut, starting with the instructions (section 7).
- **Models must be swappable** (ADR 0001, section 12), even during a conversation, without breaking it (section 7).
- **The file is input:** today the owner writes it; from M4 the admin UI does. It is validated as strictly as a request.

## Decision

Each assistant is described by **one YAML file**, `<id>.yaml`, validated by pydantic models in `apps/api/src/assistant_api/config/`. Every entry is required, unknown entries are refused, and every limit has a bound fixed in code. The real files are kept in a private repository (section 1); this repository tracks only the invented `assistants/example.yaml`. A JSON Schema generated from the models is published as `packages/contract/assistant.schema.json`, and a test fails if it drifts.

### 1. Where the files live: a private repository, and one public example

- One file per assistant, `<id>.yaml`. The `id` inside must equal the file name without `.yaml`, so a copied file cannot pretend to be another assistant.
- **The real files are private.** They live in a separate **private** repository, cloned into `assistants/private/` of this repository. That folder is ignored by git and refused by the git hooks even when forced (`git add -f`). This public repository holds no reference to the private one: no submodule, no address, no trace of when assistants change.
- **One public example**, `assistants/example.yaml`: an invented, generic assistant. It documents the format, and this repository's CI validates it on every PR.
- **The private repository has its own CI**, which checks out this public repository (no token needed) and validates every file with the `validate` command of section 9.
- **The server finds the files through an environment setting** (added to `.env.example` in M1). The container image never contains them; they are mounted at deployment.
- Changing a file means raising its `version`, validating it, and (from M1) restarting. From M4, the admin UI writes the same schema.

Why private (decided by the owner on 2026-12-29, after weighing the options):

- **Discretion:** the instructions, model choice and exact limits show what the owner builds and how it is tuned. A public file would publish every version permanently, git history included.
- **Less help to attackers:** exact instructions and guardrail wording make prompt-injection attempts easier to tailor, and exact limits tell an abuser the most each request can cost. This is not a break-in: the controls in code still apply, and the instructions are never treated as a secret or a security control (OWASP Top 10 for LLM Applications 2025, LLM07 "System Prompt Leakage"). There is simply no reason to give it away.
- **Client work:** an assistant built for a client can never be public, so a private mechanism is needed anyway.
- **What stays public anyway:** the display name, welcome message, recording notice, refusal texts and message limit, which every visitor sees through `getInfo` (ADR 0003).

A git submodule was considered and rejected: its `.gitmodules` file would publish the private repository's name and address, every update would add a public commit revealing when assistants change, and the public CI would need an access token for a private repository, which its rules forbid.

### 2. Reading the file safely

- **Size first:** a settings file over **32 KiB** is refused before it is parsed, so a huge or broken file cannot tie up memory and CPU. The text limits of section 3 add up to about 9,000 characters (with four suggestions), plus entry names and model profiles: about 12-20 KB for text in Latin letters, where accented letters take 2 bytes. Only a file at every maximum and written mostly in 4-byte characters (emoji) would exceed 32 KiB. It is unrelated to the 32 KiB limit on a chat request body in ADR 0003.
- **Safe YAML only:** PyYAML's safe loader, which builds only plain data (texts, numbers, lists, mappings), never Python objects.
- **No aliases:** YAML lets one part of a file refer to another (anchors `&` and aliases `*`). A small file can use them to expand into a huge one (the "billion laughs" attack), and they make a file harder to review. They are refused.
- **No repeated keys:** YAML would silently keep the last one, so a later line could override an earlier one unnoticed. They are refused.
- **One document, one mapping at the top.** YAML allows several documents in one file, separated by a line holding only `---`; a loader reading only the first would silently ignore the rest, so a file must hold exactly one. "Mapping" is YAML's name for a set of `name: value` entries: the top of the file must be one, not a list or a bare text.
- **Strict types:** YAML guesses types (`no` becomes false, `1.10` becomes the number 1.1). The models accept no conversion: a text entry must be written as text, a number as a number. A guessed type is an error, not a surprise.
- **Error messages name the entry and the rule, never the value**, since a value might be a secret pasted by mistake.

### 3. The entries

Every entry is required. Bounds are fixed in code as safety limits, not settings; a file outside them is refused by `validate` and, from M1, the server refuses to start with it.

| Entry | Type and bounds | Meaning |
| --- | --- | --- |
| `schema_version` | integer, only `1` | Which version of this format the file follows. A new format gets a new number and an ADR |
| `id` | the assistant id format of ADR 0003 | Which assistant; equals the file name |
| `version` | 1-32 letters, digits, `.`, `_`, `-` | This file's revision; reported to identified callers by `/version` |
| `display_name` | text, 1-80 characters | Shown to visitors |
| `welcome_message` | text, 1-500 characters | Shown before the first message |
| `locale` | `en` | The assistant's language (ADR 0003) |
| `notice.version` | the notice version format of ADR 0003 | Sent as `notice_ack_version` once accepted |
| `notice.text` | text, 1-2,000 characters, containing `{retention_days}` | The recording notice (section 5) |
| `graph` | `chat` | The processing steps (section 6) |
| `active_model` | the `profile` name of one entry of `models` | The model profile in use. Switching model is changing this one line |
| `models` | list of 1 to 10 model profiles, `profile` names unique | The models this assistant can run with, each with its own settings (below) |
| `models[].profile` | 1-32 lowercase letters, digits, `-` | The profile's name, used by `active_model` and recorded with every session |
| `models[].name` | 1-100 letters, digits, `.`, `_`, `:`, `/`, `-` | The model as the model server names it |
| `models[].temperature` | number, 0 to 1.5 | Creativity: lower is more predictable |
| `models[].top_p` | number, above 0, at most 1 | Another creativity control |
| `models[].max_output_tokens` | integer, 1 to 2,048, below `context_tokens` | Longest answer; protects the CPU |
| `models[].context_tokens` | integer, 512 to 32,768 | The model's context window (section 7) |
| `models[].first_token_timeout_s` | integer, 1 to 120 | Seconds to wait for the first word (ADR 0001, section 9 suggests 30) |
| `models[].stall_timeout_s` | integer, 1 to 120 | Seconds without a new word before the answer is stopped (ADR 0001 suggests 20) |
| `prompt.version` | 1-32 letters, digits, `.`, `_`, `-` | The instructions' revision, recorded with every session |
| `prompt.system` | text, 1-4,000 characters | The assistant's instructions. Sent with every request, and reading the prompt is the slow part on a CPU: 4,000 characters is about 1,000 tokens |
| `history.turns` | integer, 0 to 20 | How many past exchanges go into the prompt |
| `suggestions` | list of 0 to 4 items | Clickable starters shown below the welcome message (below) |
| `suggestions[].label` | text, 1-60 characters | The button's text |
| `suggestions[].text` | text, 1-300 characters | Placed in the message box when clicked, **never sent automatically** |
| `guardrails.max_message_chars` | integer, 1 to 2,000 | This assistant's message limit, at most the contract's ceiling; published as `max_message_chars` |
| `guardrails.refusal_text` | text, 1-500 characters | Said when a message is out of scope or unsafe |
| `guardrails.dont_know_text` | text, 1-500 characters | Said when the assistant has no grounded answer |

The suggested timeouts of ADR 0001 are written into each settings file (and into `assistants/example.yaml`), not into code.

**Suggestions** (proposed by the owner on 2026-12-29). A few starters help visitors begin, for example asking them to paste the main requirements of a job description, since visitors cannot upload files (section 6). Clicking one only fills the message box: the visitor edits it and sends it, so nothing is sent without a deliberate action, and an unedited suggestion is an ordinary message with the usual limit and checks. Many full job descriptions are longer than the 2,000-character message limit, which stays as it is (cost of reading on a CPU), so suggestions ask for the main points. Clients receive them from `getInfo`, which gains a `suggestions` field: a contract change (ADR 0003), so the contract becomes version 0.2.0 in this PR.

```yaml
suggestions:
  - label: Compare with a job description
    text: "Here are the main requirements of a job description: [paste them here]. How well does the profile match them?"
```

**Model profiles** (decided by the owner on 2026-12-29). Each profile groups one model with all of its own settings, because creativity settings, context window and speed all depend on the model. Several candidates can be kept ready, and switching between them (or back) is one line, `active_model`. Validation checks that `active_model` names an existing profile and that profile names are unique; unused profiles are validated too. This is the file form of the "model profiles" planned for the admin UI in M5, and lets the evaluations (ADR 0002) run one assistant with each profile.

```yaml
active_model: gemma4-e2b
models:
  - profile: gemma4-e2b
    name: assistant-gemma4-e2b
    temperature: 0.4
    top_p: 0.9
    max_output_tokens: 512
    context_tokens: 4096
    first_token_timeout_s: 30
    stall_timeout_s: 20
  - profile: qwen35-2b
    name: assistant-qwen3.5-2b
    # ... its own settings, every entry written out
```

Deliberately not now: profiles shared between assistants in a separate catalogue (useful once there are several assistants); automatic fallback to another profile when the active model fails (a visitor would silently get an untested model; if wanted later, it must be explicit, logged and evaluated); switching model during a conversation (section 7).

### 4. Deliberately not in the file

| Setting | Where instead | Why |
| --- | --- | --- |
| Secrets (service key, database passwords) and the model server's address | Environment or Docker secrets | Never in tracked files (ADR 0001, section 17) |
| Visitor limits, retention period | Environment; from M4 the admin UI (ADR 0001, sections 5 and 8) | One place to look; they belong to the deployment, not to one assistant |
| Allowed browser origins (`ALLOWED_ORIGINS`) | Environment, added to `.env.example` in M1 when the server reads it | A deployment detail, and real hostnames cannot be tracked. Only matters in standalone mode; portfolio mode is server-to-server |
| Document search (which collection, how many passages, score threshold) | Added to this file in M2, with `chat_with_documents` | Not needed before RAG |
| Tools and skills | No entry yet; principles in section 6; the first real tool gets its own ADR | No concrete tool exists yet; adding an entry later is an addition |

### 5. Placeholders in texts

- `notice.text` **must** contain `{retention_days}`. The server replaces it with the retention period from the environment when it sends the notice, so the notice can never state a different period from the one applied. A file without it is refused.
- **No other placeholder** (`{...}`) is allowed in any text. The server substitutes with a plain text replacement, never with Python's format strings, which can reach into objects.

### 6. The graph

- **`chat`** (now): check the input → decide whether it is in scope → answer → check the output.
- **`chat_with_documents`** (M2): the same, plus a search step that finds relevant passages in the assistant's documents and gives them to the model (RAG). Adding a value is an addition to the schema.
- **Documents come only from the owner** (decided on 2026-12-29): through ingestion (a command in M2, a page of the admin UI in M4). **Visitors cannot upload files.** They can paste text into a message, within the message limit and the same checks as any message, which covers short texts such as the main requirements of a job description. Uploads were rejected for now because parsing hostile PDF and Office files on the shared server (crashes, memory exhaustion, zip bombs, XML attacks), hidden instructions in documents (indirect prompt injection), the CPU cost of long documents, and storing other people's documents as personal data for the retention period all outweigh the benefit. A later, smaller step (plain-text uploads of a few KB, used only within the session) would need its own ADR, a contract change and a security review.
- **Visitor content never enters the shared document collection**, whatever is decided later: otherwise any visitor could change the answers everyone else gets (document poisoning).
- **The owner's documents are untrusted input too** during ingestion: no macros or embedded objects run, size and page limits apply (M2).
- Document formats are not a setting here. **Ingestion**, a separate command in M2, reads the documents, turns them into text passages and stores them for search; by the time a visitor asks, only passages remain. Requirement for M2: ingestion reads PDF, Word (`.docx`), PowerPoint (`.pptx`), Markdown, HTML and plain text.
- The model never chooses its own steps or tools (ADR 0001, sections 11 and 13).

**Tools and skills: principles for later** (decided by the owner on 2026-12-29; no entry in the file yet). A tool is a function the program runs on the model's behalf; a skill is a packaged set of extra instructions, sometimes with scripts.

1. **Tools are code in this repository:** reviewed in PRs, tested, scanned by CI, shipped in the read-only image. Tool code is never loaded from a folder installed by hand: it would run unreviewed and unscanned with the server's permissions, break the reproducible read-only image (ADR 0001, sections 16 and 17), and make the same settings file behave differently on each machine, so evaluations would no longer describe production.
2. **No side effects for public assistants** (ADR 0001, section 13): a prompt injection may make the model say something wrong, never do something.
3. **A settings file may later enable tools by name**, from the built-in list (for example `tools: [project_lookup]`). An unknown name is refused, never skipped silently.
4. **Private data, not private code:** a tool's data (for example a private list of projects) may live with the private settings (section 1).
5. **Tools start as steps placed in the chain by the code** (as document search is). Letting the model choose a tool needs evidence from evaluations (ADR 0002) that the chosen model does so reliably, and its own ADR.

### 7. The conversation does not depend on the model

Principles (set by the owner on 2026-12-29); the strategy and the details are decided in an M1 ADR, "Prompt building and context window", where they can be measured.

- **The conversation belongs to the session, not to a model.** The server stores it as text (ADR 0001, section 6) and rebuilds the prompt for every new message (instructions, recent messages, from M2 document passages, then the new message). The model keeps nothing between messages.
- **Changing the model never breaks a conversation,** including during a session: the next message's prompt is simply built for the newly active profile. Every message records which profile answered.
- **Windows of different sizes never break the system.** A larger window just lets more past messages fit; nothing needs padding. A smaller one needs a strategy for what is left out of the prompt: keeping the most recent messages, or summarising the older ones. Which one, and how, is the M1 ADR's decision. Messages left out of the prompt stay stored and visible to the visitor.
- **A mismatch is adjusted, never a reason to refuse to start.** With Ollama, a model's context window is set when the model is loaded (`num_ctx` in its Modelfile, for example 4,096 in `deploy/ollama/`); the OpenAI-compatible interface cannot change it per request (ADR 0001, section 12). The profile's `context_tokens` states the window the settings expect.
- **Safety requirement for the M1 design:** the instructions and the new message must never be silently cut. If the server believed the window to be larger than the one actually loaded, the model server would silently drop the start of the prompt, where the instructions and guardrail rules are. The M1 design must therefore build prompts that fit the window really in use, and make any cut visible in the traces.
- **Changing the model** means: create the model variant from a Modelfile; add a profile whose `name` and `context_tokens` match it; set `active_model` to that profile; raise `version`; validate; run the answer-quality evaluation (ADR 0002); then restart (M1) or switch in the admin UI (M4).

### 8. Content that looks like a secret is refused

Unknown entries are already refused, so there is no place for a key like `api_key`. Texts are also checked for things that look like secrets pasted by mistake: private key blocks, `Bearer` tokens, common key prefixes, links with a password in them, and long unbroken strings of random-looking characters. A match is refused, naming the entry but not the value. This is a safety net, not a guarantee: the secret scanner in the git hooks and CI remains the main protection.

### 9. The published schema

- `packages/contract/assistant.schema.json` (MIT, like the rest of the contract) is generated from the models by `uv run python -m assistant_api.config schema`, deterministic like `openapi.json`. A drift test compares it with the code.
- `uv run python -m assistant_api.config validate <file>` checks a settings file and reports every problem it finds.
- The admin UI (M4) and editors can use the schema; the server always validates with the models themselves.
- **Publishing it reveals nothing that matters** (confirmed by the owner on 2026-12-29). It holds the names, types and bounds of the entries, never their values; the values stay in the private repository (section 1). It is generated from code that is already public, so withholding it would hide nothing, and security must not depend on the secrecy of the design ("system security should not depend on the secrecy of the implementation or its components", NIST SP 800-123, section 2.4). Its bounds are ceilings, not an assistant's actual settings. It is useful to editors checking the private files, to the admin UI, and to anyone running the platform.

### 10. How it is verified

Every entry is tested, and a test makes sure it stays that way (agreed with the owner on 2026-12-29):

1. **One row per entry in a test table.** For each entry: missing is refused; a wrong type is refused, including YAML's guessed types (`"512"`, `512.0`, `true` for a number); both limits are accepted and the values just outside refused; for texts, exactly the maximum length is accepted, one more character and an empty text refused; for patterns, a valid example and several invalid ones (including a line break at the end); for lists, empty (where not allowed) and too long refused, exactly the maximum accepted.
2. **A completeness test** lists every entry of the models and fails if one has no row in the table, so an entry added later without tests breaks CI.
3. **Rules across entries**, each with an accepted and a refused case: `active_model` names an existing profile; profile names are unique; `max_output_tokens` is below `context_tokens`; `id` equals the file name; the notice contains `{retention_days}`; no other placeholder appears in any text.
4. **Reading the file:** too large, aliases, repeated keys, two documents, a list or a bare text at the top, not UTF-8, empty: each refused.
5. **Secret checks on every text entry:** each pattern is refused in each text; ordinary texts that look similar (a link without a password, a long ordinary word, a version number) are accepted; error messages never contain the value.
6. **The published pieces:** the drift test for `assistant.schema.json`, which must also be valid JSON Schema; `assistants/example.yaml` passes `validate`; both commands work and refuse bad input.
7. **The contract change:** `getInfo` publishes `suggestions`; `openapi.json` is regenerated and its drift test passes.
- `assistants/example.yaml` is validated in this repository's CI by a test; the real files are validated by the private repository's CI, so a broken edit cannot be merged in either.
- The drift test for `assistant.schema.json`.
- From M1: the server refuses to start with an invalid file; the tests for prompt building and model switching are defined by the M1 ADR (section 7).

### 11. Security summary

- **Parsing:** size checked first, safe loader, no aliases, no repeated keys, strict types. A hostile or broken file cannot build objects, exhaust memory or change meaning silently.
- **Content:** the real files are private and never in the public repository or the container image; secret-looking text is refused even there; error messages never echo values.
- **Limits:** answer length, context, timeouts and history are bounded in code, protecting the shared CPU even from a wrong file.
- **Instructions reach the model:** section 7 makes it a requirement of the M1 design that the instructions and the new message are never silently cut, whatever model is active.
- **Placeholders:** one allowed name, plain replacement, no format strings.
- **Not covered here:** what the instructions say. The owner reviews `prompt.system`, the notice and the refusal texts by hand; guardrails are measured with the evaluations (ADR 0002) and in the admin UI (M5).

### 12. Notes from implementation (added before this ADR was merged)

- **Invisible characters in texts are refused:** control characters other than tab and line feed; direction marks, embeddings, overrides and isolates ("Trojan Source"); zero-width and invisible formatting characters; line and paragraph separators; variation selectors and Unicode tag characters, which models read but screens do not show and which can carry hidden instructions ("ASCII smuggling"). Otherwise a text given to the model or shown to visitors could differ from what a reviewer sees. Accents and emoji are allowed; emoji are written without variation selectors or joiners.
- **The reader opens only ordinary files:** no symbolic links, no hard links (a second name for the same file), no folders, pipes or devices, checked on the open file itself, like the evaluation packs. A named pipe is opened without waiting, so it is refused at once.
- **Values YAML cannot build are clean problems:** a tag such as `!!int` on a non-number, an impossible date, an integer of thousands of digits, or nesting deep enough to exhaust Python's recursion limit gives one fixed sentence, never a crash or a Python error quoting the value. Names that are sets, dates or binary data are refused.
- **Names from the file are shown only if they look like ordinary entry names** (short, letters, digits and underscores, not secret-looking); otherwise they are described, never repeated. Tags and quoted parts of YAML's own messages are never repeated either.
- **A suggestion may not be longer than the assistant's message limit** (`guardrails.max_message_chars`), since it could never be sent.
- **The git hook matches `assistants/private/` case-insensitively.** It cannot see a whole nested repository staged as one entry (a "gitlink"); git warns when one is added, and a CI check refusing any gitlink is a follow-up for the M0a security verification.
- **The private repository's CI** checks out this public repository at a reviewed tag or commit, never a moving branch, and its validation job holds no secrets.
- **Errors never contain input,** not even pydantic's own error text (`hide_input_in_errors`), so logging a raw error cannot repeat a pasted secret.
- **`schema_version` is a strict integer bounded to exactly 1:** a fixed allowed value compares by equality, so it would have accepted `1.0`. Found by the entry tests.
- **The "random-looking string" check is measured, not guessed:** it catches about 99% of 32-byte keys and 96% of 24-byte keys (standard and URL-safe base64), and none of the ordinary look-alikes in the tests (hyphenated titles, CamelCase names, dates, version numbers). A test pins a catch rate of at least 98% on 1,000 fixed keys. It is a safety net; the secret scanner stays the main protection, and the private repository's CI should run it too.
- **One shared writer** (`assistant_api/publish.py`) writes both generated files (`openapi.json`, `assistant.schema.json`) with the same protections.
- **`jsonschema`** (MIT, already locked through `openapi-spec-validator`) is declared as a developer dependency for the schema-validity test.

## Alternatives considered

| Option | Why it was not chosen |
| --- | --- |
| TOML (read by Python without a new dependency) | Reads less naturally for long texts like instructions and notices; YAML was planned and approved. PyYAML's risks are handled by section 2 |
| JSON | No comments, and long texts are awkward to write and review |
| Real settings files tracked in this public repository | Publishes the instructions, model choice and limits permanently, gives prompt-injection attempts a head start, and cannot hold client assistants (section 1) |
| Private repository as a git submodule | Publishes the private repository's address and the timing of every change, and the public CI would need a token (section 1) |
| One model per file | Keeping several candidates ready, comparing them and switching back means rewriting the model entries each time |
| Parallel lists (`name: [a, b, c]`, `temperature: [x, y, z]`, …) | Each model's settings are matched only by position across seven lists; one misaligned edit silently gives a model another's settings, such as the wrong context window. Nothing says which model is in use |
| Visitors upload documents (PDF, Word, …) to the chat | Hostile-file parsing on the shared server, indirect prompt injection, CPU cost, and storing other people's documents as personal data; pasting text covers short texts (section 6) |
| Tool or skill code installed by hand in a private folder, used when present | Unreviewed, unscanned code running with the server's permissions; breaks the read-only, reproducible image; behaviour would differ silently between machines (section 6) |
| Settings as Python code | Code can do anything when loaded; settings must be data, and the admin UI must be able to write them |
| Settings only in the database from the start | Needs the admin UI first (M4); files are reviewable in PRs now |
| Defaults in the models for optional entries | Breaks the owner's rule; a missing entry should be an error, not a silent value |
| `allowed_origins` in the file | Real hostnames cannot be tracked, and it belongs to the deployment, not to one assistant |
| Python format strings (`str.format`) or a template engine for placeholders | Can reach object attributes or run logic; one plain replacement is enough |
| Tying the conversation to the model, or refusing to start when the windows differ | Changing the model must never break a conversation or the service; differences are adjusted for (section 7) |
| Trusting `context_tokens` blindly | A window larger than the one really loaded silently drops the instructions; the M1 design must build prompts for the window really in use (section 7) |

## Consequences

- **Positive:**
  - An assistant is fully described by one reviewed, validated file, kept private; adding a second assistant (or a client's) is adding a file to the private repository.
  - Mistakes fail loudly at validation, before any visitor is affected.
  - The admin UI (M4) has a ready schema to edit against.
- **Negative:**
  - PyYAML becomes a runtime dependency (verified and justified in this PR).
  - Every entry must be written out, even when the value is ordinary; each file is longer for it.
  - Two repositories to keep in step: a change of format here needs the private files updated, and the private CI catches files that no longer validate.
  - The context window is stated twice (Modelfile and settings file); the M1 design must cope with them differing.
- **Follow-up:**
  - This PR: `getInfo` gains `suggestions` (ADR 0003 contract 0.2.0; `openapi.json` regenerated, `docs/contract.md` updated).
  - Owner: create the private repository after the first real assistant file exists, clone it into `assistants/private/`, and add its CI (section 1).
  - M1: the environment setting naming the settings folder; mount the files at deployment, never copy them into the image; load the files at start-up and refuse to start on an invalid file; an ADR "Prompt building and context window" (section 7: what is left out when the window is smaller, keeping the most recent messages or summarising; how the window really in use is found and how a cut is made visible; model switching during a session); `ALLOWED_ORIGINS` in `.env.example`; record `version` and `prompt.version` with every session.
  - M2: `chat_with_documents` and the document-search entries; ingestion of PDF, Word, PowerPoint, Markdown, HTML and plain text.
  - M4: the admin UI edits the same schema; where edited settings are stored is decided then.
