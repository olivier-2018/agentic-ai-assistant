"""Build the published OpenAPI document from the application.

Purpose: produce packages/contract/openapi.json, byte for byte the same for the
same code, and complete it where FastAPI cannot express the contract by itself:

- the service key is *optional* in the document (`[{"serviceKey": []}, {}]`),
  because standalone mode has no key and one file describes both modes;
- the request headers handled by middleware rather than by endpoint parameters
  (`X-Request-Id` on every endpoint, `X-Client-IP` on `/v1`) are declared;
- every reply declares the `X-Request-Id` header;
- the chat reply is `text/event-stream`, with the `ChatStreamEvent` schema
  (FastAPI only writes JSON replies).

Why it exists: clients pin and review one committed file, and the drift test
compares it with what this module builds. Determinism comes from FastAPI's
fixed order (the order of the code) and fixed JSON formatting below.

Must not: read settings or the environment, or change anything in the
application. The application never serves this document (app.py).

Decision: docs/adr/0003-api-contract-v0.md, sections 1, 5 and 6.
"""

import copy
import json
from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from assistant_api.contract.models import REQUEST_ID_PATTERN

CHAT_PATH = "/v1/assistants/{assistant_id}/chat"

_HEADERS: dict[str, Any] = {
    "X-Request-Id": {
        "description": "The request's id: the client's value if it was valid, otherwise a new one.",
        "schema": {"type": "string", "pattern": REQUEST_ID_PATTERN},
    },
    "Retry-After": {
        "description": "Seconds to wait before retrying; the same number as `retry_after`.",
        "schema": {"type": "integer", "minimum": 1},
    },
    "X-Accel-Buffering": {
        "description": "Tells nginx-based proxies to pass each event on at once.",
        "schema": {"type": "string", "const": "no"},
    },
}

_PARAMETERS: dict[str, Any] = {
    "X-Request-Id": {
        "name": "X-Request-Id",
        "in": "header",
        "required": False,
        "description": (
            "Joins logs and traces across services. Kept only if it is a UUID in lowercase; any "
            "other value is replaced, never refused. Every reply carries the id used."
        ),
        "schema": {"type": "string"},
    },
    "X-Client-IP": {
        "name": "X-Client-IP",
        "in": "header",
        "required": False,
        "description": (
            "Portfolio mode only: the visitor's address, sent by the portfolio backend. Believed "
            "only with a valid service key from a trusted sender; missing or malformed with a "
            "valid key, the request is refused. Ignored in standalone mode."
        ),
        "schema": {"type": "string"},
    },
}


def _ref(kind: str, name: str) -> dict[str, str]:
    return {"$ref": f"#/components/{kind}/{name}"}


def contract_document(app: FastAPI) -> dict[str, Any]:
    """Build the OpenAPI document of the application, completed as described above.

    Args:
        app: The contract application (from ``create_app``).

    Returns:
        The document as a dictionary, ready for JSON.

    Raises:
        KeyError: If the chat endpoint or its 200 reply is missing, which means
            the application no longer matches what this module expects.
    """
    document = get_openapi(
        title=app.title,
        version=app.version,
        summary=app.summary,
        description=app.description,
        routes=app.routes,
        license_info=app.license_info,
    )
    components = document.setdefault("components", {})
    # Copies, so the module's templates are never changed by a caller.
    components["headers"] = copy.deepcopy(_HEADERS)
    components["parameters"] = copy.deepcopy(_PARAMETERS)

    for path, operations in document["paths"].items():
        for operation in operations.values():
            parameters = operation.setdefault("parameters", [])
            parameters.append(_ref("parameters", "X-Request-Id"))
            if path.startswith("/v1/"):
                parameters.append(_ref("parameters", "X-Client-IP"))
            if "security" in operation:
                # An empty requirement means "no credentials" is also accepted.
                operation["security"].append({})
            for reply in operation["responses"].values():
                reply.setdefault("headers", {})["X-Request-Id"] = _ref("headers", "X-Request-Id")

    chat_reply = document["paths"][CHAT_PATH]["post"]["responses"]["200"]
    chat_reply["content"] = {"text/event-stream": chat_reply["content"].pop("application/json")}
    return document


def render_contract(app: FastAPI) -> str:
    """Return the document as the exact text of packages/contract/openapi.json.

    Two-space indentation, keys in FastAPI's order, UTF-8 characters written as
    they are, and a final line break, so diffs stay small and readable.
    """
    return json.dumps(contract_document(app), indent=2, ensure_ascii=False) + "\n"
