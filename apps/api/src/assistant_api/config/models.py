"""The assistant settings file, described as data: one model per part of the file.

Purpose: say exactly what a valid ``<id>.yaml`` contains (ADR 0004, section 3)
so the server, the ``validate`` command, the published JSON Schema and later
the admin UI all apply the same rules.

Why it exists: an assistant is described by settings, not code (ADR 0001,
section 18). Every entry is checked here before anything uses it.

Rules applied to every model below:

- **every entry is required:** no defaults in code (owner's rule); a missing
  entry is an error, never a silent value;
- **unknown entries are refused** (``extra="forbid"``), so a typo cannot pass;
- **strict types:** no conversion, so YAML's guesses (``no`` read as false,
  ``1.10`` read as the number 1.1) are errors instead of surprises;
- **no infinite or not-a-number values** (``.inf``, ``.nan`` in YAML);
- **frozen:** a loaded settings object cannot be changed by accident;
- **errors never contain input**, even pydantic's own error text;
- **every text** is checked by content.py (secrets, placeholders, invisible
  characters), whatever its entry, so a new entry is covered automatically.

Where it fits: the configuration layer, read at start-up (M1) through
reader.py. Bounds that the API contract publishes (the message ceiling, the
id and notice-version formats, suggestions) come from the contract package,
so both always agree.

Must not: hold defaults, read files or the environment, or log values (a value
may be a secret pasted by mistake).

Decision: docs/adr/0004-assistant-settings-file.md.
"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from assistant_api.config.content import string_entries, text_problems
from assistant_api.contract.models import (
    ASSISTANT_ID_PATTERN,
    MAX_MESSAGE_CHARS,
    MAX_SUGGESTION_LABEL_CHARS,
    MAX_SUGGESTION_TEXT_CHARS,
    MAX_SUGGESTIONS,
    NOTICE_VERSION_PATTERN,
    Locale,
)

#: The only version of this file format so far; a new format gets a new number and an ADR.
SCHEMA_VERSION = 1

#: Model profile names: 1-32 lowercase letters, digits and hyphens.
PROFILE_PATTERN = r"^[a-z0-9][a-z0-9-]{0,31}$"
#: Model names as the model server writes them, for example ``qwen3.5:2b``.
MODEL_NAME_PATTERN = r"^[A-Za-z0-9._:/-]{1,100}$"

MAX_DISPLAY_NAME_CHARS = 80
MAX_WELCOME_CHARS = 500
MAX_NOTICE_CHARS = 2000
#: Sent with every request; reading the prompt is the slow part on a CPU.
MAX_SYSTEM_PROMPT_CHARS = 4000
MAX_GUARDRAIL_TEXT_CHARS = 500

MAX_MODEL_PROFILES = 10
MAX_TEMPERATURE = 1.5
MAX_OUTPUT_TOKENS = 2048
MIN_CONTEXT_TOKENS = 512
MAX_CONTEXT_TOKENS = 32768
MAX_TIMEOUT_S = 120
MAX_HISTORY_TURNS = 20

AssistantId = Annotated[str, StringConstraints(pattern=ASSISTANT_ID_PATTERN)]
#: Revisions of the file, of its notice and of its instructions.
Version = Annotated[str, StringConstraints(pattern=NOTICE_VERSION_PATTERN)]
ProfileName = Annotated[str, StringConstraints(pattern=PROFILE_PATTERN)]
ModelName = Annotated[str, StringConstraints(pattern=MODEL_NAME_PATTERN)]
DisplayName = Annotated[str, StringConstraints(min_length=1, max_length=MAX_DISPLAY_NAME_CHARS)]
WelcomeText = Annotated[str, StringConstraints(min_length=1, max_length=MAX_WELCOME_CHARS)]
NoticeText = Annotated[str, StringConstraints(min_length=1, max_length=MAX_NOTICE_CHARS)]
SystemPrompt = Annotated[str, StringConstraints(min_length=1, max_length=MAX_SYSTEM_PROMPT_CHARS)]
GuardrailText = Annotated[str, StringConstraints(min_length=1, max_length=MAX_GUARDRAIL_TEXT_CHARS)]
SuggestionLabel = Annotated[
    str, StringConstraints(min_length=1, max_length=MAX_SUGGESTION_LABEL_CHARS)
]
SuggestionText = Annotated[
    str, StringConstraints(min_length=1, max_length=MAX_SUGGESTION_TEXT_CHARS)
]


class _Settings(BaseModel):
    """Base of every part of the file: strict, closed, frozen."""

    # hide_input_in_errors: pydantic's error text would otherwise include a
    # shortened copy of the input, so logging a raw error could repeat a value
    # (possibly a pasted secret). reader.py builds its messages without input too.
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        allow_inf_nan=False,
        hide_input_in_errors=True,
    )


class Notice(_Settings):
    """The recording notice shown to visitors."""

    version: Version = Field(description="Sent by the visitor as notice_ack_version.")
    text: NoticeText = Field(
        description="The notice. Must contain {retention_days}, replaced by the server."
    )


class ModelProfile(_Settings):
    """One model with all of its own settings."""

    profile: ProfileName = Field(description="The profile's name, used by active_model.")
    name: ModelName = Field(description="The model as the model server names it.")
    temperature: float = Field(ge=0, le=MAX_TEMPERATURE, description="Creativity.")
    top_p: float = Field(gt=0, le=1, description="Another creativity control.")
    max_output_tokens: int = Field(
        ge=1, le=MAX_OUTPUT_TOKENS, description="Longest answer; below context_tokens."
    )
    context_tokens: int = Field(
        ge=MIN_CONTEXT_TOKENS, le=MAX_CONTEXT_TOKENS, description="The model's context window."
    )
    first_token_timeout_s: int = Field(
        ge=1, le=MAX_TIMEOUT_S, description="Seconds to wait for the first word."
    )
    stall_timeout_s: int = Field(
        ge=1, le=MAX_TIMEOUT_S, description="Seconds without a new word before stopping."
    )

    @model_validator(mode="after")
    def _answer_fits_the_window(self) -> Self:
        if self.max_output_tokens >= self.context_tokens:
            msg = "max_output_tokens must be below context_tokens"
            raise ValueError(msg)
        return self


class Prompt(_Settings):
    """The assistant's instructions."""

    version: Version = Field(description="The instructions' revision, recorded per session.")
    system: SystemPrompt = Field(description="The instructions sent with every request.")


class History(_Settings):
    """How much of the conversation goes into the prompt."""

    turns: int = Field(ge=0, le=MAX_HISTORY_TURNS, description="Past exchanges included.")


class Guardrails(_Settings):
    """Limits and fixed answers."""

    max_message_chars: int = Field(
        ge=1, le=MAX_MESSAGE_CHARS, description="This assistant's message limit."
    )
    refusal_text: GuardrailText = Field(description="Said when a message is out of scope.")
    dont_know_text: GuardrailText = Field(description="Said when there is no grounded answer.")


class Suggestion(_Settings):
    """A clickable starter; it fills the message box and is never sent automatically."""

    label: SuggestionLabel = Field(description="The button's text.")
    text: SuggestionText = Field(description="Placed in the message box when clicked.")


class AssistantSettings(_Settings):
    """One assistant, as described by its settings file ``<id>.yaml``."""

    # A strict integer bounded to exactly SCHEMA_VERSION, not Literal[1]: a
    # literal compares by equality, so it would accept 1.0 (and YAML's 1.0).
    schema_version: int = Field(
        ge=SCHEMA_VERSION, le=SCHEMA_VERSION, description="The version of this file format."
    )
    id: AssistantId = Field(description="The assistant; must equal the file name.")
    version: Version = Field(description="This file's revision.")
    display_name: DisplayName = Field(description="Shown to visitors.")
    welcome_message: WelcomeText = Field(description="Shown before the first message.")
    locale: Locale = Field(description="The assistant's language.")
    notice: Notice
    graph: Literal["chat"] = Field(description="The processing steps.")
    active_model: ProfileName = Field(description="The profile in use, one of models.")
    models: list[ModelProfile] = Field(min_length=1, max_length=MAX_MODEL_PROFILES)
    prompt: Prompt
    history: History
    guardrails: Guardrails
    suggestions: list[Suggestion] = Field(max_length=MAX_SUGGESTIONS)

    @model_validator(mode="after")
    def _rules_across_entries(self) -> Self:
        problems: list[str] = []
        names = [profile.profile for profile in self.models]
        if len(set(names)) != len(names):
            problems.append("models: profile names must be unique")
        if self.active_model not in names:
            problems.append("active_model: must be the profile name of one entry of models")
        # A suggestion fills the message box; one longer than this assistant's
        # own limit could never be sent.
        limit = self.guardrails.max_message_chars
        problems.extend(
            f"suggestions[{index}].text: longer than guardrails.max_message_chars"
            for index, suggestion in enumerate(self.suggestions)
            if len(suggestion.text) > limit
        )
        for path, text in string_entries(self.model_dump()):
            problems.extend(text_problems(path, text, notice=path == "notice.text"))
        if problems:
            # One problem per line; reader.py splits them again.
            raise ValueError("\n".join(problems))
        return self

    def active_profile(self) -> ModelProfile:
        """Return the profile named by ``active_model`` (validation guarantees it exists)."""
        return next(profile for profile in self.models if profile.profile == self.active_model)
