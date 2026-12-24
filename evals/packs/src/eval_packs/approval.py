"""Approval records, and loading approved packs only (ADR 0002, section 5).

Purpose: a person's review becomes enforceable. Approving a pack records its
fingerprint (SHA-256 of its three files); ``load_approved_pack`` is the only
way runners may open a pack, and it refuses:

- anything inside the quarantine folder ``_incoming/``;
- a private pack inside the tracked ``data/`` folder;
- a pack whose fingerprint has no approval, which also covers a pack changed
  after approval (one changed character changes the fingerprint).

Where approvals live is decided by the pack's ``private`` setting, never by
its folder, so a pack reviewed in quarantine keeps its approval when it moves:
public packs are approved in the tracked ``approvals.json`` (a test checks in
CI that every pack in ``data/`` is approved and unchanged); private packs in
the git-ignored ``private/approvals.json``.

Usage figures: for a pack generated with a model, the approval stores the
subscription usage of the generation session (5-hour and weekly percentages,
before and after), so each pack carries its cost (ADR 0002, section 7).

Must not: approve anything by itself; ``record_approval`` is called only after
a person confirmed (see ``cli``).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from eval_packs.model import Pack, PackError, read_pack

#: evals/packs/, found from this file (src/eval_packs/approval.py).
PACKS_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PACKS_ROOT / "data"
INCOMING_DIR = PACKS_ROOT / "_incoming"
PRIVATE_DIR = PACKS_ROOT / "private"
TRACKED_APPROVALS = PACKS_ROOT / "approvals.json"
PRIVATE_APPROVALS = PRIVATE_DIR / "approvals.json"
#: Safety limit: thousands of approvals fit in far less.
MAX_APPROVALS_BYTES = 1024 * 1024


class NotApprovedError(PackError):
    """The pack may not be used: quarantined, misplaced, unapproved or changed."""


@dataclass(frozen=True)
class Usage:
    """Subscription usage around a generation session, in percent of each limit."""

    session_before: float
    session_after: float
    weekly_before: float
    weekly_after: float

    @property
    def session_used(self) -> float:
        """Share of the 5-hour session used (negative if the session reset meanwhile)."""
        return self.session_after - self.session_before

    @property
    def weekly_used(self) -> float:
        """Share of the weekly allowance used (negative if the week reset meanwhile)."""
        return self.weekly_after - self.weekly_before

    def warnings(self, max_session: float, max_weekly: float) -> list[str]:
        """Plain-language warnings against the budget; empty when within it."""
        found: list[str] = []
        for label, used, limit in (
            ("5-hour session", self.session_used, max_session),
            ("weekly allowance", self.weekly_used, max_weekly),
        ):
            if used < 0:
                found.append(f"{label}: the limit reset during the session; usage unknown")
            elif used > limit:
                found.append(f"{label}: {used:.1f}% used, above the {limit:.1f}% budget")
        return found


def _inside(path: Path, folder: Path) -> bool:
    return path.resolve().is_relative_to(folder.resolve())


def approvals_file_for(pack: Pack) -> Path:
    """The approvals file for a pack: tracked for public packs, private for private ones.

    Decided by the pack's ``private`` setting, not its folder: the README's
    workflow reviews a pack in ``_incoming/`` and then moves it, and the
    approval must still be found afterwards.
    """
    return PRIVATE_APPROVALS if pack.meta.private else TRACKED_APPROVALS


def location_problems(pack: Pack) -> list[str]:
    """Reasons a pack's location is wrong; empty when it is fine."""
    if pack.meta.private and _inside(pack.folder, DATA_DIR):
        return ["a private pack must not be in the tracked data/ folder (use private/)"]
    return []


def read_approvals(path: Path) -> list[dict[str, Any]]:
    """The approval records in ``path``; an absent file means none.

    Raises:
        PackError: if the file exists but is not a valid approvals file.
    """
    if not path.exists():
        return []
    if path.stat().st_size > MAX_APPROVALS_BYTES:
        raise PackError([f"{path.name}: larger than {MAX_APPROVALS_BYTES} bytes"])
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise PackError([f"{path.name}: not valid JSON ({exc})"]) from exc
    except RecursionError as exc:
        raise PackError([f"{path.name}: JSON nested too deeply"]) from exc
    records = data.get("approvals") if isinstance(data, dict) else None
    if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
        raise PackError([f"{path.name}: must be an object with a list 'approvals'"])
    return records


def is_approved(pack: Pack, path: Path | None = None) -> bool:
    """Whether this exact pack content (id and fingerprint) has an approval."""
    records = read_approvals(path or approvals_file_for(pack))
    return any(
        r.get("pack") == pack.meta.id and r.get("fingerprint") == pack.fingerprint for r in records
    )


def record_approval(
    pack: Pack,
    note: str,
    usage: Usage | None,
    path: Path | None = None,
    now: datetime | None = None,
) -> Path:
    """Add an approval for ``pack`` and return the file written.

    Called only after a person has confirmed the review. An approval already
    on record for the same fingerprint is not duplicated.
    """
    target = path or approvals_file_for(pack)
    records = read_approvals(target)
    if not any(
        r.get("pack") == pack.meta.id and r.get("fingerprint") == pack.fingerprint for r in records
    ):
        records.append(
            {
                "pack": pack.meta.id,
                "version": pack.meta.version,
                "fingerprint": pack.fingerprint,
                "approved_at": (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "note": note,
                "usage": asdict(usage) if usage else None,
            }
        )
        records.sort(key=lambda r: (str(r.get("pack")), str(r.get("approved_at"))))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"approvals": records}, indent=2) + "\n", encoding="utf-8")
    return target


def load_approved_pack(folder: Path, approvals: Path | None = None) -> Pack:
    """Open a pack for use by a runner, or refuse.

    ``approvals`` is for tests only: runners leave it out, so the approvals
    file always follows the pack's ``private`` setting.

    Raises:
        NotApprovedError: quarantined, misplaced, unapproved, or changed since approval.
        PackError: the pack itself is invalid.
    """
    if _inside(folder, INCOMING_DIR):
        raise NotApprovedError(["the pack is in quarantine (_incoming/): review and move it first"])
    pack = read_pack(folder)
    problems = location_problems(pack)
    if problems:
        raise NotApprovedError(problems)
    if not is_approved(pack, approvals):
        raise NotApprovedError(
            [f"pack {pack.meta.id} is not approved, or changed since its approval: review it again"]
        )
    return pack
