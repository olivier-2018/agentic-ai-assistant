"""Shared samples for the assistant settings tests: a valid document and path helpers.

Why: every settings test starts from the same valid document and changes one
entry, so a refusal can only come from that change. Paths are written as in
problem messages, with ``[]`` standing for "an item of this list".
"""

import copy
from typing import Any

#: Which list item a ``[]`` path changes. The second model profile is not the
#: active one, so changing its name cannot break ``active_model``.
LIST_INDEX = {"models": 1, "suggestions": 0}

_VALID: dict[str, Any] = {
    "schema_version": 1,
    "id": "example",
    "version": "2026-12-29.1",
    "display_name": "Corner Bakery assistant",
    "welcome_message": "Hello! Ask me about the bakery.",
    "locale": "en",
    "notice": {
        "version": "1",
        "text": "This conversation is recorded. Records are deleted after {retention_days} days.",
    },
    "graph": "chat",
    "active_model": "gemma4-e2b",
    "models": [
        {
            "profile": "gemma4-e2b",
            "name": "bench-gemma4-e2b",
            "temperature": 0.4,
            "top_p": 0.9,
            "max_output_tokens": 512,
            "context_tokens": 4096,
            "first_token_timeout_s": 30,
            "stall_timeout_s": 20,
        },
        {
            "profile": "qwen35-2b",
            "name": "bench-qwen3.5-2b",
            "temperature": 0.5,
            "top_p": 0.9,
            # Small, so context_tokens can be tested at its lowest bound (512).
            "max_output_tokens": 256,
            "context_tokens": 4096,
            "first_token_timeout_s": 30,
            "stall_timeout_s": 20,
        },
    ],
    "prompt": {"version": "1", "system": "You are the bakery's assistant. Be brief."},
    "history": {"turns": 6},
    "guardrails": {
        "max_message_chars": 1000,
        "refusal_text": "I can only help with questions about the bakery.",
        "dont_know_text": "I do not know that.",
    },
    "suggestions": [{"label": "Opening hours", "text": "When is the bakery open?"}],
}


def valid_document() -> dict[str, Any]:
    """Return a fresh copy of a valid settings document."""
    return copy.deepcopy(_VALID)


def _walk(document: dict[str, Any], path: str) -> tuple[Any, str]:
    """Return the container holding the last part of ``path``, and that part's key."""
    parts = path.split(".")
    container: Any = document
    for part in parts[:-1]:
        container = _step(container, part)
    last = parts[-1]
    if last.endswith("[]"):
        return container, last[:-2]
    return container, last


def _step(container: Any, part: str) -> Any:
    if part.endswith("[]"):
        name = part[:-2]
        return container[name][LIST_INDEX[name]]
    return container[part]


def with_value(path: str, value: Any) -> dict[str, Any]:
    """Return a valid document with the entry at ``path`` set to ``value``."""
    document = valid_document()
    container, key = _walk(document, path)
    container[key] = value
    return document


def without(path: str) -> dict[str, Any]:
    """Return a valid document with the entry at ``path`` removed."""
    document = valid_document()
    container, key = _walk(document, path)
    del container[key]
    return document


def profile(name: str, **changes: Any) -> dict[str, Any]:
    """Return a valid model profile named ``name``."""
    item: dict[str, Any] = copy.deepcopy(_VALID["models"][0])
    item.update(profile=name, **changes)
    return item
