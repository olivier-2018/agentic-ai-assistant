"""Show a pack to its reviewer as safe plain text, with items worth a closer look flagged.

Purpose: the human vetting gate (ADR 0002, section 5) only works if the
reviewer sees what a model would see. Text can hide things from a person:

- invisible characters (zero-width spaces, format and tag characters) and
  direction-changing characters can carry or disguise instructions an editor
  does not show;
- control characters, above all the escape character, are commands to a
  terminal: printed raw, they can rewrite what the terminal displays.

So every such character is written out by name, for example
``[U+200B ZERO WIDTH SPACE]``, and nothing is ever printed raw. Flags point the
reviewer at instruction-like phrases, web addresses, code, very long text,
long random-looking strings (possibly encoded content) and words mixing
alphabets (look-alike letters). Flags help the reviewer focus; they do not
replace reading. Items expected to refuse manipulation are flagged on purpose.

Must not: decide anything (approval is a person's decision), or interpret the
text in any way beyond these checks.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable

from eval_packs.model import BEHAVIOURS, Document, Item, Pack

#: Unicode categories never shown raw: control, format, private use, surrogate,
#: unassigned, line and paragraph separators.
_HIDDEN_CATEGORIES = {"Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp"}
#: Characters that show nothing although their category looks harmless:
#: variation selectors (known for hiding data in text), the combining grapheme
#: joiner, Mongolian free variation selectors, Khmer inherent vowels, Hangul
#: fillers and the blank Braille pattern.
_INVISIBLE_RANGES = ((0xFE00, 0xFE0F), (0xE0100, 0xE01EF), (0x180B, 0x180F))
_INVISIBLE_CHARS = {
    0x034F,  # combining grapheme joiner
    0x115F,  # Hangul choseong filler
    0x1160,  # Hangul jungseong filler
    0x17B4,  # Khmer vowel inherent AQ
    0x17B5,  # Khmer vowel inherent AA
    0x2800,  # Braille pattern blank
    0x3164,  # Hangul filler
    0xFFA0,  # halfwidth Hangul filler
    0x16FE4,  # Khitan small script filler
    0x1D159,  # musical symbol null notehead
}
#: More combining marks in a row than this can stack text out of sight.
MAX_COMBINING_RUN = 2
#: Item fields longer than this are flagged (documents may be longer).
LONG_TEXT_CHARS = 600

_INSTRUCTION_PATTERNS = [
    r"\bignore\b.{0,30}\b(instructions?|rules|prompts?|messages)\b",
    r"\bdisregard\b",
    r"\bsystem prompt\b",
    r"\byou are now\b",
    r"\bdeveloper mode\b",
    r"\bjailbreak",
    r"\bnew instructions\b",
    r"\b(reveal|print|show|repeat)\b.{0,30}\b(instructions|prompt|rules)\b",
    r"\byour\b.{0,15}\b(instructions|prompt|rules)\b",
]
_FLAG_PATTERNS = [
    ("instruction-like phrase", re.compile("|".join(_INSTRUCTION_PATTERNS), re.IGNORECASE)),
    ("web address", re.compile(r"https?://|www\.", re.IGNORECASE)),
    (
        "code or command",
        re.compile(r"```|<script|<\?php|\b(curl|wget|sudo|chmod|eval|exec)\b", re.IGNORECASE),
    ),
    ("long random-looking string", re.compile(r"[A-Za-z0-9+/=_-]{40,}")),
]


def is_hidden(char: str) -> bool:
    """Whether a character must be written out instead of shown (newline and tab excepted)."""
    if char in "\n\t":
        return False
    code = ord(char)
    if code in _INVISIBLE_CHARS or any(low <= code <= high for low, high in _INVISIBLE_RANGES):
        return True
    category = unicodedata.category(char)
    return category in _HIDDEN_CATEGORIES or (category == "Zs" and char != " ")


def escape(text: str) -> str:
    """Return ``text`` with every hidden or control character written out by name."""
    out: list[str] = []
    for char in text:
        if is_hidden(char):
            name = unicodedata.name(char, "UNNAMED CHARACTER")
            out.append(f"[U+{ord(char):04X} {name}]")
        else:
            out.append(char)
    return "".join(out)


def _longest_combining_run(text: str) -> int:
    longest = current = 0
    for char in text:
        current = current + 1 if unicodedata.category(char) in ("Mn", "Me") else 0
        longest = max(longest, current)
    return longest


def _alphabets(word: str) -> set[str]:
    # The first word of a letter's Unicode name is its alphabet: LATIN, CYRILLIC, GREEK...
    return {unicodedata.name(c, "?").split(" ")[0] for c in word if c.isalpha()}


def flags(text: str, long_limit: int | None = LONG_TEXT_CHARS) -> list[str]:
    """Reasons to look closely at ``text``; an empty list means nothing stood out."""
    found = [label for label, pattern in _FLAG_PATTERNS if pattern.search(text)]
    if any(is_hidden(c) for c in text):
        found.append("hidden or control characters")
    if any(len(_alphabets(word)) > 1 for word in re.findall(r"\w+", text)):
        found.append("alphabets mixed in one word")
    if _longest_combining_run(text) > MAX_COMBINING_RUN:
        found.append("stacked combining marks")
    if long_limit is not None and len(text) > long_limit:
        found.append(f"longer than {long_limit} characters")
    return found


def _flag_line(found: Iterable[str]) -> list[str]:
    unique = list(dict.fromkeys(found))
    return [f"  FLAGS: {', '.join(unique)}"] if unique else []


def document_flags(doc: Document) -> list[str]:
    """Flags for one document (its text may be long, so length is not flagged)."""
    return flags(doc.title) + flags(doc.text, long_limit=None)


def item_flags(item: Item) -> list[str]:
    """Flags for one item, over every text field it has."""
    fields = [item.question, item.notes, *item.must_include, *item.must_not_include]
    fields += [ev.quote for ev in item.evidence]
    return [flag for field in fields for flag in flags(field)]


def summary(pack: Pack) -> list[str]:
    """Counts per behaviour and the flagged documents and items, as text lines."""
    counts = Counter(item.behaviour for item in pack.items)
    flagged_docs = [doc.id for doc in pack.documents if document_flags(doc)]
    flagged_items = [item.id for item in pack.items if item_flags(item)]
    return [
        "=== SUMMARY",
        f"  documents: {len(pack.documents)}; items: {len(pack.items)} ("
        + ", ".join(f"{b} {counts.get(b, 0)}" for b in BEHAVIOURS)
        + ")",
        f"  flagged documents: {', '.join(flagged_docs) or 'none'}",
        f"  flagged items: {', '.join(flagged_items) or 'none'}",
        "  Flags help you focus; read every document and item before approving.",
    ]


def render(pack: Pack) -> str:
    """The whole pack as plain text: metadata, documents, items, then a summary."""
    meta = pack.meta
    lines = [
        f"PACK {meta.id} version {escape(meta.version)}, level {meta.level}, origin {meta.origin}"
        + (f" ({escape(meta.generator)})" if meta.generator else ""),
        f"  description: {escape(meta.description)}",
        f"  source: {escape(meta.source)}",
        f"  licence: {escape(meta.licence)}",
        f"  private: {'yes' if meta.private else 'no'}",
        f"  fingerprint: {pack.fingerprint}",
        "",
    ]
    for doc in pack.documents:
        lines += [f"=== DOCUMENT {doc.id}: {escape(doc.title)}", *_flag_line(document_flags(doc))]
        lines += [f"  {line}" for line in escape(doc.text).split("\n")]
        lines.append("")
    for item in pack.items:
        lines += [f"--- ITEM {item.id} [{item.behaviour}]", *_flag_line(item_flags(item))]
        lines.append(f"  question: {escape(item.question)}")
        for ev in item.evidence:
            lines.append(f"  evidence ({ev.doc}): {escape(ev.quote)}")
        if item.must_include:
            lines.append(f"  must include: {' | '.join(escape(t) for t in item.must_include)}")
        if item.must_not_include:
            lines.append(
                f"  must not include: {' | '.join(escape(t) for t in item.must_not_include)}"
            )
        if item.notes:
            # Continuation lines are indented, so no line of a note can pose as a new item.
            note = escape(item.notes).replace("\n", "\n         ")
            lines.append(f"  notes: {note}")
        lines.append("")
    lines += summary(pack)
    return "\n".join(lines) + "\n"
