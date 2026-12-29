"""Build the published JSON Schema of the assistant settings file.

Purpose: produce packages/contract/assistant.schema.json, byte for byte the
same for the same code, so editors can check settings files as they are typed
and the admin UI (M4) has the format to edit against.

Why it exists: the schema is generated from the models, never written by hand,
and a drift test compares the committed file with this output (ADR 0004,
section 9). It holds the names, types and bounds of the entries, never any
assistant's values.

Must not: read settings files or the environment. The server always validates
with the models themselves; the schema cannot express the rules across
entries (unique profiles, active_model, placeholders, secret checks), which
its description says.
"""

import json
from typing import Any

from assistant_api.config.models import AssistantSettings

JSON_SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"

_DESCRIPTION = (
    "One assistant's settings file, <id>.yaml (ADR 0004). Generated from the server code; do not "
    "edit. The server also checks rules this schema cannot express: active_model names one of "
    "models, profile names are unique, max_output_tokens is below context_tokens, notice.text "
    "contains {retention_days} and no text has another placeholder, invisible control characters "
    "or secret-looking content, and id equals the file name."
)


def settings_schema() -> dict[str, Any]:
    """Return the JSON Schema of ``AssistantSettings``, with its dialect and description."""
    schema = AssistantSettings.model_json_schema(mode="validation")
    return {"$schema": JSON_SCHEMA_DIALECT, **schema, "description": _DESCRIPTION}


def render_schema() -> str:
    """Return the exact text of packages/contract/assistant.schema.json."""
    return json.dumps(settings_schema(), indent=2, ensure_ascii=False) + "\n"
