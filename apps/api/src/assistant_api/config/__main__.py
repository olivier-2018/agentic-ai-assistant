"""Command line of the assistant settings: ``uv run python -m assistant_api.config``.

Two commands, run from the repository root:

- ``validate <file> [<file> ...]``: check settings files and print every
  problem, naming the entry and the rule, never a value.
- ``schema``: write packages/contract/assistant.schema.json from the code.
  Commit the file in the same PR; the drift test fails until you do.

Why it exists: the real settings files live in a private repository (ADR 0004,
section 1), whose CI runs ``validate``; the public example is validated by this
repository's tests.

Must not: write anywhere but packages/contract/assistant.schema.json (through
assistant_api.publish, which refuses symbolic links), or print file content.
"""

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from assistant_api.config.reader import SettingsError, read_settings
from assistant_api.config.schema import render_schema
from assistant_api.publish import publish_file

#: Where the schema is published, relative to the repository root.
SCHEMA_FILE = Path("packages") / "contract" / "assistant.schema.json"

USAGE = "usage: python -m assistant_api.config validate <file> [<file> ...] | schema"


def main(
    argv: Sequence[str] | None = None,
    *,
    cwd: Path | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Run a command.

    Args:
        argv: The arguments after the program name; defaults to ``sys.argv[1:]``.
        cwd: The repository root for ``schema``; defaults to the current directory.
        out: Where to report results; defaults to standard output.
        err: Where to report problems; defaults to standard error.

    Returns:
        0 when every file is valid or the schema was written; 1 when a file has
        problems; 2 for a wrong command or when the schema cannot be written.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    out = out or sys.stdout
    err = err or sys.stderr
    if args == ["schema"]:
        problem = publish_file(cwd or Path.cwd(), SCHEMA_FILE, render_schema())
        if problem is not None:
            print(f"error: {problem}", file=err)
            return 2
        print(f"wrote {SCHEMA_FILE}", file=out)
        return 0
    command, files = args[:1], args[1:]
    if command == ["validate"] and files:
        return _validate([Path(name) for name in files], out, err)
    print(USAGE, file=err)
    return 2


def _validate(paths: list[Path], out: TextIO, err: TextIO) -> int:
    failed = False
    for path in paths:
        try:
            settings = read_settings(path)
        except SettingsError as error:
            failed = True
            print(f"{path}: {len(error.problems)} problem(s)", file=err)
            for problem in error.problems:
                print(f"  - {problem}", file=err)
            continue
        print(f"{path}: valid (assistant {settings.id}, version {settings.version})", file=out)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
