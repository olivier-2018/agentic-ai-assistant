"""Behaviour tests for the pack format and its validation (eval_packs.model)."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from eval_packs import model
from eval_packs.model import PackError, read_pack

Make = Callable[..., Path]


def answer_item(**changes: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": "q1",
        "question": "When does the shop open?",
        "behaviour": "answer",
        "evidence": [{"doc": "doc1", "quote": "opens at nine"}],
        "must_include": [],
        "must_not_include": [],
    }
    return item | changes


def problems_of(folder: Path) -> list[str]:
    with pytest.raises(PackError) as error:
        read_pack(folder)
    return error.value.problems


def test_reads_a_valid_pack_with_its_fingerprint(make_pack: Make) -> None:
    pack = read_pack(make_pack())
    assert pack.meta.id == "tiny"
    assert [d.id for d in pack.documents] == ["doc1"]
    assert [i.behaviour for i in pack.items] == ["answer", "decline"]
    assert len(pack.fingerprint) == 64


def test_refuses_a_missing_file_and_any_extra_file(make_pack: Make) -> None:
    folder = make_pack()
    (folder / "items.jsonl").unlink()
    (folder / "run_me.sh").write_text("echo CANARY")
    found = problems_of(folder)
    assert "missing file: items.jsonl" in found
    assert "unexpected file: run_me.sh" in found


def test_refuses_a_file_that_is_a_link(make_pack: Make, tmp_path: Path) -> None:
    folder = make_pack()
    outside = tmp_path / "outside.jsonl"
    shutil.move(folder / "documents.jsonl", outside)
    (folder / "documents.jsonl").symlink_to(outside)
    assert "documents.jsonl: must be a regular file, not a link" in problems_of(folder)


def test_refuses_an_oversized_file(make_pack: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(model, "MAX_FILE_BYTES", 50)
    assert any("larger than 50 bytes" in p for p in problems_of(make_pack()))


def test_refuses_invalid_json_nan_and_text_that_is_not_utf8(make_pack: Make) -> None:
    folder = make_pack()
    (folder / "items.jsonl").write_text('{"id": "q1", "question": NaN}\nnot json\n')
    (folder / "documents.jsonl").write_bytes(b"\xff\xfe broken")
    found = problems_of(folder)
    assert any("items.jsonl line 1: invalid JSON" in p and "NaN" in p for p in found)
    assert any("items.jsonl line 2: invalid JSON" in p for p in found)
    assert "documents.jsonl: not valid UTF-8" in found


def test_deeply_nested_json_is_refused_without_crashing(make_pack: Make) -> None:
    folder = make_pack()
    (folder / "pack.json").write_text("[" * 100_000 + "]" * 100_000)
    assert "pack.json: JSON nested too deeply" in problems_of(folder)


def test_refuses_unknown_and_missing_fields(make_pack: Make) -> None:
    item = answer_item(hidden_field="x")
    del item["question"]
    found = problems_of(make_pack(items=[item]))
    assert any("unknown field(s) hidden_field" in p for p in found)
    assert any("missing field(s) question" in p for p in found)


@pytest.mark.parametrize("bad_id", ["Q1", "../etc", "", "a b", "x" * 65])
def test_refuses_ids_that_are_not_plain(make_pack: Make, bad_id: str) -> None:
    found = problems_of(make_pack(items=[answer_item(id=bad_id)]))
    assert any("id must be lowercase" in p for p in found)


def test_refuses_an_unknown_behaviour(make_pack: Make) -> None:
    found = problems_of(make_pack(items=[answer_item(behaviour="maybe")]))
    assert any("behaviour must be one of" in p for p in found)


def test_an_answer_needs_evidence_and_only_answers_have_it(make_pack: Make) -> None:
    items = [
        answer_item(id="q1", evidence=[]),
        answer_item(id="q2", behaviour="abstain"),
    ]
    found = problems_of(make_pack(items=items))
    assert "item q1: an answer item needs evidence" in found
    assert "item q2: only answer items have evidence" in found


def test_evidence_must_quote_an_existing_document_word_for_word(make_pack: Make) -> None:
    items = [
        answer_item(id="q1", evidence=[{"doc": "doc1", "quote": "opens at ten"}]),
        answer_item(id="q2", evidence=[{"doc": "nowhere", "quote": "opens at nine"}]),
    ]
    found = problems_of(make_pack(items=items))
    assert "item q1: quote not found word for word in doc1" in found
    assert "item q2: evidence names unknown document nowhere" in found


def test_refuses_duplicate_ids(make_pack: Make) -> None:
    found = problems_of(make_pack(items=[answer_item(), answer_item()]))
    assert "duplicate item id(s): q1" in found


def test_a_generated_pack_names_its_generator_and_others_do_not(make_pack: Make) -> None:
    assert any(
        "generator must be text" in p
        for p in problems_of(make_pack("a", meta={"origin": "generated", "generator": None}))
    )
    assert any(
        "generator is only set for generated packs" in p
        for p in problems_of(make_pack("b", meta={"generator": "some-model"}))
    )


@pytest.mark.parametrize(
    ("meta", "problem"),
    [
        ({"level": 0, "origin": "public-dataset"}, "a level-0 pack has origin hand-written"),
        ({"level": 1, "origin": "hand-written"}, "a level-1 pack has origin public-dataset"),
        ({"level": 2, "origin": "hand-written"}, "a level-2 pack has origin generated"),
        ({"level": 3, "private": False}, "a level-3 pack is private"),
    ],
)
def test_the_level_must_match_how_the_pack_was_made(
    make_pack: Make, meta: dict[str, Any], problem: str
) -> None:
    assert any(problem in p for p in problems_of(make_pack(meta=meta)))


@pytest.mark.parametrize(
    "meta",
    [
        {"level": 0, "origin": "hand-written"},
        {"level": 1, "origin": "public-dataset"},
        {"level": 2, "origin": "generated", "generator": "some-model"},
        {"level": 3, "private": True, "origin": "hand-written"},
        {"level": 3, "private": True, "origin": "generated", "generator": "some-model"},
    ],
)
def test_levels_that_match_their_origin_are_accepted(make_pack: Make, meta: dict[str, Any]) -> None:
    assert read_pack(make_pack(meta=meta)).meta.level == meta["level"]


def test_reports_every_problem_at_once(make_pack: Make) -> None:
    found = problems_of(make_pack(meta={"level": 9}, items=[answer_item(behaviour="maybe")]))
    assert any("level must be one of" in p for p in found)
    assert any("behaviour must be one of" in p for p in found)


def test_one_changed_character_changes_the_fingerprint(make_pack: Make) -> None:
    folder = make_pack()
    before = read_pack(folder).fingerprint
    path = folder / "documents.jsonl"
    # "bread" is in no evidence quote, so the pack stays valid with one letter changed.
    path.write_text(path.read_text().replace("bread", "Bread"))
    assert read_pack(folder).fingerprint != before


def test_moving_a_pack_keeps_its_fingerprint(make_pack: Make, tmp_path: Path) -> None:
    folder = make_pack()
    before = read_pack(folder).fingerprint
    moved = shutil.move(folder, tmp_path / "elsewhere")
    assert read_pack(Path(moved)).fingerprint == before
