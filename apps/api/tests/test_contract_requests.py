"""Behaviour tests for how the version 0 application answers requests.

Why: version 0 has no behaviour, but its rules at the edge already apply
(ADR 0003, sections 4, 5, 7 and 8): every endpoint answers 501 after
validation, badly formed requests get 422, every reply carries a request id,
and no reply echoes the caller's input or reveals internals. Each rule has a
passing and a refusing case here. Requests run in-process (no network).

Test payloads are harmless canaries (for example ``<script>alert(1)</script>``).
"""

import re
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from assistant_api.contract.app import create_app
from assistant_api.contract.errors import ErrorCode, describe_validation_error, error_response
from assistant_api.contract.models import MAX_MESSAGE_CHARS, REQUEST_ID_PATTERN

SESSION_ID = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNO_-"
VALID_REQUEST_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
CANARY = "<script>alert(1)</script>"
CHAT = "/v1/assistants/portfolio/chat"
SESSION = "/v1/assistants/portfolio/session"
END = "/v1/assistants/portfolio/session/end"
INFO = "/v1/assistants/portfolio/info"

#: One valid request per endpoint.
VALID_REQUESTS: list[tuple[str, str, dict[str, Any]]] = [
    ("POST", CHAT, {"json": {"message": "Hello", "locale": "en"}}),
    ("GET", SESSION, {"headers": {"X-Session-Id": SESSION_ID}}),
    ("POST", END, {"headers": {"X-Session-Id": SESSION_ID}}),
    ("GET", INFO, {}),
    ("GET", "/health", {}),
    ("GET", "/version", {}),
]


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def _chat(client: TestClient, **body: Any) -> Any:
    return client.post(CHAT, json={"message": "Hello", "locale": "en", **body})


def _assert_error(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status
    body: dict[str, Any] = response.json()
    assert body["code"] == code
    assert set(body) == {"code", "message", "request_id"}
    assert re.fullmatch(REQUEST_ID_PATTERN, body["request_id"])
    assert response.headers.get_list("X-Request-Id") == [body["request_id"]]
    return body


# --- 501 everywhere, after validation ------------------------------------------


@pytest.mark.parametrize(("method", "url", "options"), VALID_REQUESTS)
def test_every_endpoint_answers_not_implemented_in_the_error_format(
    client: TestClient, method: str, url: str, options: dict[str, Any]
) -> None:
    _assert_error(client.request(method, url, **options), 501, "not_implemented")


def test_accepts_the_optional_service_key_and_client_address_headers(client: TestClient) -> None:
    headers = {"Authorization": "Bearer placeholder-not-a-key", "X-Client-IP": "192.0.2.1"}
    _assert_error(client.get(INFO, headers=headers), 501, "not_implemented")


def test_accepts_a_chat_request_with_every_field(client: TestClient) -> None:
    response = _chat(client, session_id=SESSION_ID, notice_ack_version="2026-12.v1")
    _assert_error(response, 501, "not_implemented")


# --- Request ids ---------------------------------------------------------------


def test_keeps_a_valid_request_id(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-Id": VALID_REQUEST_ID})
    assert _assert_error(response, 501, "not_implemented")["request_id"] == VALID_REQUEST_ID


@pytest.mark.parametrize(
    "sent",
    [
        VALID_REQUEST_ID.upper(),
        VALID_REQUEST_ID + "0",
        "not-a-uuid; echo CANARY",
        "",
        "x" * 1000,
    ],
)
def test_replaces_a_malformed_request_id_instead_of_refusing(client: TestClient, sent: str) -> None:
    response = client.get("/health", headers={"X-Request-Id": sent})
    assert _assert_error(response, 501, "not_implemented")["request_id"] != sent


def test_replaces_a_request_id_sent_twice(client: TestClient) -> None:
    headers = [("X-Request-Id", VALID_REQUEST_ID), ("X-Request-Id", VALID_REQUEST_ID)]
    response = client.get("/health", headers=headers)
    assert _assert_error(response, 501, "not_implemented")["request_id"] != VALID_REQUEST_ID


def test_gives_each_request_its_own_new_id(client: TestClient) -> None:
    first = client.get("/health").headers["X-Request-Id"]
    second = client.get("/health").headers["X-Request-Id"]
    assert first != second


# --- The message ---------------------------------------------------------------


def test_accepts_a_message_at_the_ceiling(client: TestClient) -> None:
    _assert_error(_chat(client, message="a" * MAX_MESSAGE_CHARS), 501, "not_implemented")


def test_counts_characters_not_bytes(client: TestClient) -> None:
    # Each of these is one code point but four bytes in UTF-8.
    _assert_error(
        _chat(client, message="\N{GRINNING FACE}" * MAX_MESSAGE_CHARS), 501, "not_implemented"
    )


def test_refuses_a_message_over_the_ceiling(client: TestClient) -> None:
    body = _assert_error(
        _chat(client, message="a" * (MAX_MESSAGE_CHARS + 1)), 422, "message_too_long"
    )
    assert str(MAX_MESSAGE_CHARS) in body["message"]


def test_checks_the_length_before_removing_control_characters(client: TestClient) -> None:
    # Removal must never let more text through than the ceiling allows.
    message = "a" * (MAX_MESSAGE_CHARS - 1) + "\x00\x00"
    _assert_error(_chat(client, message=message), 422, "message_too_long")


@pytest.mark.parametrize("message", ["", "   ", "\n\t \r\n", "\x00\x07\x1b", "\x00 \x7f \x9f"])
def test_refuses_a_message_with_no_visible_text(client: TestClient, message: str) -> None:
    _assert_error(_chat(client, message=message), 422, "invalid_request")


def test_accepts_a_message_with_control_characters_around_visible_text(client: TestClient) -> None:
    _assert_error(_chat(client, message="\x1b[31mHello\x00"), 501, "not_implemented")


def test_refuses_a_message_with_an_unpaired_surrogate(client: TestClient) -> None:
    # Not a valid character; it could not be stored or shown.
    response = client.post(
        CHAT,
        content=b'{"message": "Hello \\ud800", "locale": "en"}',
        headers={"Content-Type": "application/json"},
    )
    _assert_error(response, 422, "invalid_request")


# --- Other fields --------------------------------------------------------------


@pytest.mark.parametrize("field", [CANARY, "canary_field_42"])
def test_refuses_an_unknown_field_without_repeating_its_name(
    client: TestClient, field: str
) -> None:
    # "canary_field_42" looks like a declared name, so only the rule for
    # unknown fields (not the field-name filter) keeps it out of the reply.
    body = _assert_error(_chat(client, **{field: "x"}), 422, "invalid_request")
    assert field not in body["message"]
    assert "unknown field" in body["message"]


def test_refuses_a_body_that_is_not_sent_as_json(client: TestClient) -> None:
    # A page on another site can send a plain-text POST without asking the
    # browser first; such a body is never read as JSON.
    response = client.post(
        CHAT,
        content=b'{"message": "Hello", "locale": "en"}',
        headers={"Content-Type": "text/plain"},
    )
    _assert_error(response, 422, "invalid_request")


# --- Edge rules: no query strings, no repeated single-value headers ------------


@pytest.mark.parametrize(("method", "url", "options"), VALID_REQUESTS)
def test_refuses_any_query_string_without_repeating_it(
    client: TestClient, method: str, url: str, options: dict[str, Any]
) -> None:
    # A session id put in the URL by mistake must fail loudly, not succeed
    # while the secret lands in logs.
    response = client.request(method, f"{url}?session_id={SESSION_ID}", **options)
    body = _assert_error(response, 422, "invalid_request")
    assert "query" in body["message"]
    assert SESSION_ID not in response.text


@pytest.mark.parametrize("header", ["Authorization", "X-Session-Id", "X-Client-IP"])
def test_refuses_a_single_value_header_sent_twice(client: TestClient, header: str) -> None:
    value = {
        "Authorization": "Bearer placeholder-not-a-key",
        "X-Session-Id": SESSION_ID,
        "X-Client-IP": "192.0.2.1",
    }[header]
    headers = [(header, value), (header, value)]
    if header != "X-Session-Id":
        headers.append(("X-Session-Id", SESSION_ID))
    body = _assert_error(client.get(SESSION, headers=headers), 422, "invalid_request")
    assert f"header {header} sent more than once" in body["message"]
    assert value not in str(body)


@pytest.mark.parametrize("url", ["/health/", "/v1/assistants/portfolio/info/"])
def test_a_trailing_slash_gets_not_found_and_no_redirect(client: TestClient, url: str) -> None:
    # Starlette's redirect would be built from the Host header, a value the
    # caller controls.
    response = client.get(url, headers={"Host": "attacker.example"}, follow_redirects=False)
    _assert_error(response, 404, "not_found")
    assert "location" not in response.headers


@pytest.mark.parametrize(
    "body",
    [
        {"locale": "en"},
        {"message": "Hello"},
        {"message": "Hello", "locale": "fr"},
        {"message": 42, "locale": "en"},
        {"message": ["Hello"], "locale": "en"},
    ],
)
def test_refuses_a_missing_or_wrongly_typed_field(client: TestClient, body: dict[str, Any]) -> None:
    _assert_error(client.post(CHAT, json=body), 422, "invalid_request")


@pytest.mark.parametrize(
    "session_id",
    [
        SESSION_ID[:-1],
        SESSION_ID + "a",
        SESSION_ID[:-1] + "+",
        SESSION_ID[:-1] + "=",
        SESSION_ID + "\n",
    ],
)
def test_refuses_a_malformed_session_id_in_the_body(client: TestClient, session_id: str) -> None:
    _assert_error(_chat(client, session_id=session_id), 422, "invalid_request")


@pytest.mark.parametrize("url", [SESSION, END])
@pytest.mark.parametrize("session_id", [None, "", SESSION_ID[:-1], SESSION_ID[:-1] + "%"])
def test_refuses_a_missing_or_malformed_session_header(
    client: TestClient, url: str, session_id: str | None
) -> None:
    headers = {} if session_id is None else {"X-Session-Id": session_id}
    method = "GET" if url == SESSION else "POST"
    body = _assert_error(client.request(method, url, headers=headers), 422, "invalid_request")
    assert "X-Session-Id" in body["message"]


@pytest.mark.parametrize(
    "assistant_id",
    ["Portfolio", "p", "1portfolio", "x" * 33, "port_folio", "portfolio%0A", "-portfolio"],
)
def test_refuses_a_malformed_assistant_id(client: TestClient, assistant_id: str) -> None:
    _assert_error(client.get(f"/v1/assistants/{assistant_id}/info"), 422, "invalid_request")


@pytest.mark.parametrize("version", ["", "1 2", "x" * 33, "v1/2", "v1\n"])
def test_refuses_a_malformed_notice_version(client: TestClient, version: str) -> None:
    _assert_error(_chat(client, notice_ack_version=version), 422, "invalid_request")


def test_refuses_a_body_that_is_not_json(client: TestClient) -> None:
    response = client.post(
        CHAT, content=b'{"message": "Hello",', headers={"Content-Type": "application/json"}
    )
    body = _assert_error(response, 422, "invalid_request")
    assert "not valid JSON" in body["message"]


# --- Nothing echoed, nothing revealed ----------------------------------------


def test_never_echoes_the_rejected_input(client: TestClient) -> None:
    response = _chat(client, locale=CANARY, message=CANARY * 1000)
    assert CANARY not in response.text
    assert "detail" not in response.json()


def test_answers_an_unknown_address_in_the_error_format(client: TestClient) -> None:
    _assert_error(client.get("/v1/assistants/portfolio/unknown"), 404, "not_found")


@pytest.mark.parametrize("url", ["/docs", "/redoc", "/openapi.json", "/metrics", "/admin/v1/"])
def test_serves_no_documentation_pages_and_no_private_endpoints(
    client: TestClient, url: str
) -> None:
    _assert_error(client.get(url), 404, "not_found")


def test_answers_a_wrong_method_in_the_error_format(client: TestClient) -> None:
    response = client.get(CHAT)
    _assert_error(response, 405, "method_not_allowed")
    assert response.headers["Allow"] == "POST"


def test_an_unexpected_failure_gives_a_generic_reply_with_a_request_id() -> None:
    app: FastAPI = create_app()

    async def fail() -> None:
        msg = "internal detail CANARY"
        raise RuntimeError(msg)

    app.add_api_route("/fail", fail)
    response = TestClient(app, raise_server_exceptions=False).get(
        "/fail", headers={"X-Request-Id": VALID_REQUEST_ID}
    )
    body = _assert_error(response, 500, "internal_error")
    assert body["request_id"] == VALID_REQUEST_ID
    assert "CANARY" not in response.text


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (400, "invalid_request"),
        (401, "unauthorized"),
        (413, "request_too_large"),
        (429, "rate_limited"),
        (502, "internal_error"),
    ],
)
def test_router_errors_get_their_documented_code_and_a_fixed_sentence(
    status: int, code: str
) -> None:
    app: FastAPI = create_app()

    async def refuse() -> None:
        # A lowercase request-id header must not produce a second X-Request-Id.
        raise HTTPException(
            status_code=status,
            detail="internal detail CANARY",
            headers={"x-request-id": "forged", "X-Extra": "kept"},
        )

    app.add_api_route("/refuse", refuse)
    response = TestClient(app).get("/refuse")
    _assert_error(response, status, code)
    assert "CANARY" not in response.text
    assert response.headers["X-Extra"] == "kept"


def test_a_reply_that_asks_to_wait_says_how_long_in_body_and_header() -> None:
    app: FastAPI = create_app()

    async def busy(request: Request) -> JSONResponse:
        return error_response(request, 429, ErrorCode.BUSY, "The assistant is busy.", retry_after=5)

    app.add_api_route("/busy", busy)
    response = TestClient(app).get("/busy")
    assert response.status_code == 429
    assert response.json()["retry_after"] == 5
    assert response.headers["Retry-After"] == "5"


def test_an_empty_error_list_still_gives_a_sentence() -> None:
    assert describe_validation_error([]) == (
        ErrorCode.INVALID_REQUEST,
        "The request is badly formed.",
    )


# --- Request ids on replies that M1 adds ---------------------------------------


def test_replaces_a_request_id_that_is_not_ascii(client: TestClient) -> None:
    sent = (VALID_REQUEST_ID[:-1] + "\xe9").encode("latin-1")
    response = client.get("/health", headers={b"X-Request-Id": sent})
    assert _assert_error(response, 501, "not_implemented")["request_id"] != VALID_REQUEST_ID


def test_adds_the_request_id_to_successful_replies_once() -> None:
    app: FastAPI = create_app()

    async def ok() -> dict[str, str]:
        return {"status": "ok"}

    app.add_api_route("/ok", ok)
    response = TestClient(app).get("/ok", headers={"X-Request-Id": VALID_REQUEST_ID})
    assert response.status_code == 200
    assert response.headers.get_list("X-Request-Id") == [VALID_REQUEST_ID]


def test_lets_server_start_and_stop_events_pass_through() -> None:
    # Entering the client runs the application's start-up and shutdown events,
    # which are not HTTP requests and get no request id.
    with TestClient(create_app()) as client:
        _assert_error(client.get("/health"), 501, "not_implemented")
