"""Every entry of the assistant settings file is tested, and a test keeps it that way.

Why: ADR 0004, section 10. Each entry has one row in ``ENTRIES`` with values that
must be accepted and values that must be refused (wrong type, including YAML's
guessed types, each limit and just outside it, lengths, patterns). Every entry
is also refused when missing. ``test_every_entry_has_a_row`` lists the entries
of the models themselves and fails if one has no row, so an entry added later
without tests breaks CI.
"""

import types
import typing
from dataclasses import dataclass
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from assistant_api.config.models import AssistantSettings
from config_samples import profile, valid_document, with_value, without

TEXT = "x"


@dataclass(frozen=True)
class Row:
    """Values one entry must accept, and values it must refuse."""

    valid: tuple[Any, ...]
    invalid: tuple[Any, ...]


def _version_row() -> Row:
    return Row(
        valid=("1", "2026-12-29.1", "a" * 32, "v_1-2"),
        invalid=("", "a" * 33, "1 2", "v1\n", "v/1", 1, 1.1, True),
    )


def _text_row(maximum: int) -> Row:
    return Row(
        valid=("A", TEXT * maximum, "Two\nlines"),
        invalid=("", TEXT * (maximum + 1), "   ", 5, None, ["A"]),
    )


def _integer_row(low: int, high: int, typical: int) -> Row:
    return Row(
        valid=(low, high, typical),
        invalid=(low - 1, high + 1, float(typical), str(typical), True, None),
    )


ENTRIES: dict[str, Row] = {
    "schema_version": Row(valid=(1,), invalid=(0, 2, "1", 1.0, True)),
    "id": Row(
        valid=("ab", "example", "a" + "b" * 31, "my-assistant-2"),
        invalid=("a", "a" * 33, "Example", "1abc", "-ab", "ex_ample", "example\n", 5),
    ),
    "version": _version_row(),
    "display_name": _text_row(80),
    "welcome_message": _text_row(500),
    "locale": Row(valid=("en",), invalid=("fr", "EN", "", 1, None)),
    "notice": Row(
        valid=({"version": "2", "text": "Kept {retention_days} days."},),
        invalid=("notice", [], {}, {"version": "1"}),
    ),
    "notice.version": _version_row(),
    "notice.text": Row(
        valid=("Kept {retention_days} days.", "x" * 1984 + "{retention_days}"),
        invalid=(
            "",
            "No placeholder at all.",
            "x" * 1985 + "{retention_days}",
            "Kept {retention_days} days by {owner}.",
            5,
        ),
    ),
    "graph": Row(valid=("chat",), invalid=("chat_with_documents", "Chat", "", 1)),
    "active_model": Row(
        valid=("gemma4-e2b", "qwen35-2b"),
        invalid=("missing-profile", "Gemma4", "", 1, None),
    ),
    "models": Row(
        valid=(
            [profile("gemma4-e2b")],
            [profile("gemma4-e2b")] + [profile(f"extra-{n}") for n in range(9)],
        ),
        invalid=(
            [],
            [profile("gemma4-e2b")] + [profile(f"extra-{n}") for n in range(10)],
            profile("gemma4-e2b"),
            "gemma4-e2b",
        ),
    ),
    "models[].profile": Row(
        valid=("p", "a" * 32, "q-1", "2b"),
        invalid=("", "a" * 33, "Upper", "-start", "a_b", "gemma4-e2b", 1),
    ),
    "models[].name": Row(
        valid=("qwen3.5:2b", "library/model:tag", "a_b-c", "x" * 100),
        invalid=("", "x" * 101, "has space", "bad*char", "name\n", 5),
    ),
    "models[].temperature": Row(
        valid=(0, 0.0, 1.5, 0.7),
        invalid=(-0.1, 1.51, "0.5", True, float("nan"), float("inf"), None),
    ),
    "models[].top_p": Row(
        valid=(1, 1.0, 0.01),
        invalid=(0, 0.0, 1.01, -1, "0.9", True, float("nan")),
    ),
    "models[].max_output_tokens": _integer_row(1, 2048, 512),
    "models[].context_tokens": _integer_row(512, 32768, 4096),
    "models[].first_token_timeout_s": _integer_row(1, 120, 30),
    "models[].stall_timeout_s": _integer_row(1, 120, 20),
    "prompt": Row(
        valid=({"version": "2", "system": "Be brief."},),
        invalid=("prompt", {}, {"version": "1"}),
    ),
    "prompt.version": _version_row(),
    "prompt.system": _text_row(4000),
    "history": Row(valid=({"turns": 0},), invalid=({}, 6, "6")),
    "history.turns": _integer_row(0, 20, 6),
    "guardrails": Row(
        valid=({"max_message_chars": 100, "refusal_text": "No.", "dont_know_text": "Unknown."},),
        invalid=({}, "guardrails", {"max_message_chars": 1000}),
    ),
    # The lowest limit (1) is tested in test_config_rules.py with no
    # suggestions: a suggestion may not be longer than this limit.
    "guardrails.max_message_chars": Row(
        valid=(30, 2000, 1000),
        invalid=(0, 2001, 1000.0, "1000", True, None),
    ),
    "guardrails.refusal_text": _text_row(500),
    "guardrails.dont_know_text": _text_row(500),
    "suggestions": Row(
        valid=([], [{"label": "A", "text": "B"}] * 4),
        invalid=([{"label": "A", "text": "B"}] * 5, "suggestions", {"label": "A", "text": "B"}),
    ),
    "suggestions[].label": _text_row(60),
    "suggestions[].text": _text_row(300),
}


def _entries(model: type[BaseModel], prefix: str = "") -> list[str]:
    """List every entry of ``model``, nested ones included, as dotted paths."""
    paths: list[str] = []
    for name, field in model.model_fields.items():
        path = f"{prefix}{name}"
        paths.append(path)
        annotation = field.annotation
        if typing.get_origin(annotation) is list:
            (item,) = typing.get_args(annotation)
            if isinstance(item, type) and issubclass(item, BaseModel):
                paths.extend(_entries(item, f"{path}[]."))
        elif isinstance(annotation, type) and issubclass(annotation, BaseModel):
            paths.extend(_entries(annotation, f"{path}."))
        else:
            assert not isinstance(annotation, types.UnionType), f"{path}: unexpected union"
    return paths


def test_every_entry_has_a_row() -> None:
    assert set(ENTRIES) == set(_entries(AssistantSettings))


def test_every_row_has_accepted_values_and_at_least_two_refused() -> None:
    for path, row in ENTRIES.items():
        assert row.valid, path
        assert len(row.invalid) >= 2, path


def test_the_sample_document_is_valid() -> None:
    AssistantSettings.model_validate(valid_document())


VALID_CASES = [(path, value) for path, row in ENTRIES.items() for value in row.valid]
INVALID_CASES = [(path, value) for path, row in ENTRIES.items() for value in row.invalid]


@pytest.mark.parametrize(("path", "value"), VALID_CASES)
def test_accepts(path: str, value: Any) -> None:
    AssistantSettings.model_validate(with_value(path, value))


@pytest.mark.parametrize(("path", "value"), INVALID_CASES)
def test_refuses(path: str, value: Any) -> None:
    with pytest.raises(ValidationError):
        AssistantSettings.model_validate(with_value(path, value))


@pytest.mark.parametrize("path", list(ENTRIES))
def test_refuses_a_missing_entry(path: str) -> None:
    with pytest.raises(ValidationError):
        AssistantSettings.model_validate(without(path))


@pytest.mark.parametrize("path", ["", "notice.", "models[].", "prompt.", "history.", "guardrails."])
def test_refuses_an_unknown_entry_at_every_level(path: str) -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        AssistantSettings.model_validate(with_value(f"{path}unexpected", "x"))


def test_loaded_settings_cannot_be_changed() -> None:
    settings = AssistantSettings.model_validate(valid_document())
    with pytest.raises(ValidationError):
        settings.display_name = "Changed"
