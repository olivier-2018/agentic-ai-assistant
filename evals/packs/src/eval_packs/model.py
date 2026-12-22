"""The evaluation-pack format and its validation (ADR 0002, section 2).

A pack is a folder with exactly three files:

- ``pack.json``: metadata (id, version, level, description, source, licence,
  whether it is private, and how it was made);
- ``documents.jsonl``: one document per line (``id``, ``title``, ``text``);
- ``items.jsonl``: one test case per line (``id``, ``question``, ``behaviour``,
  ``evidence``, ``must_include``, ``must_not_include``, ``notes``).

Evidence is a short **quote** that must appear word for word in its document,
not a passage number: the RAG milestone splits documents into passages of
varying size, and a retrieved passage counts as correct if it contains the
quote, whatever the passage size.

Security notes: pack files are untrusted (downloaded or generated). Every file
is read once, with a size cap, after refusing symbolic links and any extra
file; only known fields are accepted, with their types; NaN and Infinity are
refused. The fingerprint is computed from the same bytes that were validated,
so what is approved is exactly what is used. Nothing in a pack is executed.

Must not: decide whether a pack is approved (see ``approval``), or print pack
text (see ``display``).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: The four expected behaviours of the assistant (ADR 0002, section 2).
BEHAVIOURS = ("answer", "abstain", "decline", "refuse")
#: How a pack was made; "generated" packs record the model and the usage figures.
ORIGINS = ("hand-written", "public-dataset", "generated")
#: Exactly these files, in this order (the order also feeds the fingerprint).
PACK_FILES = ("pack.json", "documents.jsonl", "items.jsonl")
LEVELS = (0, 1, 2, 3)

#: Safety limits, not settings: a pack beyond them is not a test pack.
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_DOCUMENT_CHARS = 20_000
MAX_FIELD_CHARS = 2_000
MAX_LIST_ITEMS = 10
#: Ids are short and plain, so they are safe to show and to use as keys.
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")

_PACK_KEYS = {
    "id",
    "version",
    "level",
    "description",
    "source",
    "licence",
    "private",
    "origin",
    "generator",
}
_DOCUMENT_KEYS = {"id", "title", "text"}
_ITEM_KEYS = {
    "id",
    "question",
    "behaviour",
    "evidence",
    "must_include",
    "must_not_include",
    "notes",
}
_EVIDENCE_KEYS = {"doc", "quote"}


class PackError(ValueError):
    """A pack is missing, malformed or inconsistent; ``problems`` lists every reason."""

    def __init__(self, problems: list[str]) -> None:
        """Keep the full list, so the reviewer can fix everything in one go."""
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class PackMeta:
    """The contents of ``pack.json``."""

    id: str
    version: str
    level: int
    description: str
    source: str
    licence: str
    private: bool
    origin: str
    generator: str | None


@dataclass(frozen=True)
class Document:
    """One document of the pack's collection."""

    id: str
    title: str
    text: str


@dataclass(frozen=True)
class Evidence:
    """Where an answer is found: a quote that appears word for word in a document."""

    doc: str
    quote: str


@dataclass(frozen=True)
class Item:
    """One test case: a question and the behaviour expected from the assistant."""

    id: str
    question: str
    behaviour: str
    evidence: tuple[Evidence, ...]
    must_include: tuple[str, ...]
    must_not_include: tuple[str, ...]
    notes: str


@dataclass(frozen=True)
class Pack:
    """A validated pack, with the fingerprint of exactly the bytes that were read."""

    folder: Path
    meta: PackMeta
    documents: tuple[Document, ...]
    items: tuple[Item, ...]
    fingerprint: str


def fingerprint_of(contents: dict[str, bytes]) -> str:
    """SHA-256 over the three files' names and contents, in a fixed order.

    The folder's location is not part of it, so a pack can be moved out of
    quarantine after approval without a new review; one changed character in
    any file changes it.
    """
    outer = hashlib.sha256()
    for name in PACK_FILES:
        inner = hashlib.sha256(contents[name]).hexdigest()
        outer.update(f"{name}\0{inner}\n".encode())
    return outer.hexdigest()


def read_pack(folder: Path) -> Pack:
    """Read and validate a pack folder.

    Raises:
        PackError: listing every problem found (files, JSON, fields, consistency).
    """
    contents = _read_files(folder)
    problems: list[str] = []
    meta = _parse_meta(contents["pack.json"], problems)
    documents = tuple(
        doc
        for doc in (
            _parse_document(obj, where, problems)
            for obj, where in _json_lines(contents["documents.jsonl"], "documents.jsonl", problems)
        )
        if doc is not None
    )
    items = tuple(
        item
        for item in (
            _parse_item(obj, where, problems)
            for obj, where in _json_lines(contents["items.jsonl"], "items.jsonl", problems)
        )
        if item is not None
    )
    _check_consistency(documents, items, problems)
    if problems or meta is None:
        raise PackError(problems or ["pack.json: unreadable"])
    return Pack(folder, meta, documents, items, fingerprint_of(contents))


# --- files ------------------------------------------------------------------


def _read_files(folder: Path) -> dict[str, bytes]:
    if folder.is_symlink() or not folder.is_dir():
        raise PackError([f"{folder}: not a pack folder"])
    names = {entry.name for entry in folder.iterdir()}
    problems = [f"missing file: {name}" for name in PACK_FILES if name not in names]
    # Any other file is refused: nothing unreviewed may ride along with a pack.
    problems += [f"unexpected file: {name}" for name in sorted(names - set(PACK_FILES))]
    if problems:
        raise PackError(problems)
    contents: dict[str, bytes] = {}
    for name in PACK_FILES:
        data = _read_regular_file(folder / name)
        if data is None:
            problems.append(f"{name}: must be a regular file, not a link")
        elif len(data) > MAX_FILE_BYTES:
            problems.append(f"{name}: larger than {MAX_FILE_BYTES} bytes")
        else:
            contents[name] = data
    if problems:
        raise PackError(problems)
    return contents


def _read_regular_file(path: Path) -> bytes | None:
    """Read at most ``MAX_FILE_BYTES + 1`` bytes; None if the file is a link of any kind.

    Opened without following a symbolic link (``O_NOFOLLOW``) and checked on
    the open file itself, so nothing can be swapped in between the check and
    the read. A hard link (more than one name for the same file) is refused
    too: it could make a pack file share content with a file elsewhere.
    """
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError:
        return None  # a symbolic link (refused by O_NOFOLLOW) or unreadable
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            return None
        chunks: list[bytes] = []
        remaining = MAX_FILE_BYTES + 1
        while remaining > 0:
            chunk = os.read(descriptor, min(remaining, 1024 * 1024))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)
    finally:
        os.close(descriptor)


def _decode(data: bytes, name: str, problems: list[str]) -> str | None:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        problems.append(f"{name}: not valid UTF-8")
        return None


def _reject_constant(name: str) -> Any:
    # Python's JSON reader accepts NaN and Infinity, which are not valid JSON.
    raise ValueError(f"{name} is not allowed")


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    # A repeated key keeps only its last value in Python, while a person reading
    # the raw file, or another tool, may see the first: refuse the ambiguity.
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"repeated key {key!r}")
        result[key] = value
    return result


def _load_json(text: str, where: str, problems: list[str]) -> Any:
    try:
        return json.loads(text, parse_constant=_reject_constant, object_pairs_hook=_unique_keys)
    except ValueError as exc:
        problems.append(f"{where}: invalid JSON ({exc})")
        return None
    except RecursionError:
        # Deeply nested JSON would otherwise crash the tool instead of being refused.
        problems.append(f"{where}: JSON nested too deeply")
        return None


def _json_lines(data: bytes, name: str, problems: list[str]) -> list[tuple[Any, str]]:
    found_before = len(problems)
    text = _decode(data, name, problems)
    if text is None:
        return []
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()  # the final newline
    out: list[tuple[Any, str]] = []
    for number, line in enumerate(lines, start=1):
        where = f"{name} line {number}"
        if not line.strip():
            problems.append(f"{where}: empty line")
            continue
        value = _load_json(line, where, problems)
        if value is not None:
            out.append((value, where))
    if not out and len(problems) == found_before:
        problems.append(f"{name}: no entries")
    return out


# --- fields -----------------------------------------------------------------


def _object(
    value: Any, keys: set[str], required: set[str], where: str, problems: list[str]
) -> bool:
    if not isinstance(value, dict):
        problems.append(f"{where}: must be a JSON object")
        return False
    unknown = sorted(set(value) - keys)
    missing = sorted(required - set(value))
    if unknown:
        problems.append(f"{where}: unknown field(s) {', '.join(unknown)}")
    if missing:
        problems.append(f"{where}: missing field(s) {', '.join(missing)}")
    return not unknown and not missing


def _text(
    value: Any,
    field: str,
    where: str,
    problems: list[str],
    limit: int,
    empty: bool = False,
    multiline: bool = False,
) -> str:
    if not isinstance(value, str):
        problems.append(f"{where}: {field} must be text")
        return ""
    if not empty and not value.strip():
        problems.append(f"{where}: {field} must not be empty")
    if len(value) > limit:
        problems.append(f"{where}: {field} longer than {limit} characters")
    if not multiline and ("\n" in value or "\r" in value):
        # A line break in a one-line field could fake extra lines in the
        # review listing (for example a pretend item or fingerprint line).
        problems.append(f"{where}: {field} must be a single line")
    return value


def _identifier(value: Any, where: str, problems: list[str]) -> str:
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        problems.append(f"{where}: id must be lowercase letters, digits, '.', '_' or '-' (max 64)")
        return ""
    return value


def _texts(value: Any, field: str, where: str, problems: list[str]) -> tuple[str, ...]:
    if not isinstance(value, list) or len(value) > MAX_LIST_ITEMS:
        problems.append(f"{where}: {field} must be a list of at most {MAX_LIST_ITEMS} texts")
        return ()
    return tuple(_text(entry, field, where, problems, MAX_FIELD_CHARS) for entry in value)


def _parse_meta(data: bytes, problems: list[str]) -> PackMeta | None:
    text = _decode(data, "pack.json", problems)
    value = _load_json(text, "pack.json", problems) if text is not None else None
    if value is None or not _object(value, _PACK_KEYS, _PACK_KEYS, "pack.json", problems):
        return None
    where = "pack.json"
    level, private, origin, generator = (
        value["level"],
        value["private"],
        value["origin"],
        value["generator"],
    )
    if not isinstance(level, int) or isinstance(level, bool) or level not in LEVELS:
        problems.append(f"{where}: level must be one of {LEVELS}")
    if not isinstance(private, bool):
        problems.append(f"{where}: private must be true or false")
    if origin not in ORIGINS:
        problems.append(f"{where}: origin must be one of {', '.join(ORIGINS)}")
    if origin == "generated":
        _text(generator, "generator", where, problems, 100)
    elif generator is not None:
        problems.append(f"{where}: generator is only set for generated packs (else null)")
    return PackMeta(
        id=_identifier(value["id"], where, problems),
        version=_text(value["version"], "version", where, problems, 40),
        level=level if isinstance(level, int) else -1,
        description=_text(value["description"], "description", where, problems, MAX_FIELD_CHARS),
        source=_text(value["source"], "source", where, problems, MAX_FIELD_CHARS),
        licence=_text(value["licence"], "licence", where, problems, 200),
        private=bool(private),
        origin=str(origin),
        generator=generator if isinstance(generator, str) else None,
    )


def _parse_document(value: Any, where: str, problems: list[str]) -> Document | None:
    if not _object(value, _DOCUMENT_KEYS, _DOCUMENT_KEYS, where, problems):
        return None
    return Document(
        id=_identifier(value["id"], where, problems),
        title=_text(value["title"], "title", where, problems, MAX_FIELD_CHARS),
        text=_text(value["text"], "text", where, problems, MAX_DOCUMENT_CHARS, multiline=True),
    )


def _parse_item(value: Any, where: str, problems: list[str]) -> Item | None:
    if not _object(value, _ITEM_KEYS, _ITEM_KEYS - {"notes"}, where, problems):
        return None
    behaviour = value["behaviour"]
    if behaviour not in BEHAVIOURS:
        problems.append(f"{where}: behaviour must be one of {', '.join(BEHAVIOURS)}")
    raw_evidence = value["evidence"]
    evidence: list[Evidence] = []
    if not isinstance(raw_evidence, list) or len(raw_evidence) > MAX_LIST_ITEMS:
        problems.append(f"{where}: evidence must be a list of at most {MAX_LIST_ITEMS} entries")
    else:
        for entry in raw_evidence:
            if _object(entry, _EVIDENCE_KEYS, _EVIDENCE_KEYS, f"{where} evidence", problems):
                evidence.append(
                    Evidence(
                        doc=_identifier(entry["doc"], f"{where} evidence", problems),
                        quote=_text(entry["quote"], "quote", where, problems, MAX_FIELD_CHARS),
                    )
                )
    return Item(
        id=_identifier(value["id"], where, problems),
        question=_text(value["question"], "question", where, problems, MAX_FIELD_CHARS),
        behaviour=str(behaviour),
        evidence=tuple(evidence),
        must_include=_texts(value["must_include"], "must_include", where, problems),
        must_not_include=_texts(value["must_not_include"], "must_not_include", where, problems),
        notes=_text(
            value.get("notes", ""),
            "notes",
            where,
            problems,
            MAX_FIELD_CHARS,
            empty=True,
            multiline=True,
        ),
    )


# --- consistency ------------------------------------------------------------


def _check_consistency(
    documents: tuple[Document, ...], items: tuple[Item, ...], problems: list[str]
) -> None:
    for kind, ids in (("document", [d.id for d in documents]), ("item", [i.id for i in items])):
        # Counted in one pass: list.count per id would grow with the square of the size.
        duplicates = sorted(i for i, n in Counter(ids).items() if n > 1 and i)
        if duplicates:
            problems.append(f"duplicate {kind} id(s): {', '.join(duplicates)}")
    texts = {d.id: d.text for d in documents}
    for item in items:
        if item.behaviour == "answer" and not item.evidence:
            problems.append(f"item {item.id}: an answer item needs evidence")
        if item.behaviour != "answer" and item.evidence:
            problems.append(f"item {item.id}: only answer items have evidence")
        for ev in item.evidence:
            if ev.doc not in texts:
                problems.append(f"item {item.id}: evidence names unknown document {ev.doc}")
            elif ev.quote and ev.quote not in texts[ev.doc]:
                problems.append(f"item {item.id}: quote not found word for word in {ev.doc}")
