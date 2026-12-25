"""Command line of the contract: ``uv run python -m assistant_api.contract export``.

Purpose: write packages/contract/openapi.json from the code. Run it from the
repository root after any change to the contract, and commit the file in the
same PR; the drift test fails until you do.

Why it exists: the published file must be generated, never edited by hand
(ADR 0003, section 1).

Must not: write anywhere but packages/contract/openapi.json under the current
directory (it refuses symbolic links there), create folders, or read settings.
"""

import os
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from assistant_api.contract.app import create_app
from assistant_api.contract.openapi import render_contract

#: Where the document is published, relative to the repository root.
CONTRACT_FILE = Path("packages") / "contract" / "openapi.json"

USAGE = "usage: python -m assistant_api.contract export"

#: Read and write for the owner, read for everyone else: an ordinary file.
_PUBLISHED_FILE_MODE = 0o644


def main(
    argv: Sequence[str] | None = None,
    *,
    cwd: Path | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Run the command.

    Args:
        argv: The arguments after the program name; defaults to ``sys.argv[1:]``.
        cwd: The repository root; defaults to the current directory (tests pass
            a temporary one).
        out: Where to report success; defaults to standard output.
        err: Where to report problems; defaults to standard error.

    Returns:
        0 on success, 2 for a wrong command, when not run from the repository
        root (no ``packages/contract/`` folder there), or when the folder or
        the file is a symbolic link.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    out = out or sys.stdout
    err = err or sys.stderr
    if args != ["export"]:
        print(USAGE, file=err)
        return 2
    root = cwd or Path.cwd()
    folder = root / CONTRACT_FILE.parent
    target = root / CONTRACT_FILE
    if not folder.is_dir():
        print(
            f"error: {CONTRACT_FILE.parent}/ not found: run this from the repository root", file=err
        )
        return 2
    # A symbolic link, committed on some branch, could otherwise make this
    # command overwrite a file elsewhere (for example a shell profile).
    if folder.resolve() != root.resolve() / CONTRACT_FILE.parent or target.is_symlink():
        print(f"error: {CONTRACT_FILE} or its folder is a symbolic link: refusing", file=err)
        return 2
    _replace_file(target, render_contract(create_app()))
    print(f"wrote {CONTRACT_FILE}", file=out)
    return 0


def _replace_file(target: Path, text: str) -> None:
    """Write ``text`` to a new file next to ``target``, then move it into place.

    ``os.replace`` swaps the directory entry itself: it never follows a link at
    ``target``, and readers see either the old file or the new one, never half.
    The temporary file is removed if anything fails.
    """
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=".openapi.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        # mkstemp makes the file owner-only; a published file is ordinary.
        os.chmod(temporary, _PUBLISHED_FILE_MODE)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    sys.exit(main())
