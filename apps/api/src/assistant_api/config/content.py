"""Checks on the text of an assistant settings file, applied to every text entry.

Purpose: three rules that hold for every text in a settings file, whatever the
entry, so a new entry is covered without anyone remembering to add it:

- **no secrets pasted by mistake** (ADR 0004, section 8);
- **no placeholders** except ``{retention_days}`` in the notice (section 5);
- **no invisible control characters** and no characters that reverse the
  reading direction, which could make a text shown to visitors or given to
  the model differ from what a reviewer sees ("Trojan Source").

Why it exists: unknown entries are refused by the models, but a secret can
still be pasted into an allowed text, such as the instructions. These checks
are a safety net; the secret scanner in the git hooks and CI stays the main
protection.

Must not: put a matched value into a problem description. Problems name the
entry and the kind of match only, because the value may be a secret.

Decision: docs/adr/0004-assistant-settings-file.md, sections 2, 5 and 8.
"""

import itertools
import re
from collections.abc import Iterator

#: The one placeholder allowed, only in ``notice.text``.
RETENTION_PLACEHOLDER = "{retention_days}"

_PLACEHOLDER = re.compile(r"\{[^{}]*\}")

# Characters that are invisible or change how a text is read, so a text could
# show one thing to a reviewer and give another to the model or a visitor:
# - control characters (Unicode category Cc) other than tab and line feed (YAML
#   writes every line break as a line feed, so a carriage return cannot be
#   legitimate here);
# - direction marks, embeddings, overrides and isolates (U+061C, U+200E-U+200F,
#   U+202A-U+202E, U+2066-U+2069): "Trojan Source";
# - zero-width and invisible formatting characters (U+200B-U+200D,
#   U+2060-U+2064, U+FEFF) and line/paragraph separators (U+2028, U+2029);
# - variation selectors (U+FE00-U+FE0F, U+E0100-U+E01EF) and Unicode tag
#   characters (U+E0000-U+E007F): models read them, screens do not show them,
#   and they can carry hidden text ("ASCII smuggling").
# Emoji remain allowed, written without variation selectors or joiners.
_FORBIDDEN_CHARACTERS = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff"
    "\ufe00-\ufe0f\U000e0000-\U000e007f\U000e0100-\U000e01ef]"
)

# Secret patterns, each with the name used in the problem description. Plain,
# bounded patterns: no nested repetition, so they run in linear time.
_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("a private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("a bearer token", re.compile(r"\bbearer\s+[A-Za-z0-9._~+/=-]{16,}", re.IGNORECASE)),
    (
        "a known key prefix",
        re.compile(
            r"\b(?:sk-[A-Za-z0-9_-]{16,}|(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}"
            r"|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|glpat-[A-Za-z0-9_-]{20,}"
            r"|xox[abeprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35})"
        ),
    ),
    # Bounded repeats keep this linear even on texts like "a.a.a.a...".
    (
        "a link containing a password",
        re.compile(r"\b[a-z][a-z0-9+.-]{0,20}://[^/\s:@]{1,256}:[^/\s@]{1,256}@"),
    ),
)

# Long unbroken runs of key-like characters, checked by _looks_random. Ordinary
# long words, hyphenated phrases, CamelCase names and version numbers do not
# qualify; tests pin down examples of both kinds.
_LONG_RUN = re.compile(r"[A-Za-z0-9+/=_-]{32,}")
_HEX_RUN = re.compile(r"[0-9A-Fa-f]{32,}")
_SEPARATORS = re.compile(r"[-_+/=]")
_MIN_RANDOM_PIECE_CHARS = 16
#: Random keys switch kind on roughly 6 neighbours in 10; words far less often.
_MIN_SWITCH_RATIO = 0.45
_DIGIT_GROUP = re.compile(r"[0-9]+")
_MIN_SCATTERED_CHARS = 24
_MIN_DIGIT_GROUPS = 3
_MIN_SCATTERED_SWITCH_RATIO = 0.40


def string_entries(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    """Yield every text in a validated settings structure, with its entry path.

    Args:
        value: A model dump (plain dicts, lists and values).
        path: The path so far, for example ``models[0]``.

    Yields:
        ``(path, text)`` pairs, for example ``("models[0].name", "...")``.
    """
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from string_entries(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from string_entries(item, f"{path}[{index}]")


def text_problems(path: str, text: str, *, notice: bool = False) -> list[str]:
    """Return the problems of one text, naming the entry but never the value.

    Args:
        path: The entry, for example ``prompt.system``.
        text: The text to check.
        notice: True for ``notice.text``, which must contain
            ``{retention_days}`` and may contain no other placeholder.

    Returns:
        One sentence per problem; empty if the text is fine.
    """
    problems: list[str] = []
    if not text.strip():
        problems.append(f"{path}: must contain visible text, not only spaces")
    if _FORBIDDEN_CHARACTERS.search(text):
        problems.append(
            f"{path}: contains an invisible control or text-direction character; remove it"
        )
    placeholders = _PLACEHOLDER.findall(text)
    if notice:
        if RETENTION_PLACEHOLDER not in placeholders:
            problems.append(f"{path}: must contain {RETENTION_PLACEHOLDER}")
        if any(found != RETENTION_PLACEHOLDER for found in placeholders):
            problems.append(f"{path}: only the placeholder {RETENTION_PLACEHOLDER} is allowed")
    elif placeholders:
        problems.append(f"{path}: placeholders such as {{name}} are not allowed here")
    problems.extend(
        f"{path}: looks like a secret ({kind}); remove it" for kind in secret_kinds(text)
    )
    return problems


def secret_kinds(text: str) -> list[str]:
    """Return the kinds of secret-looking content found in ``text`` (no values)."""
    kinds = [kind for kind, pattern in _SECRET_PATTERNS if pattern.search(text)]
    if any(_looks_random(run) for run in _LONG_RUN.findall(text)):
        kinds.append("a long random-looking string")
    return kinds


def _looks_random(run: str) -> bool:
    """Whether a long run of key-like characters looks like a key rather than words.

    A heuristic, measured rather than guessed (on 2,000 random keys of each
    size, standard and URL-safe base64): it catches about 99% of 32-byte keys
    and 96% of 24-byte ones, and none of the ordinary look-alikes in the tests
    (hyphenated titles, CamelCase names, dates, version numbers). It is a
    safety net behind the secret scanner, not a guarantee. Any sign is enough:

    - **hexadecimal** of 32 or more characters with both digits and letters
      (hashes and many API keys);
    - a **piece between separators** (``- _ + / =``) of 16 or more characters
      that mixes lowercase, uppercase and digits **and switches between them
      often** (random keys switch on most characters; words rarely do);
    - the run without separators, 24 or more characters, mixing all three
      kinds, with **digits scattered** in at least 3 groups (texts keep them
      together, as in "2026") and switching kind fairly often.
    """
    for hex_run in _HEX_RUN.findall(run):
        if re.search(r"[0-9]", hex_run) and re.search(r"[A-Fa-f]", hex_run):
            return True
    for piece in _SEPARATORS.split(run):
        if (
            len(piece) >= _MIN_RANDOM_PIECE_CHARS
            and _mixes_all_kinds(piece)
            and _switch_ratio(piece) >= _MIN_SWITCH_RATIO
        ):
            return True
    joined = _SEPARATORS.sub("", run)
    return (
        len(joined) >= _MIN_SCATTERED_CHARS
        and _mixes_all_kinds(joined)
        and len(_DIGIT_GROUP.findall(joined)) >= _MIN_DIGIT_GROUPS
        and _switch_ratio(joined) >= _MIN_SCATTERED_SWITCH_RATIO
    )


def _mixes_all_kinds(text: str) -> bool:
    return all(re.search(group, text) for group in ("[a-z]", "[A-Z]", "[0-9]"))


def _switch_ratio(piece: str) -> float:
    """Share of neighbouring characters of different kinds (lowercase, uppercase, digit)."""
    kinds = ["l" if c.islower() else "u" if c.isupper() else "d" for c in piece]
    switches = sum(1 for a, b in itertools.pairwise(kinds) if a != b)
    return switches / (len(piece) - 1)
