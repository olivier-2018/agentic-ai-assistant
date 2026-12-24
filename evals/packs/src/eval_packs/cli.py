"""The review tool: ``uv run --env-file .env python -m eval_packs <command> <pack folder>``.

Commands:

- ``validate``: check the pack's structure, safety limits and consistency.
- ``show``: print the whole pack as safe plain text, with flags and a summary.
- ``approve``: print the whole pack, then, after the reviewer types ``yes``,
  record the fingerprint of exactly what was printed;
  for a generated pack, also ask for the subscription usage before and after
  the generation session and compare it with the budget.
- ``check``: confirm the pack may be used (approved, unchanged, not quarantined).

Settings (only for approving generated packs; defaults in the root
``.env.example``, section 6, none in the code): ``EVAL_USAGE_MAX_SESSION_PERCENT``
and ``EVAL_USAGE_MAX_WEEKLY_PERCENT``.

Exit codes: 0 done; 1 the pack is invalid, not approved, or the reviewer did not
confirm; 2 wrong command line, missing or invalid settings, or invalid input.

Security notes: everything printed that comes from a pack, including error
messages quoting field or file names, goes through ``display.escape``.
Approval needs an explicit ``yes`` typed at an interactive terminal; piped
input is refused, and end of input means no. Approvals of public packs are
committed to ``approvals.json``, so every change to them is reviewed in its PR.
"""

from __future__ import annotations

import argparse
import math
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TextIO

from eval_packs import approval
from eval_packs.approval import (
    NotApprovedError,
    Usage,
    is_approved,
    load_approved_pack,
    location_problems,
    record_approval,
)
from eval_packs.display import escape, render
from eval_packs.model import Pack, PackError, read_pack

#: The two budget settings (ADR 0002, section 7).
SESSION_LIMIT_VAR = "EVAL_USAGE_MAX_SESSION_PERCENT"
WEEKLY_LIMIT_VAR = "EVAL_USAGE_MAX_WEEKLY_PERCENT"
MAX_NOTE_CHARS = 500

Ask = Callable[[str], str]


class InputError(ValueError):
    """A setting or a typed answer is missing or invalid."""


def build_parser() -> argparse.ArgumentParser:
    """One sub-command per action, each taking the pack folder."""
    parser = argparse.ArgumentParser(
        prog="eval-packs",
        description="Validate, show, approve and check evaluation packs (ADR 0002).",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("validate", "check the pack's structure and consistency"),
        ("show", "print the pack as safe plain text, with flags"),
        ("approve", "record your approval after you have read the pack"),
        ("check", "confirm the pack is approved, unchanged and not in quarantine"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("folder", type=Path, help="the pack folder")
    return parser


def _percent(text: str, what: str) -> float:
    try:
        value = float(text.strip().rstrip("%"))
    except ValueError as exc:
        raise InputError(f"{what}: not a number") from exc
    if not math.isfinite(value) or not 0 <= value <= 100:
        raise InputError(f"{what}: must be between 0 and 100")
    return value


def budget(environ: Mapping[str, str]) -> tuple[float, float]:
    """The two usage limits, read from the environment (no defaults in the code)."""
    values: list[float] = []
    for name in (SESSION_LIMIT_VAR, WEEKLY_LIMIT_VAR):
        raw = environ.get(name)
        if raw is None or not raw.strip():
            raise InputError(f"{name} is not set (see .env.example, section 6)")
        values.append(_percent(raw, name))
    return values[0], values[1]


def ask_usage(ask: Ask) -> Usage:
    """Ask for the four usage numbers, read from Claude Code's usage view."""
    return Usage(
        session_before=_percent(
            ask("5-hour session %, BEFORE the generation session: "), "5-hour before"
        ),
        weekly_before=_percent(ask("Weekly %, BEFORE the generation session: "), "weekly before"),
        session_after=_percent(
            ask("5-hour session %, AFTER the generation session: "), "5-hour after"
        ),
        weekly_after=_percent(ask("Weekly %, AFTER the generation session: "), "weekly after"),
    )


def _safe_ask(ask: Ask, prompt: str) -> str:
    try:
        return ask(prompt)
    except EOFError:
        return ""  # no keyboard (for example a pipe): treated as "no"


def approve(pack: Pack, ask: Ask, out: TextIO, environ: Mapping[str, str]) -> int:
    """Interactive approval of an already validated pack."""
    problems = location_problems(pack)
    if problems:
        _report("error", problems, out)
        return 1
    if is_approved(pack):
        print(f"pack {pack.meta.id} is already approved with this exact content", file=out)
        return 0
    generated = pack.meta.origin == "generated"
    limits = budget(environ) if generated else None  # fail before any question
    # The whole pack, from the same read that is approved: what you confirm is
    # exactly what was on your screen, even if the files change on disk later.
    print(render(pack), end="", file=out)
    print(f"fingerprint: {pack.fingerprint}", file=out)
    answer = _safe_ask(ask, "Have you read every document and item above? Type yes to approve: ")
    if answer.strip().lower() != "yes":
        print("not approved", file=out)
        return 1
    usage = None
    if limits is not None:
        print(
            f"This pack was generated with {escape(pack.meta.generator or '?')}: "
            "enter the usage figures.",
            file=out,
        )
        usage = ask_usage(lambda prompt: _safe_ask(ask, prompt))
        for warning in usage.warnings(*limits):
            print(f"warning: {warning}", file=out)
    note = _safe_ask(ask, "Note (optional): ").strip()[:MAX_NOTE_CHARS]
    path = record_approval(pack, note, usage)
    print(f"approved: recorded in {path}", file=out)
    if pack.folder.resolve().is_relative_to(approval.INCOMING_DIR.resolve()):
        print("next: move the pack out of _incoming/ (data/ if public, private/ if not)", file=out)
    return 0


def _report(kind: str, problems: Sequence[str], out: TextIO) -> None:
    # Problems can quote untrusted text (field or file names from a pack), so
    # they are escaped like everything else the tool prints, line breaks and
    # tabs included: each problem stays on its own single line.
    for problem in problems:
        text = escape(problem).replace("\n", "[U+000A]").replace("\t", "[U+0009]")
        print(f"{kind}: {text}", file=out)


def main(
    argv: Sequence[str] | None = None,
    environ: Mapping[str, str] | None = None,
    ask: Ask = input,
    out: TextIO | None = None,
    interactive: Callable[[], bool] | None = None,
) -> int:
    """Run one review-tool command.

    ``interactive`` tells whether a person is at a terminal (standard input
    by default); tests pass their own, as they pass their own ``ask``.
    """
    args = build_parser().parse_args(argv)
    stream = out or sys.stdout
    folder: Path = args.folder
    at_terminal = interactive or sys.stdin.isatty
    if args.command == "approve" and not at_terminal():
        # A "yes" piped in by a program (for example the agent that generated
        # the pack) is not a person's review.
        _report("refused", ["approve needs a person typing at a terminal, not piped input"], stream)
        return 1
    try:
        if args.command == "check":
            pack = load_approved_pack(folder)
            print(f"ok: {pack.meta.id} is approved and unchanged ({pack.fingerprint})", file=stream)
            return 0
        pack = read_pack(folder)
        if args.command == "validate":
            print(
                f"valid: {pack.meta.id}, {len(pack.documents)} documents, {len(pack.items)} items",
                file=stream,
            )
            return 0
        if args.command == "show":
            print(render(pack), end="", file=stream)
            status = "approved" if is_approved(pack) else "NOT approved"
            print(f"status: {status}", file=stream)
            return 0
        return approve(pack, ask, stream, os.environ if environ is None else environ)
    except NotApprovedError as exc:
        _report("refused", exc.problems, stream)
        return 1
    except PackError as exc:
        _report("error", exc.problems, stream)
        return 1
    except InputError as exc:
        _report("error", [str(exc)], stream)
        return 2
