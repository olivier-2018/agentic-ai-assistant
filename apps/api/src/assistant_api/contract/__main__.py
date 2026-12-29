"""Command line of the contract: ``uv run python -m assistant_api.contract export``.

Purpose: write packages/contract/openapi.json from the code. Run it from the
repository root after any change to the contract, and commit the file in the
same PR; the drift test fails until you do.

Why it exists: the published file must be generated, never edited by hand
(ADR 0003, section 1).

Must not: write anywhere but packages/contract/openapi.json under the current
directory (assistant_api.publish refuses symbolic links there), create
folders, or read settings.
"""

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from assistant_api.contract.app import create_app
from assistant_api.contract.openapi import render_contract
from assistant_api.publish import publish_file

#: Where the document is published, relative to the repository root.
CONTRACT_FILE = Path("packages") / "contract" / "openapi.json"

USAGE = "usage: python -m assistant_api.contract export"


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
    problem = publish_file(cwd or Path.cwd(), CONTRACT_FILE, render_contract(create_app()))
    if problem is not None:
        print(f"error: {problem}", file=err)
        return 2
    print(f"wrote {CONTRACT_FILE}", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
