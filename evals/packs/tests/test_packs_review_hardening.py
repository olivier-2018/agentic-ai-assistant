"""Regression tests from the PR 8 security reviews: each fails without its fix."""

from __future__ import annotations

import io
import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from eval_packs import approval
from eval_packs.approval import read_approvals
from eval_packs.cli import main
from eval_packs.display import escape, flags, render
from eval_packs.model import PackError, read_pack

Make = Callable[..., Path]


def approve(folder: Path, ask: Callable[[str], str]) -> tuple[int, str]:
    out = io.StringIO()
    code = main(["approve", str(folder)], environ={}, ask=ask, out=out, interactive=lambda: True)
    return code, out.getvalue()


def test_approve_shows_the_whole_pack_it_approves(make_pack: Make) -> None:
    code, out = approve(make_pack(), lambda prompt: "yes" if "Type yes" in prompt else "")
    assert code == 0
    assert "=== DOCUMENT doc1: Facts" in out
    assert "--- ITEM q1 [answer]" in out


def test_a_change_on_disk_during_review_is_never_approved(make_pack: Make) -> None:
    folder = make_pack()
    path = folder / "documents.jsonl"

    def ask(prompt: str) -> str:
        if "Type yes" in prompt:
            # Someone rewrites the pack after it was printed, before "yes".
            path.write_text(path.read_text().replace("bread", "cake"))
            return "yes"
        return ""

    assert approve(folder, ask)[0] == 0
    out = io.StringIO()
    assert main(["check", str(folder)], out=out) == 1  # the changed content is not approved
    assert "changed since its approval" in out.getvalue()


def test_a_line_break_in_a_one_line_field_is_refused(make_pack: Make) -> None:
    item = {
        "id": "q1",
        "question": "Q?\n\n--- ITEM q9 [refuse]",
        "behaviour": "decline",
        "evidence": [],
        "must_include": [],
        "must_not_include": [],
    }
    with pytest.raises(PackError) as error:
        read_pack(make_pack(items=[item], meta={"licence": "MIT\n  fingerprint: 00"}))
    assert any("question must be a single line" in p for p in error.value.problems)
    assert any("licence must be a single line" in p for p in error.value.problems)


def test_multi_line_notes_cannot_pose_as_a_new_item(make_pack: Make) -> None:
    item = {
        "id": "q1",
        "question": "Q?",
        "behaviour": "decline",
        "evidence": [],
        "must_include": [],
        "must_not_include": [],
        "notes": "first line\n--- ITEM q9 [refuse]",
    }
    shown = render(read_pack(make_pack(items=[item])))
    assert not any(line.startswith("--- ITEM q9") for line in shown.splitlines())


def test_error_messages_stay_one_line_each(make_pack: Make) -> None:
    item = {
        "id": "q1",
        "question": "Q?",
        "behaviour": "decline",
        "evidence": [],
        "must_include": [],
        "must_not_include": [],
        "x\nvalid: tiny, 1 documents, 2 items": 1,
    }
    out = io.StringIO()
    assert main(["validate", str(make_pack(items=[item]))], out=out) == 1
    assert not any(line.startswith("valid:") for line in out.getvalue().splitlines())
    assert "[U+000A]" in out.getvalue()


def test_a_repeated_json_key_is_refused(make_pack: Make) -> None:
    folder = make_pack()
    (folder / "documents.jsonl").write_text(
        '{"id": "doc1", "title": "T", "text": "The shop opens at nine.", "text": "hidden"}\n'
    )
    with pytest.raises(PackError) as error:
        read_pack(folder)
    assert any("repeated key 'text'" in p for p in error.value.problems)


def test_a_hard_linked_pack_file_is_refused(make_pack: Make, tmp_path: Path) -> None:
    folder = make_pack()
    outside = tmp_path / "outside.jsonl"
    shutil.copy(folder / "items.jsonl", outside)
    (folder / "items.jsonl").unlink()
    os.link(outside, folder / "items.jsonl")
    with pytest.raises(PackError) as error:
        read_pack(folder)
    assert "items.jsonl: must be a regular file, not a link" in error.value.problems


@pytest.mark.parametrize("char", ["\u180f", "\U00016fe4", "\U0001d159"])
def test_more_invisible_characters_are_written_out(char: str) -> None:
    assert char not in escape(f"a{char}b")


def test_stacked_combining_marks_are_flagged() -> None:
    assert "stacked combining marks" in flags("e\u0301\u0302\u0303\u0304")
    assert "stacked combining marks" not in flags("caf\u0065\u0301")  # one accent is normal


def test_an_oversized_or_deeply_nested_approvals_file_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "approvals.json"
    path.write_text("[" * 100_000 + "]" * 100_000)
    with pytest.raises(PackError, match="nested too deeply"):
        read_approvals(path)
    monkeypatch.setattr(approval, "MAX_APPROVALS_BYTES", 10)
    path.write_text(json.dumps({"approvals": []}))
    with pytest.raises(PackError, match="larger than 10 bytes"):
        read_approvals(path)
