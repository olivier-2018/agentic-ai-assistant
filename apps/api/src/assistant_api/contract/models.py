"""Data descriptions of the public API contract, version 0.

Purpose: the request bodies, reply bodies and stream events that clients (the
portfolio backend, the chat widget) exchange with the assistant, with every
limit and format written as a named constant. FastAPI turns these classes into
packages/contract/openapi.json, the source of truth for clients.

Why it exists: one description serves both sides. The server validates incoming
data with the same classes that the published file is generated from, so the
two cannot drift apart (a test fails if they do).

Where it fits: the contract layer at the edge of the API. Nothing here talks to
a model, a database or the network.

Must not: hold behaviour beyond validation, read settings or the environment, or
change a limit without regenerating openapi.json and updating docs/contract.md.
The ceiling values below are safety bounds fixed in code by design, not
settings: each assistant may choose lower ones in its own settings file.

Security notes:
- Class docstrings and field descriptions are published in openapi.json, so
  they are written for client developers and say nothing about internals.
- Every pattern is anchored. pydantic checks patterns with its Rust regular
  expression engine, which runs in linear time (no catastrophic backtracking)
  and whose `$` matches only at the very end of the text.

Decision: docs/adr/0003-api-contract-v0.md (sections 3 to 7).
"""

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, RootModel, StringConstraints

#: Version of the contract itself (ADR 0003, section 2): the middle number rises
#: with every contract change before milestone M3, then it becomes 1.0.0.
CONTRACT_VERSION = "0.2.0"

#: Ceiling for one visitor message, in Unicode code points, checked before
#: control characters are removed. About 380 English words: enough for any
#: genuine question while keeping the worst-case prompt short on a CPU server.
MAX_MESSAGE_CHARS = 2000

#: Assistant ids: 2 to 32 characters, lowercase letters, digits and hyphens,
#: starting with a letter (for example "portfolio").
ASSISTANT_ID_PATTERN = r"^[a-z][a-z0-9-]{1,31}$"

#: Session ids: 256 random bits written as 43 URL-safe characters, the form
#: `secrets.token_urlsafe(32)` produces. Anything else is refused before any
#: lookup, so a malformed value never reaches storage or logs.
SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{43}$"

#: Request ids: a UUID in lowercase. A client's value that does not match is
#: replaced, never refused (see request_id.py).
REQUEST_ID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"

#: Versions of the recording notice: short, plain characters only.
NOTICE_VERSION_PATTERN = r"^[A-Za-z0-9._-]{1,32}$"

#: Source links must use https (ADR 0001, section 17) and contain no character
#: that could break out of an HTML attribute or a Markdown link: no spaces or
#: control characters, no quotes (written \x22 and \x27, because the Rust regex
#: engine refuses unneeded escapes), no angle brackets, backslash, caret,
#: backtick or braces. A pattern is not a URL parser: the widget still parses
#: links and encodes them when it shows them (M3).
HTTPS_URL_PATTERN = r"^https://[^\s\x00-\x1f\x7f\x22\x27<>\\^`{|}]+$"
MAX_URL_CHARS = 2048
MAX_SOURCE_TITLE_CHARS = 200
MAX_SOURCES = 10

#: Clickable starters shown below the welcome message (ADR 0004, section 3).
MAX_SUGGESTIONS = 4
MAX_SUGGESTION_LABEL_CHARS = 60
MAX_SUGGESTION_TEXT_CHARS = 300

#: Languages a visitor may ask in. Adding one later is an addition to the
#: contract, not a break.
Locale = Literal["en"]

# Control characters removed from messages (ADR 0003, section 4): the whole
# Unicode category Cc (U+0000-U+001F, U+007F, U+0080-U+009F) except tab (U+0009),
# line feed (U+000A) and carriage return (U+000D). They are invisible, so a
# visitor who pasted them could neither see nor fix the cause of a refusal.
# Invisible *formatting* characters (category Cf, such as zero-width spaces) are
# deliberately left alone: they also occur in honest text, and the input guard
# decides about them in M1.
_REMOVED_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def clean_message(text: str) -> str:
    r"""Remove control characters from a visitor message and unify line breaks.

    Runs after the length check (the ``StringConstraints`` on ``Message`` come
    first), so removal can only shorten a message: it never lets more text
    through than the ceiling allows.

    Args:
        text: The message as received, already known to be at most
            ``MAX_MESSAGE_CHARS`` code points long.

    Returns:
        The message without removed control characters, with ``\r\n`` and a
        lone ``\r`` written as ``\n``.

    Raises:
        ValueError: If nothing but spaces remains; pydantic turns this into a
            validation error, so the request is refused with 422.
    """
    cleaned = _REMOVED_CONTROL_CHARACTERS.sub("", text)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    if not cleaned.strip():
        msg = "must contain visible text"
        raise ValueError(msg)
    return cleaned


Message = Annotated[
    str,
    StringConstraints(max_length=MAX_MESSAGE_CHARS),
    AfterValidator(clean_message),
]
AssistantId = Annotated[str, StringConstraints(pattern=ASSISTANT_ID_PATTERN)]
SessionId = Annotated[str, StringConstraints(pattern=SESSION_ID_PATTERN)]
RequestId = Annotated[str, StringConstraints(pattern=REQUEST_ID_PATTERN)]
NoticeVersion = Annotated[str, StringConstraints(pattern=NOTICE_VERSION_PATTERN)]
HttpsUrl = Annotated[str, StringConstraints(max_length=MAX_URL_CHARS, pattern=HTTPS_URL_PATTERN)]
SourceTitle = Annotated[str, StringConstraints(max_length=MAX_SOURCE_TITLE_CHARS)]
NonNegativeInt = Annotated[int, Field(ge=0)]


# --- Requests ----------------------------------------------------------------


class ChatRequest(BaseModel):
    """One visitor message. The server keeps the conversation history."""

    # Unknown fields are refused, so a typo or an injected field never passes
    # unnoticed (ADR 0003, section 4).
    model_config = ConfigDict(extra="forbid")

    session_id: SessionId | None = Field(
        default=None,
        description=(
            "Omitted on the first message: the server creates the session and sends its id in "
            "the `session` event. The session id is a secret: send it only here or in the "
            "`X-Session-Id` header, never in a URL."
        ),
    )
    message: Message = Field(
        description=(
            f"The new message only, at most {MAX_MESSAGE_CHARS} characters (Unicode code points) "
            "as received; an assistant may set a lower limit (`max_message_chars` in its info). "
            "Control characters other than tab and line breaks are removed, and line breaks are "
            "written as `\\n`. What remains must contain at least one character that is not a "
            "space."
        ),
    )
    locale: Locale = Field(description="The visitor's language.")
    notice_ack_version: NoticeVersion | None = Field(
        default=None,
        description=(
            "Version of the recording notice the visitor accepted. Required in standalone mode "
            "on a session's first message; without it the reply is 403."
        ),
    )


# --- Replies -----------------------------------------------------------------


class Source(BaseModel):
    """A document passage the answer was based on."""

    title: SourceTitle = Field(description="Title of the document.")
    url: HttpsUrl = Field(description="Link to the document; always https.")


class Turn(BaseModel):
    """One message of the conversation."""

    role: Literal["user", "assistant"] = Field(description="Who wrote it.")
    content: str = Field(description="The text of the message.")
    sources: list[Source] | None = Field(
        default=None,
        max_length=MAX_SOURCES,
        description="Passages an assistant answer was based on, if any.",
    )


class SessionHistory(BaseModel):
    """The conversation so far, oldest message first. The session id is not echoed back."""

    assistant_id: AssistantId
    turns: list[Turn]


class Notice(BaseModel):
    """The recording notice shown to visitors."""

    version: NoticeVersion = Field(description="Send this as `notice_ack_version` once accepted.")
    text: str = Field(description="The notice text.")


class Suggestion(BaseModel):
    """A clickable starter. Clicking it fills the message box; it is never sent automatically."""

    label: Annotated[str, StringConstraints(max_length=MAX_SUGGESTION_LABEL_CHARS)] = Field(
        description="The button's text."
    )
    text: Annotated[str, StringConstraints(max_length=MAX_SUGGESTION_TEXT_CHARS)] = Field(
        description="Placed in the message box for the visitor to edit and send."
    )


class AssistantInfo(BaseModel):
    """Public metadata of one assistant."""

    assistant_id: AssistantId
    display_name: str
    welcome_message: str
    locale: Locale
    notice: Notice
    retention_days: int = Field(ge=1, description="How many days conversations are kept.")
    max_message_chars: int = Field(
        ge=1,
        le=MAX_MESSAGE_CHARS,
        description="This assistant's message limit, so a client can check before sending.",
    )
    suggestions: list[Suggestion] = Field(
        max_length=MAX_SUGGESTIONS,
        description="Up to four starters to show below the welcome message; may be empty.",
    )


class HealthStatus(BaseModel):
    """Overall health. More detail may be added later for identified callers."""

    status: Literal["ok", "unavailable"]


class VersionInfo(BaseModel):
    """Which versions are running. Fields other than `contract` are for identified callers only."""

    contract: str = Field(description="The contract version (`info.version` of this document).")
    build: str | None = Field(default=None, description="Code version. Identified callers only.")
    assistant_config_version: str | None = Field(
        default=None, description="Assistant settings version. Identified callers only."
    )
    model: str | None = Field(default=None, description="Model in use. Identified callers only.")


class ErrorBody(BaseModel):
    """The one error format, used by every error reply and by the `error` stream event."""

    code: str = Field(
        description=(
            "Machine-readable reason. Documented values: unauthorized, notice_not_accepted, "
            "assistant_not_found, session_not_found, not_found, method_not_allowed, "
            "session_already_active, session_ended, request_too_large, invalid_request, "
            "message_too_long, rate_limited, busy, internal_error, not_implemented, "
            "capacity_reached, assistant_disabled, unavailable. New codes may be added: handle an "
            "unknown code by its HTTP status."
        ),
    )
    message: str = Field(description="A short readable sentence. Never echoes the request.")
    request_id: RequestId = Field(description="The request's `X-Request-Id`.")
    retry_after: int | None = Field(
        default=None, ge=1, description="Seconds to wait before retrying, when waiting helps."
    )


# --- Stream events (text/event-stream) ---------------------------------------
# Each SSE message has `event:` set to the event name and `data:` set to one line
# of JSON. In openapi.json they form one schema, ChatStreamEvent: a choice told
# apart by the field `event`, so generated client code gets one type per event.


class SessionEventData(BaseModel):
    """Data of the `session` event."""

    session_id: SessionId = Field(description="The session id, new or existing. Keep it secret.")


class SessionEvent(BaseModel):
    """First event, exactly once."""

    event: Literal["session"]
    data: SessionEventData


class TokenEventData(BaseModel):
    """Data of the `token` event."""

    text: str = Field(description="The next piece of the answer.")


class TokenEvent(BaseModel):
    """Repeated while the answer is written."""

    event: Literal["token"]
    data: TokenEventData


class SourcesEventData(BaseModel):
    """Data of the `sources` event."""

    sources: list[Source] = Field(max_length=MAX_SOURCES)


class SourcesEvent(BaseModel):
    """At most once, after the answer, if documents were used."""

    event: Literal["sources"]
    data: SourcesEventData


class DoneEventData(BaseModel):
    """Data of the `done` event."""

    input_tokens: NonNegativeInt
    output_tokens: NonNegativeInt
    first_token_ms: NonNegativeInt = Field(description="Milliseconds until the first token.")
    total_ms: NonNegativeInt = Field(description="Milliseconds until the end of the answer.")


class DoneEvent(BaseModel):
    """Last event on success."""

    event: Literal["done"]
    data: DoneEventData


class ErrorEvent(BaseModel):
    """Last event, instead of `done`, when the answer fails after the stream started."""

    event: Literal["error"]
    data: ErrorBody


class ChatStreamEvent(
    RootModel[
        Annotated[
            SessionEvent | TokenEvent | SourcesEvent | DoneEvent | ErrorEvent,
            Field(discriminator="event"),
        ]
    ]
):
    """One event of the chat stream.

    Order: `session`, then `token` events, then `sources` (optional), then `done`
    or `error`. Comment lines (starting with `:`) are keep-alive signals: ignore
    them. Ignore unknown events. Streams are not resumed: after a dropped
    connection, reload the conversation with getSession.
    """
