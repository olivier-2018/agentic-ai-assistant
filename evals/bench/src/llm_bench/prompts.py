"""Synthetic prompts of controlled length.

Purpose: build chat messages of roughly 300, 1000, 2000 or 3000 tokens, so the
benchmark shows how waiting time grows with prompt length on a CPU (the model
must read the whole prompt before writing).

Why synthetic, neutral text: no personal or non-public data may be sent; the
text only has to be ordinary English of a known size. Exact token counts depend
on the model's tokenizer, so lengths are approximate (about 4 characters per
English token); the real count is taken from the server's usage report.

Cache control: Ollama reuses the work done on an identical *opening* of a
prompt. A unique marker at the very start (``nonce``) defeats that reuse, so
both cases can be measured: "fresh" (every prompt new) and "repeated" (same
opening, as with an assistant's fixed instructions). In "repeated" mode a
second marker (``question_nonce``) just before the question keeps the end of
every prompt unique, as a visitor's new message would be; without it the server
could reuse the *whole* prompt and report an unrealistically short wait.
"""

from __future__ import annotations

#: Approximate characters per token for English text.
CHARS_PER_TOKEN = 4

#: Neutral paragraphs, repeated and numbered to reach the target length.
SAMPLE_PARAGRAPHS: tuple[str, ...] = (
    "A small software team maintains a website, an API and a database. They review "
    "every change in a pull request, run automatic checks, and deploy only after the "
    "checks pass. Releases happen weekly, and each release can be rolled back.",
    "The team measures how long pages take to load and how often requests fail. When "
    "a number gets worse, they look at recent changes first, then at the server's "
    "memory and processor use, and only then at the network.",
    "Documentation lives next to the code. Each important decision is written down "
    "with its reasons and the options that were not chosen, so new members can "
    "understand why the system looks the way it does.",
    "Backups run every night and are tested every month by restoring them to a "
    "separate machine. Old backups are deleted after a fixed period, because keeping "
    "data longer than promised would break the team's privacy commitments.",
    "Security updates are applied within a week. Passwords and keys are never stored "
    "in the code; they come from the environment when a program starts. Access to "
    "the servers is limited to the people who need it.",
    "When something breaks, the team writes a short report: what happened, how it was "
    "noticed, how it was fixed, and what will prevent it next time. The report blames "
    "no one; its purpose is to improve the system.",
)

SYSTEM_PROMPT = "You are a concise assistant. Answer in English, in plain language."
QUESTION = "Question: summarise the notes above in five short bullet points."


def build_messages(
    target_tokens: int, nonce: str | None = None, question_nonce: str | None = None
) -> list[dict[str, str]]:
    """Build a system and a user message totalling about ``target_tokens`` tokens.

    Args:
        target_tokens: approximate prompt size; at least 50.
        nonce: if given, placed at the very start of the prompt so its opening
            differs from every other prompt ("fresh" mode).
        question_nonce: if given, placed just before the question, so prompts
            that share their opening still differ at the end ("repeated" mode).

    Raises:
        ValueError: if ``target_tokens`` is below 50.
    """
    if target_tokens < 50:
        raise ValueError("target_tokens must be at least 50")
    system = SYSTEM_PROMPT if nonce is None else f"[run {nonce}] {SYSTEM_PROMPT}"
    question = QUESTION if question_nonce is None else f"[request {question_nonce}] {QUESTION}"
    budget = target_tokens * CHARS_PER_TOKEN - len(system) - len(question)
    notes: list[str] = []
    used = 0
    index = 0
    while used < budget:
        paragraph = SAMPLE_PARAGRAPHS[index % len(SAMPLE_PARAGRAPHS)]
        note = f"Note {index + 1}: {paragraph}"
        notes.append(note)
        used += len(note) + 2
        index += 1
    user = "Read the notes below and answer the question at the end.\n\n"
    user += "\n\n".join(notes) + "\n\n" + question
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]
