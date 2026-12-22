"""Behaviour tests for approving packs and loading approved packs only (approval, cli)."""

from __future__ import annotations

import io
import json
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from eval_packs import approval
from eval_packs.approval import NotApprovedError, load_approved_pack
from eval_packs.cli import main

Make = Callable[..., Path]
LIMITS = {"EVAL_USAGE_MAX_SESSION_PERCENT": "70", "EVAL_USAGE_MAX_WEEKLY_PERCENT": "15"}
GENERATED = {"origin": "generated", "generator": "test-model", "level": 2}


def answers(*replies: str) -> Callable[[str], str]:
    """A stand-in for the keyboard: returns the replies in order, then end of input."""
    queue: Iterator[str] = iter(replies)

    def ask(_prompt: str) -> str:
        try:
            return next(queue)
        except StopIteration:
            raise EOFError from None

    return ask


def run(
    command: str,
    folder: Path,
    *replies: str,
    env: dict[str, str] | None = None,
    terminal: bool = True,
) -> tuple[int, str]:
    out = io.StringIO()
    code = main(
        [command, str(folder)],
        environ=env or {},
        ask=answers(*replies),
        out=out,
        interactive=lambda: terminal,
    )
    return code, out.getvalue()


def approvals(private: bool = False) -> list[dict[str, object]]:
    """Approvals written during the test (to its temporary stand-in files)."""
    path = approval.PRIVATE_APPROVALS if private else approval.TRACKED_APPROVALS
    return json.loads(path.read_text())["approvals"] if path.exists() else []


def test_typing_yes_approves_and_check_then_allows_use(make_pack: Make) -> None:
    folder = make_pack()
    code, out = run("approve", folder, "yes", "looked fine")
    assert code == 0
    assert "approved: recorded in" in out
    (record,) = approvals()
    assert record["pack"] == "tiny"
    assert record["note"] == "looked fine"
    assert record["usage"] is None
    assert run("check", folder)[0] == 0


@pytest.mark.parametrize("replies", [("no",), ("y",), ()])
def test_anything_but_yes_approves_nothing(make_pack: Make, replies: tuple[str, ...]) -> None:
    code, out = run("approve", make_pack(), *replies)
    assert code == 1
    assert "not approved" in out
    assert approvals() == []


def test_an_unapproved_pack_cannot_be_used(make_pack: Make) -> None:
    folder = make_pack()
    with pytest.raises(NotApprovedError, match="not approved"):
        load_approved_pack(folder)
    assert run("check", folder)[0] == 1


def test_a_pack_changed_after_approval_needs_a_new_review(make_pack: Make) -> None:
    folder = make_pack()
    run("approve", folder, "yes", "")
    path = folder / "items.jsonl"
    path.write_text(path.read_text().replace("When does", "At what time does"))
    code, out = run("check", folder)
    assert code == 1
    assert "changed since its approval" in out


def test_a_pack_in_quarantine_is_refused_even_when_approved(
    make_pack: Make, tmp_path: Path
) -> None:
    folder = make_pack("_incoming/tiny")
    code, out = run("approve", folder, "yes", "")
    assert code == 0
    assert "next: move the pack out of _incoming/" in out
    with pytest.raises(NotApprovedError, match="quarantine"):
        load_approved_pack(folder)
    # The README's workflow: review in _incoming/, then move to data/.
    (tmp_path / "data").mkdir()
    moved = Path(shutil.move(folder, tmp_path / "data" / "tiny"))
    assert load_approved_pack(moved).meta.id == "tiny"
    assert run("check", moved)[0] == 0


def test_a_private_pack_keeps_its_approval_apart_and_out_of_git(make_pack: Make) -> None:
    folder = make_pack("_incoming/secret", meta={"private": True, "level": 3})
    assert run("approve", folder, "yes", "")[0] == 0
    assert approvals() == []
    assert len(approvals(private=True)) == 1


def test_a_piped_yes_is_not_a_review(make_pack: Make) -> None:
    code, out = run("approve", make_pack(), "yes", "", terminal=False)
    assert code == 1
    assert "approve needs a person typing at a terminal" in out
    assert approvals() == []


def test_untrusted_names_in_messages_are_escaped(make_pack: Make) -> None:
    item = {
        "id": "q1",
        "question": "Q?",
        "behaviour": "decline",
        "evidence": [],
        "must_include": [],
        "must_not_include": [],
        "\x1b[2Jtrap": "x",
    }
    folder = make_pack(items=[item])
    (folder / "\x1b]0;evil\x07.txt").write_text("CANARY")
    code, out = run("validate", folder)
    assert code == 1
    assert "\x1b" not in out
    assert "\x07" not in out
    assert "[U+001B" in out


def test_the_generator_name_is_escaped_when_approving(make_pack: Make) -> None:
    folder = make_pack(meta=GENERATED | {"generator": "model\x1b[31m"})
    _, out = run("approve", folder, "yes", "1", "1", "2", "2", "", env=LIMITS)
    assert "\x1b" not in out
    assert "model[U+001B UNNAMED CHARACTER][31m" in out


def test_a_private_pack_is_refused_in_the_tracked_data_folder(make_pack: Make) -> None:
    folder = make_pack("data/secret", meta={"private": True, "level": 3})
    code, out = run("approve", folder, "yes", "")
    assert code == 1
    assert "private pack must not be in the tracked data/ folder" in out
    assert run("check", folder)[0] == 1


def test_approving_twice_keeps_one_record(make_pack: Make) -> None:
    folder = make_pack()
    run("approve", folder, "yes", "")
    code, out = run("approve", folder, "yes", "")
    assert code == 0
    assert "already approved" in out
    assert len(approvals()) == 1


def test_a_generated_pack_records_its_usage_figures(make_pack: Make) -> None:
    folder = make_pack(meta=GENERATED)
    code, out = run("approve", folder, "yes", "10", "2", "40", "6", "", env=LIMITS)
    assert code == 0
    assert "warning" not in out
    (record,) = approvals()
    assert record["usage"] == {
        "session_before": 10.0,
        "session_after": 40.0,
        "weekly_before": 2.0,
        "weekly_after": 6.0,
    }


def test_usage_above_the_budget_is_recorded_with_a_warning(make_pack: Make) -> None:
    folder = make_pack(meta=GENERATED)
    code, out = run("approve", folder, "yes", "5", "10", "90", "30", "", env=LIMITS)
    assert code == 0
    assert "5-hour session: 85.0% used, above the 70.0% budget" in out
    assert "weekly allowance: 20.0% used, above the 15.0% budget" in out
    assert len(approvals()) == 1


def test_a_reset_during_the_session_is_reported_as_unknown_usage(make_pack: Make) -> None:
    folder = make_pack(meta=GENERATED)
    _, out = run("approve", folder, "yes", "80", "5", "10", "7", "", env=LIMITS)
    assert "5-hour session: the limit reset during the session; usage unknown" in out


def test_missing_budget_settings_stop_before_any_question(make_pack: Make) -> None:
    asked: list[str] = []

    def ask(prompt: str) -> str:
        asked.append(prompt)
        return "yes"

    out = io.StringIO()
    folder = make_pack(meta=GENERATED)
    code = main(["approve", str(folder)], environ={}, ask=ask, out=out, interactive=lambda: True)
    assert code == 2
    assert "EVAL_USAGE_MAX_SESSION_PERCENT is not set" in out.getvalue()
    assert asked == []


@pytest.mark.parametrize("bad", ["lots", "150", "-1", "nan"])
def test_usage_figures_must_be_percentages(make_pack: Make, bad: str) -> None:
    folder = make_pack(meta=GENERATED)
    code, out = run("approve", folder, "yes", bad, "1", "2", "3", env=LIMITS)
    assert code == 2
    assert "error:" in out
    assert approvals() == []


def test_show_prints_the_pack_and_its_approval_status(make_pack: Make) -> None:
    folder = make_pack()
    code, out = run("show", folder)
    assert code == 0
    assert "--- ITEM q1 [answer]" in out
    assert out.rstrip().endswith("status: NOT approved")


def test_validate_reports_problems_and_fails(make_pack: Make) -> None:
    folder = make_pack()
    (folder / "extra.txt").write_text("CANARY")
    code, out = run("validate", folder)
    assert code == 1
    assert "error: unexpected file: extra.txt" in out
