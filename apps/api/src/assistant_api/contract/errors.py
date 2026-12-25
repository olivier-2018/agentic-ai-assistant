"""The one error format of the API, and the handlers that enforce it.

Purpose: every error reply has the same JSON shape (`code`, `message`,
`request_id`, optional `retry_after`) and carries the `X-Request-Id` header,
whatever produced it: a refused request, an unknown path, an unexpected failure
or an endpoint that is not implemented yet.

Why it exists: FastAPI's own replies have other shapes, and its validation reply
(`{"detail": [...]}`) echoes the rejected input back to the caller. Echoing
input invites reflected-content tricks and can leak what a proxy added, so all
of those replies are replaced here (ADR 0003, section 7).

Where it fits: installed on the application by app.py; used by every endpoint.

Must not: put request content, exception text, stack traces, paths or versions
into a reply. Messages are fixed sentences; a refused request may name the
field, never its value. Details of unexpected failures belong in the server's
logs (M1), which the re-raise in Starlette's error middleware provides.

Decision: docs/adr/0003-api-contract-v0.md, section 7.
"""

import re
from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from assistant_api.contract.edge import HEADER_REPEATED, QUERY_NOT_ALLOWED
from assistant_api.contract.models import MAX_MESSAGE_CHARS
from assistant_api.contract.request_id import REQUEST_ID_HEADER, request_id_of


class ErrorCode(StrEnum):
    """Machine-readable error codes. Published as documented text, not a closed list."""

    UNAUTHORIZED = "unauthorized"
    NOTICE_NOT_ACCEPTED = "notice_not_accepted"
    ASSISTANT_NOT_FOUND = "assistant_not_found"
    SESSION_NOT_FOUND = "session_not_found"
    NOT_FOUND = "not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    SESSION_ALREADY_ACTIVE = "session_already_active"
    SESSION_ENDED = "session_ended"
    REQUEST_TOO_LARGE = "request_too_large"
    INVALID_REQUEST = "invalid_request"
    MESSAGE_TOO_LONG = "message_too_long"
    RATE_LIMITED = "rate_limited"
    BUSY = "busy"
    INTERNAL_ERROR = "internal_error"
    NOT_IMPLEMENTED = "not_implemented"
    CAPACITY_REACHED = "capacity_reached"
    ASSISTANT_DISABLED = "assistant_disabled"
    UNAVAILABLE = "unavailable"


# Router and framework errors with a documented code of their own. Any other
# 4xx becomes invalid_request, any 5xx internal_error.
_HTTP_ERRORS: dict[int, tuple[ErrorCode, str]] = {
    401: (ErrorCode.UNAUTHORIZED, "Missing or wrong service key."),
    404: (ErrorCode.NOT_FOUND, "There is nothing at this address."),
    405: (ErrorCode.METHOD_NOT_ALLOWED, "This method is not allowed here."),
    413: (ErrorCode.REQUEST_TOO_LARGE, "The request is too large."),
    429: (ErrorCode.RATE_LIMITED, "Too many requests."),
}

# Field names may appear in a refusal message only if they look like a declared
# name. Names a caller invented (an unknown body field) are never repeated.
_FIELD_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,63}")


def error_response(
    request: Request,
    status_code: int,
    code: ErrorCode,
    message: str,
    *,
    retry_after: int | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Build an error reply in the contract's format.

    Args:
        request: The request being answered; its request id goes into the body
            and the `X-Request-Id` header.
        status_code: The HTTP status.
        code: The machine-readable reason.
        message: A fixed, readable sentence. Never include request content.
        retry_after: Seconds to wait, when waiting helps; also sent as the
            `Retry-After` header. Left out of the body when not given.
        headers: Extra headers the status requires (for example `Allow` on 405).

    Returns:
        The JSON reply.
    """
    request_id = request_id_of(request)
    body: dict[str, Any] = {"code": code.value, "message": message, "request_id": request_id}
    # Headers are case-insensitive: drop any request id (and, when this reply
    # sets its own, any Retry-After) passed in, whatever its spelling, so the
    # reply never carries two different values.
    replaced = {REQUEST_ID_HEADER.lower()} | ({"retry-after"} if retry_after is not None else set())
    reply_headers = {
        name: value for name, value in (headers or {}).items() if name.lower() not in replaced
    }
    reply_headers[REQUEST_ID_HEADER] = request_id
    if retry_after is not None:
        body["retry_after"] = retry_after
        reply_headers["Retry-After"] = str(retry_after)
    return JSONResponse(body, status_code=status_code, headers=reply_headers)


def not_implemented(request: Request) -> JSONResponse:
    """Answer 501: the endpoint is declared in contract version 0 but has no behaviour yet."""
    return error_response(
        request, 501, ErrorCode.NOT_IMPLEMENTED, "This endpoint is not implemented yet."
    )


def describe_validation_error(errors: Sequence[Any]) -> tuple[ErrorCode, str]:
    """Turn pydantic's validation errors into a code and a message that echo nothing.

    Only the first error is described: one reason is enough for a client to fix
    its request, and a short message cannot carry much.

    Args:
        errors: The list from ``RequestValidationError.errors()``.

    Returns:
        ``message_too_long`` if the message exceeds the ceiling, otherwise
        ``invalid_request``, with a sentence naming at most the location.
    """
    for error in errors:
        if error.get("type") == "string_too_long" and tuple(error.get("loc", ())) == (
            "body",
            "message",
        ):
            return (
                ErrorCode.MESSAGE_TOO_LONG,
                f"The message is longer than {MAX_MESSAGE_CHARS} characters.",
            )
    first = errors[0] if errors else {}
    error_type = first.get("type")
    if error_type == "extra_forbidden":
        # The location would contain the caller's invented field name.
        where = "body: unknown field"
    elif error_type == "json_invalid":
        where = "body: not valid JSON"
    elif error_type == QUERY_NOT_ALLOWED:
        where = "query parameters are not accepted"
    elif error_type == HEADER_REPEATED:
        # The location holds a fixed header name from edge.py, never request text.
        where = f"header {first['loc'][1]} sent more than once"
    else:
        parts = [
            part
            for part in first.get("loc", ())
            if isinstance(part, str) and _FIELD_NAME.fullmatch(part)
        ]
        where = " ".join(parts)
    suffix = f" ({where})" if where else ""
    return ErrorCode.INVALID_REQUEST, f"The request is badly formed{suffix}."


def install_error_handlers(app: FastAPI) -> None:
    """Replace FastAPI's and Starlette's error replies with the contract's format.

    Args:
        app: The application to configure.
    """

    @app.exception_handler(RequestValidationError)
    async def _refused(request: Request, exc: RequestValidationError) -> JSONResponse:
        code, message = describe_validation_error(exc.errors())
        return error_response(request, 422, code, message)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        # Raised by the router itself (unknown path, wrong method) or, from M1,
        # by framework limits. The fixed sentences below replace exc.detail,
        # which is never shown to callers.
        known = _HTTP_ERRORS.get(exc.status_code)
        if known is not None:
            code, message = known
        elif exc.status_code < 500:
            code, message = ErrorCode.INVALID_REQUEST, "The request is badly formed."
        else:
            code, message = ErrorCode.INTERNAL_ERROR, "Something went wrong on our side."
        return error_response(request, exc.status_code, code, message, headers=exc.headers)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        # Fail closed with a generic reply. Starlette re-raises the exception
        # after this reply is sent, so the server still logs it in full.
        return error_response(
            request, 500, ErrorCode.INTERNAL_ERROR, "Something went wrong on our side."
        )
