"""Rules checked on every request before an endpoint's own validation.

Purpose: refuse two kinds of request that FastAPI would otherwise accept
silently, each with 422 ``invalid_request`` in the contract's error format:

- **any query string.** No endpoint declares a query parameter, and FastAPI
  ignores undeclared ones. A client that put the session id in the URL
  (``...?session_id=...``) would see its request succeed while the secret
  lands in proxy logs and browser history. Refusing makes the mistake visible
  at once (ADR 0003, section 5: a session id never travels in a URL).
- **a header sent twice that must have one value** (``Authorization``,
  ``X-Session-Id``, ``X-Client-IP``). FastAPI would use the first value, while a
  proxy or a later component might use another. Concretely, a proxy that adds
  ``X-Client-IP`` instead of replacing it would let the visitor's forged value
  come first. With two values, the request is ambiguous, so it is refused.

Where it fits: installed by app.py as a dependency of every endpoint, so it runs
before the endpoint's parameters and body are validated. ``X-Request-Id`` is
not listed: a repeated request id is replaced, never refused (request_id.py).

Must not: read the body, or name anything from the request in the error beyond
the fixed header names below.

Decision: docs/adr/0003-api-contract-v0.md, sections 4 and 5.
"""

from fastapi import Request
from fastapi.exceptions import RequestValidationError

#: Single-value headers, as ASGI names them (lowercase), with the spelling used
#: in error messages.
SINGLE_VALUE_HEADERS = {
    "authorization": "Authorization",
    "x-session-id": "X-Session-Id",
    "x-client-ip": "X-Client-IP",
}

QUERY_NOT_ALLOWED = "query_not_allowed"
HEADER_REPEATED = "header_repeated"


async def enforce_edge_rules(request: Request) -> None:
    """Refuse a request with a query string or a repeated single-value header.

    Args:
        request: The incoming request.

    Raises:
        RequestValidationError: Turned into 422 ``invalid_request`` by the
            handler in errors.py. The errors carry only fixed text: the query
            string's content and the header values are never included.
    """
    errors: list[dict[str, object]] = []
    if request.scope.get("query_string"):
        errors.append({"type": QUERY_NOT_ALLOWED, "loc": ("query",), "msg": "", "input": None})
    for raw_name, shown_name in SINGLE_VALUE_HEADERS.items():
        if len(request.headers.getlist(raw_name)) > 1:
            errors.append(
                {"type": HEADER_REPEATED, "loc": ("header", shown_name), "msg": "", "input": None}
            )
    if errors:
        raise RequestValidationError(errors)
