"""Request ids: accept a client's only if it is well formed, and send one back always.

Purpose: every request gets an id that joins logs and traces across the
portfolio backend, the proxy and the assistant. A client may send one in
`X-Request-Id`; it is kept only if it is a lowercase UUID, otherwise a new one
is generated. Every reply carries the id in the same header.

Why it exists: the id is written into logs and traces (M1). A free-form value
could carry line breaks or fake log entries (log injection), or be enormous.
Replacing, rather than refusing, a bad value keeps the request working: a
missing or odd request id is never the visitor's fault (ADR 0003, section 5).

Where it fits: an ASGI middleware that app.py adds to the application.
Starlette's own error middleware sits outside it, so a reply for an unexpected
failure bypasses this layer; error replies therefore set the header themselves
(errors.py). It is written as plain ASGI rather than with Starlette's
BaseHTTPMiddleware because it must not hold back the chat stream (M1): it only
adds a header to the start of each reply.

Must not: log or store anything, or trust any other header.

Decision: docs/adr/0003-api-contract-v0.md, section 5.
"""

import re
import uuid

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from assistant_api.contract.models import REQUEST_ID_PATTERN

REQUEST_ID_HEADER = "X-Request-Id"

_RAW_HEADER_NAME = REQUEST_ID_HEADER.lower().encode("ascii")
# fullmatch with an anchored pattern: the whole value must match, and a trailing
# line break cannot slip past `$`.
_VALID_REQUEST_ID = re.compile(REQUEST_ID_PATTERN)


def new_request_id() -> str:
    """Return a fresh random request id (a version 4 UUID, lowercase)."""
    return str(uuid.uuid4())


def resolve_request_id(raw_headers: list[tuple[bytes, bytes]]) -> str:
    """Choose the request id for one request.

    Args:
        raw_headers: The request's headers as ASGI gives them (lowercase names).

    Returns:
        The client's value if exactly one `X-Request-Id` header was sent and it
        is a lowercase UUID; otherwise a new id. Repeated headers are treated as
        malformed, because which one counts would be ambiguous.
    """
    values = [value for name, value in raw_headers if name == _RAW_HEADER_NAME]
    if len(values) == 1:
        try:
            candidate = values[0].decode("ascii")
        except UnicodeDecodeError:
            return new_request_id()
        if _VALID_REQUEST_ID.fullmatch(candidate):
            return candidate
    return new_request_id()


def request_id_of(request: Request) -> str:
    """Return the id chosen for this request by the middleware.

    Falls back to a new id if the middleware did not run (for example, a reply
    produced before it), so an error reply always has one.
    """
    request_id = getattr(request.state, "request_id", None)
    return request_id if isinstance(request_id, str) else new_request_id()


class RequestIdMiddleware:
    """ASGI middleware that resolves the request id and adds it to every reply."""

    def __init__(self, app: ASGIApp) -> None:
        """Wrap the next application layer.

        Args:
            app: The layer to call for each request.
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Handle one ASGI event: HTTP requests get an id, anything else passes through."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = resolve_request_id(scope.get("headers", []))
        # Request.state reads scope["state"]. The same scope dict reaches the
        # error handlers, including the one for unexpected failures.
        scope.setdefault("state", {})["request_id"] = request_id

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                # Error replies set the header themselves; do not add a second.
                if REQUEST_ID_HEADER not in headers:
                    headers.append(REQUEST_ID_HEADER, request_id)
            await send(message)

        await self.app(scope, receive, send_with_request_id)
