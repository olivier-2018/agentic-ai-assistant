"""Behaviour tests for the contract's data descriptions on their own.

Why: the cleaning of messages and the shape of reply and stream data are rules
of the contract (ADR 0003, sections 4 and 6). Testing them without the web
layer pins down exactly which characters are removed and which are kept.
"""

from typing import Any

import pytest
from pydantic import ValidationError

from assistant_api.contract.models import (
    AssistantInfo,
    ChatStreamEvent,
    ErrorEvent,
    SessionEvent,
    Source,
    clean_message,
)

SESSION_ID = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNO_-"
REQUEST_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"


def test_the_sample_session_id_has_the_generated_length() -> None:
    assert len(SESSION_ID) == 43


@pytest.mark.parametrize(
    "character",
    ["\x00", "\x07", "\x08", "\x0b", "\x0c", "\x1b", "\x1f", "\x7f", "\x85", "\x9f"],
)
def test_removes_control_characters(character: str) -> None:
    assert clean_message(f"a{character}b") == "ab"


@pytest.mark.parametrize("character", ["\t", "\n"])
def test_keeps_tabs_and_line_feeds(character: str) -> None:
    assert clean_message(f"a{character}b") == f"a{character}b"


@pytest.mark.parametrize(
    ("sent", "kept"), [("a\r\nb", "a\nb"), ("a\rb", "a\nb"), ("a\r\x00\nb", "a\nb")]
)
def test_writes_every_line_break_as_a_line_feed(sent: str, kept: str) -> None:
    assert clean_message(sent) == kept


@pytest.mark.parametrize(
    "text",
    [
        "Grüße, café, Ελληνικά, 日本語",
        "\N{GRINNING FACE} \N{WOMAN}\u200d\N{PERSONAL COMPUTER}",
        "zero\u200bwidth",  # format characters are left to the input guard (M1)
        "right\u202eleft",
    ],
)
def test_keeps_letters_emoji_and_formatting_characters(text: str) -> None:
    assert clean_message(text) == text


@pytest.mark.parametrize("text", ["", " ", "\n\n", "\x00", "\u3000\x1b"])
def test_refuses_text_with_nothing_visible_left(text: str) -> None:
    with pytest.raises(ValueError, match="visible text"):
        clean_message(text)


@pytest.mark.parametrize(
    "event",
    [
        {"event": "session", "data": {"session_id": SESSION_ID}},
        {"event": "token", "data": {"text": "Hel"}},
        {
            "event": "sources",
            "data": {"sources": [{"title": "CV", "url": "https://example.org/cv"}]},
        },
        {
            "event": "done",
            "data": {
                "input_tokens": 120,
                "output_tokens": 40,
                "first_token_ms": 900,
                "total_ms": 4000,
            },
        },
        {
            "event": "error",
            "data": {
                "code": "busy",
                "message": "Try again later.",
                "request_id": REQUEST_ID,
                "retry_after": 5,
            },
        },
    ],
)
def test_reads_each_stream_event_by_its_name(event: dict[str, Any]) -> None:
    parsed = ChatStreamEvent.model_validate(event).root
    assert parsed.event == event["event"]


def test_tells_events_apart_by_name() -> None:
    assert isinstance(
        ChatStreamEvent.model_validate(
            {"event": "session", "data": {"session_id": SESSION_ID}}
        ).root,
        SessionEvent,
    )
    error = {"code": "busy", "message": "Busy.", "request_id": REQUEST_ID}
    assert isinstance(
        ChatStreamEvent.model_validate({"event": "error", "data": error}).root, ErrorEvent
    )


def test_refuses_an_unknown_event_name() -> None:
    with pytest.raises(ValidationError):
        ChatStreamEvent.model_validate({"event": "debug", "data": {}})


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org/cv",
        "javascript:alert(1)",
        "//example.org",
        "https://",
        "https://" + "a" * 2048,
        "https://example.org/a b",
        'https://example.org/"onmouseover="alert(1)',
        "https://example.org/'x",
        "https://example.org/<script>",
        "https://example.org\\@evil.example",
        "https://example.org/`x`",
        "https://example.org/\x00",
        "https://example.org/cv\n",
    ],
)
def test_source_links_must_be_https_bounded_and_free_of_breaking_characters(url: str) -> None:
    with pytest.raises(ValidationError):
        Source(title="CV", url=url)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org/cv",
        "https://example.org/docs/cv.pdf?page=2#section-3",
        "https://example.org/caf%C3%A9",
        "https://sub.example.org:8443/a_b-c~d",
    ],
)
def test_accepts_ordinary_https_links(url: str) -> None:
    assert Source(title="CV", url=url).url == url


def test_ten_sources_at_most() -> None:
    sources = [{"title": "CV", "url": "https://example.org/cv"}] * 11
    with pytest.raises(ValidationError):
        ChatStreamEvent.model_validate({"event": "sources", "data": {"sources": sources}})


def test_an_assistant_limit_cannot_exceed_the_ceiling() -> None:
    info = {
        "assistant_id": "portfolio",
        "display_name": "Portfolio assistant",
        "welcome_message": "Hello",
        "locale": "en",
        "notice": {"version": "1", "text": "Conversations are recorded."},
        "retention_days": 30,
        "suggestions": [],
    }
    assert (
        AssistantInfo.model_validate({**info, "max_message_chars": 1000}).max_message_chars == 1000
    )
    with pytest.raises(ValidationError):
        AssistantInfo.model_validate({**info, "max_message_chars": 2001})


def test_info_publishes_up_to_four_bounded_suggestions() -> None:
    info = {
        "assistant_id": "portfolio",
        "display_name": "Portfolio assistant",
        "welcome_message": "Hello",
        "locale": "en",
        "notice": {"version": "1", "text": "Conversations are recorded."},
        "retention_days": 30,
        "max_message_chars": 1000,
    }
    four = [{"label": "Hours", "text": "When are you open?"}] * 4
    assert len(AssistantInfo.model_validate({**info, "suggestions": four}).suggestions) == 4
    for refused in (
        four + four[:1],
        [{"label": "x" * 61, "text": "t"}],
        [{"label": "l", "text": "x" * 301}],
    ):
        with pytest.raises(ValidationError):
            AssistantInfo.model_validate({**info, "suggestions": refused})
    with pytest.raises(ValidationError):
        AssistantInfo.model_validate(info)  # suggestions is required, even if empty
