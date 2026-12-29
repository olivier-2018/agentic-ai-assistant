"""The published schema of the settings file, and the two commands.

Why: ADR 0004, sections 9 and 10. ``packages/contract/assistant.schema.json`` is
generated from the models and committed; these tests fail when it drifts, when
it is not a valid JSON Schema, or when the public example does not pass it.
The ``validate`` and ``schema`` commands are tested in temporary folders, never
in the repository.
"""

import io
import json
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from assistant_api.config.__main__ import SCHEMA_FILE, main
from assistant_api.config.schema import render_schema, settings_schema

REPO_ROOT = Path(__file__).resolve().parents[3]
EXAMPLE_FILE = REPO_ROOT / "assistants" / "example.yaml"
REGENERATE = "uv run python -m assistant_api.config schema"


def _committed() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((REPO_ROOT / SCHEMA_FILE).read_text(encoding="utf-8"))
    return loaded


def _objects(schema: Any) -> list[dict[str, Any]]:
    """Every object description in the schema, nested ones included."""
    found: list[dict[str, Any]] = []
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            found.append(schema)
        for value in schema.values():
            found.extend(_objects(value))
    elif isinstance(schema, list):
        for value in schema:
            found.extend(_objects(value))
    return found


def test_the_committed_schema_matches_the_code() -> None:
    assert (REPO_ROOT / SCHEMA_FILE).read_text(encoding="utf-8") == render_schema(), (
        f"{SCHEMA_FILE} is out of date: run `{REGENERATE}` and commit it"
    )


def test_generating_the_schema_twice_gives_the_same_text() -> None:
    assert render_schema() == render_schema()


def test_the_schema_is_a_valid_json_schema() -> None:
    Draft202012Validator.check_schema(_committed())


def test_the_public_example_passes_the_schema() -> None:
    example = yaml.safe_load(EXAMPLE_FILE.read_text(encoding="utf-8"))
    errors = list(Draft202012Validator(_committed()).iter_errors(example))
    assert errors == []


def test_the_schema_refuses_unknown_entries_and_requires_every_entry() -> None:
    objects = _objects(settings_schema())
    assert objects
    for description in objects:
        assert description["additionalProperties"] is False
        assert set(description["required"]) == set(description["properties"])


def test_the_schema_says_which_rules_it_cannot_express() -> None:
    description = settings_schema()["description"]
    for rule in ("active_model", "unique", "{retention_days}", "secret", "file name"):
        assert rule in description


# --- validate --------------------------------------------------------------------


def test_validate_accepts_the_public_example() -> None:
    out, err = io.StringIO(), io.StringIO()
    assert main(["validate", str(EXAMPLE_FILE)], out=out, err=err) == 0
    assert "valid (assistant example" in out.getvalue()
    assert err.getvalue() == ""


def test_validate_lists_the_problems_of_each_file(tmp_path: Path) -> None:
    broken = tmp_path / "broken.yaml"
    broken.write_text("id: broken\nsecret_note: CANARY-not-to-repeat\n", encoding="utf-8")
    out, err = io.StringIO(), io.StringIO()
    assert main(["validate", str(EXAMPLE_FILE), str(broken)], out=out, err=err) == 1
    assert "example.yaml: valid" in out.getvalue()
    assert "broken.yaml:" in err.getvalue()
    assert "  - secret_note: unknown entry" in err.getvalue()
    assert "CANARY" not in err.getvalue()


def test_validate_needs_at_least_one_file() -> None:
    err = io.StringIO()
    assert main(["validate"], out=io.StringIO(), err=err) == 2
    assert "usage:" in err.getvalue()


# --- schema ----------------------------------------------------------------------


def test_schema_writes_the_generated_file(tmp_path: Path) -> None:
    (tmp_path / "packages" / "contract").mkdir(parents=True)
    out = io.StringIO()
    assert main(["schema"], cwd=tmp_path, out=out, err=io.StringIO()) == 0
    assert (tmp_path / SCHEMA_FILE).read_text(encoding="utf-8") == render_schema()
    assert f"wrote {SCHEMA_FILE}" in out.getvalue()


def test_schema_refuses_outside_the_repository_and_through_links(tmp_path: Path) -> None:
    err = io.StringIO()
    assert main(["schema"], cwd=tmp_path, out=io.StringIO(), err=err) == 2
    assert "repository root" in err.getvalue()
    (tmp_path / "packages" / "contract").mkdir(parents=True)
    elsewhere = tmp_path / "profile"
    elsewhere.write_text("keep me\n", encoding="utf-8")
    (tmp_path / SCHEMA_FILE).symlink_to(elsewhere)
    assert main(["schema"], cwd=tmp_path, out=io.StringIO(), err=err) == 2
    assert elsewhere.read_text(encoding="utf-8") == "keep me\n"


def test_schema_refuses_a_linked_folder(tmp_path: Path) -> None:
    (tmp_path / "packages").mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (tmp_path / "packages" / "contract").symlink_to(elsewhere, target_is_directory=True)
    err = io.StringIO()
    assert main(["schema"], cwd=tmp_path, out=io.StringIO(), err=err) == 2
    assert "symbolic link" in err.getvalue()
    assert list(elsewhere.iterdir()) == []


def test_unknown_commands_are_refused() -> None:
    for argv in ([], ["check"], ["schema", "extra"]):
        assert main(argv, out=io.StringIO(), err=io.StringIO()) == 2
