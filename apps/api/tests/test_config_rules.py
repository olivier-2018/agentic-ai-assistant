"""Rules across entries, and the checks every text gets, in the assistant settings file.

Why: ADR 0004, sections 3, 5 and 8. Rules that involve two entries (the active
profile exists, profile names are unique, the answer fits the window) and the
checks applied to every text (secrets, placeholders, invisible characters)
each have an accepted and a refused case. The text checks are run on every
free-text entry, and a test makes sure that list is complete.

The secret-looking samples are assembled at run time from harmless pieces, so
no file in the repository contains anything a secret scanner would report;
none of them is a real credential.
"""

import base64
import hashlib
from typing import Any

import pytest
from pydantic import ValidationError

from assistant_api.config.content import secret_kinds, string_entries
from assistant_api.config.models import AssistantSettings
from config_samples import profile, valid_document, with_value

#: Entries whose value is free text (no fixed pattern).
FREE_TEXTS = (
    "display_name",
    "welcome_message",
    "notice.text",
    "prompt.system",
    "guardrails.refusal_text",
    "guardrails.dont_know_text",
    "suggestions[].label",
    "suggestions[].text",
)
#: Entries whose value has a fixed pattern or list of values.
PATTERNED = {
    "id",
    "version",
    "locale",
    "notice.version",
    "graph",
    "active_model",
    "models[].profile",
    "models[].name",
    "prompt.version",
}


def _refusal(document: dict[str, Any]) -> str:
    with pytest.raises(ValidationError) as caught:
        AssistantSettings.model_validate(document)
    return str(caught.value)


def _in_text(path: str, extra: str) -> dict[str, Any]:
    """A valid document where the text at ``path`` also contains ``extra``."""
    base = "Kept {retention_days} days. " if path == "notice.text" else "Fine text. "
    return with_value(path, base + extra)


def test_the_free_text_list_covers_every_text_entry() -> None:
    paths = {
        path.replace("[0]", "[]").replace("[1]", "[]")
        for path, _ in string_entries(valid_document())
    }
    assert paths == set(FREE_TEXTS) | PATTERNED


# --- Rules across entries --------------------------------------------------------


def test_refuses_an_active_model_that_names_no_profile() -> None:
    message = _refusal(with_value("active_model", "llama-3b"))
    assert "active_model" in message


def test_refuses_two_profiles_with_the_same_name() -> None:
    document = valid_document()
    document["models"] = [profile("gemma4-e2b"), profile("gemma4-e2b")]
    assert "unique" in _refusal(document)


def test_the_answer_must_fit_below_the_context_window() -> None:
    document = valid_document()
    document["models"] = [profile("gemma4-e2b", max_output_tokens=1024, context_tokens=1024)]
    assert "below context_tokens" in _refusal(document)
    document["models"] = [profile("gemma4-e2b", max_output_tokens=1023, context_tokens=1024)]
    AssistantSettings.model_validate(document)


def test_reports_every_problem_across_entries_at_once() -> None:
    document = valid_document()
    document["models"] = [profile("p1"), profile("p1")]
    document["display_name"] = "Name {x}"
    message = _refusal(document)
    assert "unique" in message
    assert "active_model" in message
    assert "display_name" in message


# --- Placeholders ---------------------------------------------------------------


def test_the_notice_must_contain_the_retention_placeholder() -> None:
    assert "{retention_days}" in _refusal(with_value("notice.text", "Records are kept."))


def test_the_notice_accepts_no_other_placeholder() -> None:
    message = _refusal(with_value("notice.text", "Kept {retention_days} days by {owner}."))
    assert "only the placeholder" in message


@pytest.mark.parametrize("path", [p for p in FREE_TEXTS if p != "notice.text"])
@pytest.mark.parametrize("placeholder", ["{retention_days}", "{name}", "{}", "{0.__class__}"])
def test_other_texts_accept_no_placeholder(path: str, placeholder: str) -> None:
    assert "placeholders" in _refusal(with_value(path, f"Hello {placeholder}"))


@pytest.mark.parametrize("path", [p for p in FREE_TEXTS if p != "notice.text"])
def test_lone_braces_are_ordinary_text(path: str) -> None:
    # Only a matching pair {...} is a placeholder.
    for text in ("An opening { alone", "A closing } alone", "Backwards } then {"):
        AssistantSettings.model_validate(with_value(path, text))


# --- Invisible characters -------------------------------------------------------


#: One of each kind: control characters, direction marks and overrides,
#: zero-width and invisible formatting characters, line and paragraph
#: separators, variation selectors and Unicode tag characters.
INVISIBLE_CHARACTERS = (
    "\x00",
    "\x07",
    "\x1b",
    "\r",
    "\x7f",
    "\x85",
    "\u061c",
    "\u200b",
    "\u200c",
    "\u200d",
    "\u200e",
    "\u200f",
    "\u2028",
    "\u2029",
    "\u202a",
    "\u202e",
    "\u2060",
    "\u2064",
    "\u2066",
    "\u2069",
    "\ufeff",
    "\ufe00",
    "\ufe0f",
    "\U000e0001",
    "\U000e0041",
    "\U000e007f",
    "\U000e0100",
    "\U000e01ef",
)


@pytest.mark.parametrize("path", FREE_TEXTS)
@pytest.mark.parametrize("character", INVISIBLE_CHARACTERS)
def test_refuses_invisible_control_and_direction_characters(path: str, character: str) -> None:
    assert "invisible" in _refusal(_in_text(path, f"a{character}b"))


@pytest.mark.parametrize("path", FREE_TEXTS)
def test_accepts_tabs_line_breaks_accents_and_emoji(path: str) -> None:
    AssistantSettings.model_validate(_in_text(path, "Café\tcrème\n\N{CROISSANT}"))


# --- Secret-looking content -----------------------------------------------------

_DIGEST = hashlib.sha256(b"harmless test seed").digest()

#: Secret-looking samples, assembled at run time; none is a real credential.
#: Each sample with the kind it must be reported as. Prefix samples use only
#: lowercase letters and digits after the prefix, so the random-looking rule
#: cannot catch them instead and hide a broken prefix pattern.
SECRET_SAMPLES = {
    "private key block": (
        "a private key block",
        "-----BEGIN " + "RSA PRIVATE KEY" + "-----",
    ),
    "bearer token": ("a bearer token", "Bearer " + "abcdefghij" + "0123456789" + "klmnop"),
    "bearer token, lowercase": ("a bearer token", "bearer " + "abcdefghij" + "0123456789"),
    "prefix sk-": ("a known key prefix", "sk" + "-" + "a1b2c3d4" * 3),
    "prefix sk_test_": ("a known key prefix", "sk" + "_test_" + "a1b2c3d4" * 3),
    "prefix rk_live_": ("a known key prefix", "rk" + "_live_" + "a1b2c3d4" * 3),
    "prefix AKIA": ("a known key prefix", "AK" + "IA" + "ABCDEFGHIJKLMNOP"),
    "prefix ghp_": ("a known key prefix", "gh" + "p_" + "a1b2" * 9),
    "prefix xoxe-": ("a known key prefix", "xo" + "xe-" + "a1b2c3d4e5"),
    "link with a password": (
        "a link containing a password",
        "https://" + "user" + ":" + "pw123" + "@example.org/",
    ),
    # 40 characters, so every sample also fits the shortest text (a 60-character label).
    "hexadecimal": ("a long random-looking string", _DIGEST.hex()[:40]),
    "random-looking": ("a long random-looking string", base64.b64encode(_DIGEST).decode("ascii")),
}
#: URL-safe base64 (letters, digits, - and _), which a model name may contain.
_URLSAFE_SAMPLE = base64.urlsafe_b64encode(_DIGEST).decode("ascii").rstrip("=")

#: Ordinary texts that merely resemble the patterns, and must be accepted.
LOOK_ALIKES = (
    "iPhone15ProMaxLeatherCaseCover2026-Edition-MidnightBlack",
    "GetUserAccountSettingsForTenant2026Q4Report",
    "MyProjectName_Version2_FinalDraft_2026-12-29",
    "ISO8601-2026-12-29T14-13-00Z-backup-v2",
    "HTTPServerErrorHandlerMiddlewareV2",
    "https://example.org/docs/the-long-path-name-for-documentation-2026",
    "Write to user@example.org for help.",
    "Version 6.0.12.20261229 of the tool.",
    "Supercalifragilisticexpialidocious and antidisestablishmentarianism",
    "The-Very-Long-Hyphenated-Title-Of-A-Talk-Given-In-2026",
    "Bearer of good news.",
    "Ask-the-sk-team about it.",
)


@pytest.mark.parametrize("path", FREE_TEXTS)
@pytest.mark.parametrize("kind", list(SECRET_SAMPLES))
def test_refuses_secret_looking_text_without_repeating_it(path: str, kind: str) -> None:
    expected_kind, sample = SECRET_SAMPLES[kind]
    assert expected_kind in secret_kinds(sample)
    message = _refusal(_in_text(path, sample))
    assert f"{path.replace('[]', '[0]')}: looks like a secret ({expected_kind})" in message
    assert sample not in message


def test_a_suggestion_cannot_be_longer_than_the_message_limit() -> None:
    document = with_value("guardrails.max_message_chars", 20)
    document["suggestions"] = [{"label": "Long", "text": "x" * 21}]
    assert "suggestions[0].text: longer than guardrails.max_message_chars" in _refusal(document)
    document["suggestions"] = [{"label": "Fits", "text": "x" * 20}]
    AssistantSettings.model_validate(document)


def test_the_lowest_message_limit_is_accepted_without_suggestions() -> None:
    document = with_value("guardrails.max_message_chars", 1)
    document["suggestions"] = []
    AssistantSettings.model_validate(document)


@pytest.mark.parametrize("text", LOOK_ALIKES)
def test_accepts_ordinary_text_that_resembles_a_secret(text: str) -> None:
    assert secret_kinds(text) == []
    AssistantSettings.model_validate(with_value("prompt.system", text))


def test_catches_almost_all_random_keys() -> None:
    # The random-looking rule is a heuristic, so the test pins its measured
    # catch rate rather than promising every key: 1,000 keys of 32 random bytes,
    # as base64 and URL-safe base64 (the usual shapes of API keys and tokens),
    # from fixed seeds so the result never changes between runs.
    keys = []
    for seed in range(500):
        digest = hashlib.sha256(f"seed {seed}".encode()).digest()
        keys += [base64.b64encode(digest), base64.urlsafe_b64encode(digest)]
    caught = sum(1 for key in keys if secret_kinds(key.decode("ascii")))
    assert caught / len(keys) >= 0.98, f"caught {caught} of {len(keys)}"


def test_checks_patterned_entries_for_secrets_too() -> None:
    # A model name allows 100 characters of a key-like alphabet.
    message = _refusal(with_value("models[].name", _URLSAFE_SAMPLE))
    assert "models[1].name: looks like a secret" in message
    assert _URLSAFE_SAMPLE not in message
