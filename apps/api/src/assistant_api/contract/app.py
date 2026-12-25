"""The contract version 0 application: every endpoint declared, none implemented.

Purpose: declare the six public endpoints with their real parameters, bodies,
replies and errors, so that packages/contract/openapi.json is complete and the
request rules are enforced and tested now. Every endpoint answers 501
`not_implemented`, after validation: a badly formed request already gets 422.

Why it exists: milestone M1 builds the runtime against this contract. Answering
501 everywhere, including /health and /version, makes it impossible to mistake
this skeleton for a working service (ADR 0003, section 8).

Where it fits: M1 replaces the bodies of these endpoint functions with real
behaviour, keeping their declarations, so the drift test keeps proving that the
code matches the published file.

Must not:
- be deployed, or get a server program (no uvicorn) before M1;
- serve the document or documentation pages (`/openapi.json`, `/docs`,
  `/redoc` are switched off): the file in the repository is the publication;
- declare the admin API or /metrics, which are private (ADR 0003, section 3).

Decision: docs/adr/0003-api-contract-v0.md.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Header, Path, Request, Response, Security
from fastapi.security import HTTPBearer

from assistant_api.contract.edge import enforce_edge_rules
from assistant_api.contract.errors import install_error_handlers, not_implemented
from assistant_api.contract.models import (
    ASSISTANT_ID_PATTERN,
    CONTRACT_VERSION,
    SESSION_ID_PATTERN,
    AssistantInfo,
    ChatRequest,
    ChatStreamEvent,
    ErrorBody,
    HealthStatus,
    SessionHistory,
    VersionInfo,
)
from assistant_api.contract.request_id import RequestIdMiddleware

#: The service key of portfolio mode, published as the security scheme
#: "serviceKey". auto_error=False: in standalone mode there is no key, and from
#: M1 the server, not this declaration, decides when one is required (failing
#: closed, compared in constant time). The scheme is marked optional in the
#: document by openapi.py.
SERVICE_KEY = HTTPBearer(
    scheme_name="serviceKey",
    description=(
        "Required on every `/v1` request in portfolio mode; not used in standalone mode. Never "
        "accepted for the admin API."
    ),
    auto_error=False,
)

AssistantIdPath = Annotated[
    str,
    Path(
        pattern=ASSISTANT_ID_PATTERN,
        description="The assistant, for example `portfolio`. An unknown id gives 404.",
    ),
]
SessionIdHeader = Annotated[
    str,
    Header(
        alias="X-Session-Id",
        pattern=SESSION_ID_PATTERN,
        description=(
            "The session id. A secret: whoever holds it can read the conversation. Never put it "
            "in a URL."
        ),
    ),
]

_RETRY_AFTER = {"Retry-After": {"$ref": "#/components/headers/Retry-After"}}

# Error replies, by status. Each endpoint lists the ones it can give.
_ERRORS: dict[int, dict[str, Any]] = {
    401: {"description": "Missing or wrong service key (`unauthorized`)."},
    403: {"description": "Recording notice not accepted (`notice_not_accepted`)."},
    404: {
        "description": "Unknown assistant or session (`assistant_not_found`, `session_not_found`)."
    },
    409: {"description": "This visitor already has an active session (`session_already_active`)."},
    410: {"description": "The session has ended (`session_ended`)."},
    413: {"description": "The request body is larger than 32 KiB (`request_too_large`)."},
    422: {
        "description": (
            "The request is badly formed (`invalid_request`, `message_too_long`). This includes "
            "any query string, and a repeated `Authorization`, `X-Session-Id` or `X-Client-IP` "
            "header."
        )
    },
    429: {
        "description": "Too many messages, or the assistant is busy (`rate_limited`, `busy`).",
        "headers": _RETRY_AFTER,
    },
    500: {"description": "Unexpected failure (`internal_error`)."},
    501: {"description": "Not implemented yet: contract version 0 (`not_implemented`)."},
    503: {
        "description": (
            "All session places are taken, or the assistant is switched off (`capacity_reached`, "
            "`assistant_disabled`, `unavailable`)."
        ),
        "headers": _RETRY_AFTER,
    },
}


def _errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """Return the error replies for the given statuses, each with the error body."""
    return {status: {"model": ErrorBody, **_ERRORS[status]} for status in statuses}


# Every /v1 endpoint accepts the optional service key.
v1 = APIRouter(prefix="/v1/assistants/{assistant_id}", dependencies=[Security(SERVICE_KEY)])
service = APIRouter(dependencies=[Security(SERVICE_KEY)])


@v1.post(
    "/chat",
    operation_id="chat",
    summary="Send one message and receive the answer as a stream",
    response_model=None,
    responses={
        200: {
            "model": ChatStreamEvent,
            "description": (
                "A `text/event-stream`. Read it with `fetch` (EventSource cannot send a body or "
                "headers). Closing the stream stops the answer."
            ),
            "headers": {"X-Accel-Buffering": {"$ref": "#/components/headers/X-Accel-Buffering"}},
        },
        **_errors(401, 403, 404, 409, 410, 413, 422, 429, 500, 501, 503),
    },
)
async def chat(request: Request, assistant_id: AssistantIdPath, body: ChatRequest) -> Response:
    """Stream the answer to one message (version 0: not implemented)."""
    return not_implemented(request)


@v1.get(
    "/session",
    operation_id="getSession",
    summary="Get the conversation so far",
    response_model=SessionHistory,
    responses=_errors(401, 404, 410, 422, 500, 501, 503),
)
async def get_session(
    request: Request, assistant_id: AssistantIdPath, x_session_id: SessionIdHeader
) -> Response:
    """Return the conversation of the session in `X-Session-Id` (version 0: not implemented)."""
    return not_implemented(request)


@v1.post(
    "/session/end",
    operation_id="endSession",
    summary="End the session and free its place; the record is kept",
    status_code=204,
    response_class=Response,
    responses={
        204: {"description": "Ended. A later request with this session id gets 410."},
        **_errors(401, 404, 410, 422, 500, 501, 503),
    },
)
async def end_session(
    request: Request, assistant_id: AssistantIdPath, x_session_id: SessionIdHeader
) -> Response:
    """End the session named in `X-Session-Id` (version 0: not implemented)."""
    return not_implemented(request)


@v1.get(
    "/info",
    operation_id="getInfo",
    summary="Public metadata of the assistant",
    response_model=AssistantInfo,
    responses=_errors(401, 404, 422, 500, 501, 503),
)
async def get_info(request: Request, assistant_id: AssistantIdPath) -> Response:
    """Return the assistant's name, welcome message and notice (version 0: not implemented)."""
    return not_implemented(request)


@service.get(
    "/health",
    operation_id="getHealth",
    summary="Health of the service",
    response_model=HealthStatus,
    responses={
        503: {"model": HealthStatus, "description": "Not healthy (`status` is `unavailable`)."},
        **_errors(422, 500, 501),
    },
)
async def get_health(request: Request) -> Response:
    """Report whether the service works (version 0: not implemented)."""
    return not_implemented(request)


@service.get(
    "/version",
    operation_id="getVersion",
    summary="Versions in use",
    response_model=VersionInfo,
    responses=_errors(422, 500, 501),
)
async def get_version(request: Request) -> Response:
    """Report the contract version and, to identified callers, more (version 0: not implemented)."""
    return not_implemented(request)


def create_app() -> FastAPI:
    """Build the contract version 0 application.

    Returns:
        A FastAPI application with the six public endpoints, the request-id
        middleware and the error handlers. It reads no settings and starts
        nothing: building it has no side effects.
    """
    app = FastAPI(
        title="Assistant API",
        version=CONTRACT_VERSION,
        summary="Public API of the self-hosted assistant platform.",
        description=(
            "Contract version 0: it may still change until the portfolio adopts it. Generated "
            "from the server code; do not edit. Plain-language guide: docs/contract.md."
        ),
        license_info={"name": "MIT", "identifier": "MIT"},
        # The document is published as packages/contract/openapi.json, not served.
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        # No automatic redirect from `/health/` to `/health`: Starlette builds
        # that redirect from the request's Host header (a value the caller
        # controls, which a cache behind a proxy could store) and answers
        # outside the error format. A wrong path gets 404 `not_found` instead.
        redirect_slashes=False,
        # Query strings and repeated single-value headers are refused on every
        # endpoint (edge.py).
        dependencies=[Depends(enforce_edge_rules)],
    )
    app.add_middleware(RequestIdMiddleware)
    install_error_handlers(app)
    app.include_router(v1)
    app.include_router(service)
    return app
