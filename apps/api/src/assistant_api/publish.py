"""Write a generated file into the repository safely.

Purpose: the commands that publish generated files (``python -m
assistant_api.contract export`` for openapi.json, ``python -m
assistant_api.config schema`` for assistant.schema.json) write them through
this one function, so both get the same protections.

Why it exists: a generated file is written into the working tree of whatever
branch is checked out. A symbolic link committed on some branch, at the file or
its folder, could otherwise make the command overwrite a file elsewhere (for
example a shell profile). Writing to a temporary file and swapping it in means
a reader never sees half a file, and a link at the target is replaced, never
followed.

Must not: create folders, write outside the given repository root, or read
settings.

Decisions: docs/adr/0003-api-contract-v0.md (section 1),
docs/adr/0004-assistant-settings-file.md (section 9).
"""

import os
import tempfile
from pathlib import Path

#: Read and write for the owner, read for everyone else: an ordinary file.
PUBLISHED_FILE_MODE = 0o644


def publish_file(root: Path, relative: Path, text: str) -> str | None:
    r"""Write ``text`` to ``root / relative``, refusing anything unexpected.

    Args:
        root: The repository root (the command's current directory).
        relative: The file's path inside the repository, for example
            ``packages/contract/openapi.json``. Its folder must already exist.
        text: The complete file content, written as UTF-8 with ``\n`` line ends.

    Returns:
        None on success, otherwise a one-line reason for the refusal (the
        folder is missing, or the folder or file is a symbolic link).
    """
    folder = root / relative.parent
    target = root / relative
    if not folder.is_dir():
        return f"{relative.parent}/ not found: run this from the repository root"
    if folder.resolve() != root.resolve() / relative.parent or target.is_symlink():
        return f"{relative} or its folder is a symbolic link: refusing"
    _replace_file(target, text)
    return None


def _replace_file(target: Path, text: str) -> None:
    """Write ``text`` to a new file next to ``target``, then move it into place.

    ``os.replace`` swaps the directory entry itself: it never follows a link at
    ``target``, and readers see either the old file or the new one, never half.
    The temporary file is removed if anything fails.
    """
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=".publish.", suffix=".tmp")
    try:
        # mkstemp makes the file owner-only; a published file is ordinary. Set
        # on the open file itself, so it applies to exactly the file written.
        os.fchmod(handle, PUBLISHED_FILE_MODE)
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
