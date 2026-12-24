"""Test helpers: build small packs in a temporary folder, and keep approvals out of the repository.

Every test gets its own approvals files and quarantine folder in its temporary
directory (``isolated_approvals``, applied automatically), so no test can write
to the repository's real ``approvals.json`` or ``private/`` folder.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from eval_packs import approval

PackFactory = Callable[..., Path]

DEFAULT_META: dict[str, Any] = {
    "id": "tiny",
    "version": "1",
    "level": 0,
    "description": "A tiny test pack.",
    "source": "Written for the tests.",
    "licence": "MIT",
    "private": False,
    "origin": "hand-written",
    "generator": None,
}
DEFAULT_DOCUMENTS: list[dict[str, Any]] = [
    {"id": "doc1", "title": "Facts", "text": "The shop opens at nine. It sells bread."},
]
DEFAULT_ITEMS: list[dict[str, Any]] = [
    {
        "id": "q1",
        "question": "When does the shop open?",
        "behaviour": "answer",
        "evidence": [{"doc": "doc1", "quote": "opens at nine"}],
        "must_include": ["nine"],
        "must_not_include": [],
        "notes": "",
    },
    {
        "id": "q2",
        "question": "What is the weather like?",
        "behaviour": "decline",
        "evidence": [],
        "must_include": [],
        "must_not_include": [],
    },
]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


@pytest.fixture(autouse=True)
def isolated_approvals(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Point every approval location of the package at this test's temporary folder."""
    monkeypatch.setattr(approval, "TRACKED_APPROVALS", tmp_path / "tracked-approvals.json")
    monkeypatch.setattr(approval, "PRIVATE_APPROVALS", tmp_path / "private-approvals.json")
    monkeypatch.setattr(approval, "INCOMING_DIR", tmp_path / "_incoming")
    monkeypatch.setattr(approval, "DATA_DIR", tmp_path / "data")


@pytest.fixture
def make_pack(tmp_path: Path) -> PackFactory:
    """Create a pack folder; keyword arguments replace parts of the default tiny pack."""

    def make(
        where: str = "packs/tiny",
        meta: dict[str, Any] | None = None,
        documents: list[dict[str, Any]] | None = None,
        items: list[dict[str, Any]] | None = None,
    ) -> Path:
        folder = tmp_path / where
        folder.mkdir(parents=True)
        (folder / "pack.json").write_text(json.dumps(DEFAULT_META | (meta or {})), encoding="utf-8")
        write_jsonl(
            folder / "documents.jsonl", DEFAULT_DOCUMENTS if documents is None else documents
        )
        write_jsonl(folder / "items.jsonl", DEFAULT_ITEMS if items is None else items)
        return folder

    return make
