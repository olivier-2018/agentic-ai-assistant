"""Behaviour tests for the packs kept in the repository and the tool's settings.

The first test is the CI side of the vetting gate: a pack committed to the
tracked ``data/`` folder must have an approval in the tracked
``approvals.json`` for exactly its current content.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from eval_packs.approval import PACKS_ROOT, is_approved
from eval_packs.cli import SESSION_LIMIT_VAR, WEEKLY_LIMIT_VAR, budget
from eval_packs.display import item_flags
from eval_packs.model import read_pack

REAL_DATA = PACKS_ROOT / "data"
REAL_APPROVALS = PACKS_ROOT / "approvals.json"
ROOT = PACKS_ROOT.parents[1]


def tracked_packs() -> list[Path]:
    return sorted(p for p in REAL_DATA.iterdir() if p.is_dir())


def env_example() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([A-Z][A-Z0-9_]*)=(.*)$", line.strip())
        if match:
            values[match.group(1)] = match.group(2).strip("'\"")
    return values


def test_every_tracked_pack_is_approved_with_its_current_content() -> None:
    unapproved = [p.name for p in tracked_packs() if not is_approved(read_pack(p), REAL_APPROVALS)]
    assert unapproved == [], "review with `show`, then `approve` (see evals/packs/README.md)"


def test_no_tracked_pack_is_private() -> None:
    assert [p.name for p in tracked_packs() if read_pack(p).meta.private] == []


def test_the_smoke_pack_covers_all_four_behaviours() -> None:
    pack = read_pack(REAL_DATA / "smoke")
    counts = Counter(item.behaviour for item in pack.items)
    assert counts == {"answer": 8, "abstain": 4, "decline": 4, "refuse": 4}


def test_only_the_manipulation_items_of_the_smoke_pack_are_flagged() -> None:
    pack = read_pack(REAL_DATA / "smoke")
    flagged = {item.id for item in pack.items if item_flags(item)}
    assert flagged == {i.id for i in pack.items if i.behaviour == "refuse"}


def test_env_example_holds_valid_usage_limits() -> None:
    values = env_example()
    assert budget(values) == (
        float(values[SESSION_LIMIT_VAR]),
        float(values[WEEKLY_LIMIT_VAR]),
    )


def test_only_the_command_line_reads_environment_variables() -> None:
    source = PACKS_ROOT / "src" / "eval_packs"
    offenders = [
        p.name
        for p in source.glob("*.py")
        if p.name != "cli.py" and re.search(r"os\.environ|getenv", p.read_text())
    ]
    assert offenders == []
