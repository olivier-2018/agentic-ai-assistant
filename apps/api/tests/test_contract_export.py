"""Behaviour tests for the export command, ``python -m assistant_api.contract export``.

Why: the command is the only way the published file should be written (ADR 0003,
section 1). It must write exactly the generated text, and nothing anywhere else.
Each test works in its own temporary folder, never in the repository.
"""

import io
import os
import stat
from pathlib import Path

import pytest

from assistant_api.contract.__main__ import CONTRACT_FILE, main
from assistant_api.contract.app import create_app
from assistant_api.contract.openapi import render_contract


def test_writes_the_generated_document(tmp_path: Path) -> None:
    (tmp_path / "packages" / "contract").mkdir(parents=True)
    out = io.StringIO()
    assert main(["export"], cwd=tmp_path, out=out, err=io.StringIO()) == 0
    written = (tmp_path / CONTRACT_FILE).read_bytes()
    assert written == render_contract(create_app()).encode("utf-8")
    assert b"\r\n" not in written
    assert "wrote packages/contract/openapi.json" in out.getvalue()


def test_writes_an_ordinary_readable_file_and_leaves_no_temporary_file(tmp_path: Path) -> None:
    folder = tmp_path / "packages" / "contract"
    folder.mkdir(parents=True)
    assert main(["export"], cwd=tmp_path, out=io.StringIO(), err=io.StringIO()) == 0
    assert stat.S_IMODE((tmp_path / CONTRACT_FILE).stat().st_mode) == 0o644
    assert [p.name for p in folder.iterdir()] == ["openapi.json"]


def test_a_failed_write_leaves_the_old_file_and_no_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "packages" / "contract"
    folder.mkdir(parents=True)
    (tmp_path / CONTRACT_FILE).write_text("old\n", encoding="utf-8")

    def fail(source: str, target: Path) -> None:
        msg = "disk full"
        raise OSError(msg)

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        main(["export"], cwd=tmp_path, out=io.StringIO(), err=io.StringIO())
    assert (tmp_path / CONTRACT_FILE).read_text(encoding="utf-8") == "old\n"
    assert [p.name for p in folder.iterdir()] == ["openapi.json"]


def test_refuses_when_the_file_is_a_symbolic_link(tmp_path: Path) -> None:
    # A branch could commit openapi.json as a link to, say, a shell profile.
    (tmp_path / "packages" / "contract").mkdir(parents=True)
    elsewhere = tmp_path / "profile"
    elsewhere.write_text("keep me\n", encoding="utf-8")
    (tmp_path / CONTRACT_FILE).symlink_to(elsewhere)
    err = io.StringIO()
    assert main(["export"], cwd=tmp_path, out=io.StringIO(), err=err) == 2
    assert "symbolic link" in err.getvalue()
    assert elsewhere.read_text(encoding="utf-8") == "keep me\n"


def test_refuses_when_the_folder_is_a_symbolic_link(tmp_path: Path) -> None:
    (tmp_path / "packages").mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (tmp_path / "packages" / "contract").symlink_to(elsewhere, target_is_directory=True)
    assert main(["export"], cwd=tmp_path, out=io.StringIO(), err=io.StringIO()) == 2
    assert list(elsewhere.iterdir()) == []


def test_refuses_to_run_outside_the_repository_root(tmp_path: Path) -> None:
    err = io.StringIO()
    assert main(["export"], cwd=tmp_path, out=io.StringIO(), err=err) == 2
    assert "repository root" in err.getvalue()
    assert list(tmp_path.iterdir()) == []


def test_refuses_an_unknown_command(tmp_path: Path) -> None:
    (tmp_path / "packages" / "contract").mkdir(parents=True)
    err = io.StringIO()
    for argv in ([], ["check"], ["export", "extra"]):
        assert main(argv, cwd=tmp_path, out=io.StringIO(), err=err) == 2
    assert "usage:" in err.getvalue()
    assert not (tmp_path / CONTRACT_FILE).exists()
