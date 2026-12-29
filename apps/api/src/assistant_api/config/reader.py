"""Read one assistant settings file safely and validate it.

Purpose: turn ``<id>.yaml`` into an ``AssistantSettings`` object, or into a list
of problems that name the entry and the rule but never a value.

Why it exists: a settings file is input. Today the owner writes it; from M4 the
admin UI does. YAML is a rich format with features that are dangerous or
confusing in settings, so the reader allows only the plain subset (ADR 0004,
section 2):

- **size first:** at most 32 KiB, read without following a symbolic link and
  only from a regular file with a single name (no hard links), checked on the
  open file itself so nothing can be swapped in between check and read;
- **UTF-8 only**;
- **PyYAML's safe loader**, which builds plain data only, never Python objects;
- **no anchors or aliases** (``&name``, ``*name``) and no merge keys (``<<``):
  aliases let a tiny file expand into a huge one ("billion laughs") and make a
  file harder to review;
- **no repeated keys:** YAML would silently keep the last one;
- **exactly one document**, whose top level is a mapping (``name: value``);
- the ``id`` inside equals the file name, so a copied file cannot pretend to be
  another assistant.

Where it fits: called by the ``validate`` command now and by the server at
start-up from M1 (which refuses to start on any problem).

Must not: write anything, follow links, or put file content into a problem
description beyond fixed entry names.

Decision: docs/adr/0004-assistant-settings-file.md.
"""

import os
import re
import stat
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError
from yaml.events import AliasEvent
from yaml.nodes import MappingNode, Node

from assistant_api.config.content import secret_kinds
from assistant_api.config.models import AssistantSettings

#: A settings file over this size is refused before it is parsed.
MAX_SETTINGS_BYTES = 32 * 1024
SETTINGS_SUFFIX = ".yaml"

_MERGE_TAG = "tag:yaml.org,2002:merge"
#: Entry names shown in problems: short and plain, like the real entries.
_ENTRY_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,40}")
#: Quoted parts of PyYAML's messages, which can contain text from the file.
_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
_MAX_PROBLEM_CHARS = 120
#: Numbers in a location are shown only as list positions; a larger number is
#: a name chosen by the file's author and is described instead.
_MAX_SHOWN_INDEX = 1000

# Errors PyYAML's safe constructors raise for values they cannot build (for
# example `!!int abc`, `!!bool abc`, a date such as 2026-02-30, an integer of
# thousands of digits, or nesting deep enough to exhaust Python's recursion
# limit). Their text can contain the value, so it is never shown.
_UNREADABLE_VALUE_ERRORS = (
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    AttributeError,
    OverflowError,
    RecursionError,
)


class SettingsError(Exception):
    """A settings file could not be read or is not valid.

    Attributes:
        problems: One sentence per problem, each naming the entry or the line,
            never a value from the file.
    """

    def __init__(self, problems: list[str]) -> None:
        """Keep the problems; the exception's text lists them, one per line."""
        self.problems = tuple(problems)
        super().__init__("\n".join(self.problems))


class _StrictSafeLoader(yaml.SafeLoader):
    """PyYAML's safe loader, without anchors, aliases, merge keys or repeated keys."""

    def compose_node(self, parent: Node | None, index: Node | int | None) -> Node:
        """Refuse an alias or an anchor before the node is built."""
        event = self.peek_event()  # type: ignore[no-untyped-call]
        if isinstance(event, AliasEvent) or getattr(event, "anchor", None) is not None:
            raise _RefusedError(
                event.start_mark, "anchors and aliases (&name, *name) are not allowed"
            )
        return super().compose_node(parent, index)

    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict[Any, Any]:
        """Refuse merge keys and repeated keys, then build the mapping as usual."""
        seen: set[object] = set()
        for key_node, _ in node.value:
            if key_node.tag == _MERGE_TAG:
                raise _RefusedError(key_node.start_mark, "merge keys (<<) are not allowed")
            key = self.construct_object(key_node, deep=True)
            # Only plain names (and numbers, refused later as unknown entries).
            # Sets, dates, binary data and the like are refused here, before
            # they can raise unexpected errors further on.
            if key is not None and not isinstance(key, (str, int, float)):
                raise _RefusedError(key_node.start_mark, "keys must be plain names")
            if key in seen:
                raise _RefusedError(key_node.start_mark, f"repeated key {entry_name(key)}")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


class _RefusedError(yaml.YAMLError):
    """A YAML feature this reader does not allow, with where it was found."""

    def __init__(self, mark: yaml.Mark | None, problem: str) -> None:
        super().__init__(problem)
        self.problem_mark = mark
        self.problem = problem


def read_settings(path: Path) -> AssistantSettings:
    """Read and validate one settings file.

    Args:
        path: The file, named ``<id>.yaml``.

    Returns:
        The validated settings.

    Raises:
        SettingsError: With every problem found. Problems in the YAML itself
            stop at the first one (the rest of the file cannot be trusted);
            problems in valid YAML are all reported.
    """
    if path.suffix != SETTINGS_SUFFIX:
        raise SettingsError([f"{path.name}: the file name must end in {SETTINGS_SUFFIX}"])
    raw = _read_capped(path)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise SettingsError(["the file is not valid UTF-8 text"]) from None
    data = _parse(text)
    try:
        settings = AssistantSettings.model_validate(data)
    except ValidationError as error:
        raise SettingsError(describe_errors(error)) from None
    if settings.id != path.stem:
        raise SettingsError([f"id: must equal the file name without {SETTINGS_SUFFIX}"])
    return settings


def describe_errors(error: ValidationError) -> list[str]:
    """Turn pydantic's errors into sentences that name entries, never values.

    pydantic's messages state the rule (for example "Input should be less
    than or equal to 1.5") without the input; the input itself is never used.
    """
    problems: list[str] = []
    for item in error.errors(include_input=False, include_url=False):
        location = _location(item["loc"])
        message = item["msg"].removeprefix("Value error, ")
        if not location:
            # Rules across entries: already "entry: sentence", one per line.
            problems.extend(message.splitlines())
            continue
        if item["type"] == "extra_forbidden":
            message = "unknown entry; check its spelling against the schema"
        elif item["type"] == "missing":
            message = "missing; every entry is required"
        elif item["type"].endswith("_type") and item["type"].startswith("string"):
            message = "must be text: put the value in quotes"
        problems.append(f"{location}: {message}")
    return problems


def _location(parts: tuple[int | str, ...]) -> str:
    location = ""
    for part in parts:
        if isinstance(part, int) and 0 <= part < _MAX_SHOWN_INDEX:
            # A position in a list (settings lists hold at most 10 items).
            location += f"[{part}]"
        else:
            name = entry_name(part)
            location += f".{name}" if location else name
    return location


def entry_name(name: object) -> str:
    """An entry name from the file, shown only if it looks like an ordinary name.

    A name the file's author chose could be anything, including a key pasted
    by mistake on a line ending in ``:``. It is shown only if it is short,
    plain (letters, digits, underscores, starting with a letter or ``_``) and
    does not look like a secret; otherwise it is described, never repeated.
    """
    if isinstance(name, str) and _ENTRY_NAME.fullmatch(name) and not secret_kinds(name):
        return name
    return "(an entry whose name is not shown)"


def _read_capped(path: Path) -> bytes:
    """Read at most ``MAX_SETTINGS_BYTES``; refuse links, special files and large files.

    ``O_NONBLOCK`` makes opening a named pipe return at once instead of waiting
    for a writer, so the ordinary-file check below can refuse it; ``O_NOCTTY``
    keeps a terminal device from becoming the process's controlling terminal.
    Neither changes how an ordinary file is read.
    """
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_NOCTTY", 0)
    )
    try:
        descriptor = os.open(path, flags)
    except OSError:
        raise SettingsError(["the file cannot be opened (missing, unreadable or a link)"]) from None
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise SettingsError(["the file must be an ordinary file with a single name"])
        data = os.read(descriptor, MAX_SETTINGS_BYTES + 1)
        # os.read may return less than asked; keep reading up to the cap.
        while len(data) <= MAX_SETTINGS_BYTES:
            more = os.read(descriptor, MAX_SETTINGS_BYTES + 1 - len(data))
            if not more:
                break
            data += more
    finally:
        os.close(descriptor)
    if len(data) > MAX_SETTINGS_BYTES:
        raise SettingsError([f"the file is larger than {MAX_SETTINGS_BYTES // 1024} KiB"])
    return data


def _parse(text: str) -> dict[str, Any]:
    """Parse one YAML document whose top level is a mapping."""
    loader = _StrictSafeLoader(text)
    try:
        node = loader.get_single_node()
        if node is None:
            raise SettingsError(["the file is empty"])
        if not isinstance(node, MappingNode):
            raise SettingsError(["the top of the file must be name: value entries"])
        data = loader.construct_document(node)
    except yaml.YAMLError as error:
        raise SettingsError([_yaml_problem(error)]) from None
    except _UNREADABLE_VALUE_ERRORS:
        raise SettingsError(
            [
                "YAML: a value could not be read; check tags such as !!int, dates, very long "
                "numbers and deep nesting"
            ]
        ) from None
    finally:
        loader.dispose()
    if not isinstance(data, dict):  # pragma: no cover - a mapping node always builds a dict
        raise SettingsError(["the top of the file must be name: value entries"])
    return data


def _yaml_problem(error: yaml.YAMLError) -> str:
    """Where and what, from PyYAML's error, without quoting the file's content.

    Our own refusals carry fixed sentences. A constructor error (an unknown or
    unsafe tag) is described in a fixed sentence, because PyYAML's text quotes
    the tag. Other messages keep PyYAML's wording with every quoted part
    replaced by ``'...'``, printable ASCII only, bounded in length.
    """
    mark = getattr(error, "problem_mark", None)
    if isinstance(error, _RefusedError):
        problem = error.problem
    elif "expected a single document" in str(error):
        problem = "the file must contain exactly one document (no --- separator)"
    elif isinstance(error, yaml.constructor.ConstructorError):
        problem = "this tag (!name) or value is not allowed"
    else:
        problem = _QUOTED.sub("'...'", str(getattr(error, "problem", None) or "not valid YAML"))
        problem = re.sub(r"[^\x20-\x7e]", "?", problem)[:_MAX_PROBLEM_CHARS]
    where = f"line {mark.line + 1}, column {mark.column + 1}: " if mark is not None else ""
    return f"YAML: {where}{problem}"
