"""Behaviour tests for the published contract file, packages/contract/openapi.json.

Why: the committed file is what clients build against (ADR 0003, section 1).
These tests fail when the code and the file drift apart, when the file stops
being valid OpenAPI, or when a contract rule that the document itself must
show (no session id in a URL, optional service key, request ids everywhere,
the stream schema, no private endpoints) is lost.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from openapi_spec_validator import validate

from assistant_api.contract.app import create_app
from assistant_api.contract.models import CONTRACT_VERSION, MAX_MESSAGE_CHARS
from assistant_api.contract.openapi import CHAT_PATH, render_contract

REPO_ROOT = Path(__file__).resolve().parents[3]
CONTRACT_FILE = REPO_ROOT / "packages" / "contract" / "openapi.json"
REGENERATE = "uv run python -m assistant_api.contract export"

PUBLIC_OPERATIONS = {
    ("post", "/v1/assistants/{assistant_id}/chat"): "chat",
    ("get", "/v1/assistants/{assistant_id}/session"): "getSession",
    ("post", "/v1/assistants/{assistant_id}/session/end"): "endSession",
    ("get", "/v1/assistants/{assistant_id}/info"): "getInfo",
    ("get", "/health"): "getHealth",
    ("get", "/version"): "getVersion",
}


@pytest.fixture(scope="module")
def document() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(CONTRACT_FILE.read_text(encoding="utf-8"))
    return loaded


def _operations(document: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        (method, path, operation)
        for path, operations in document["paths"].items()
        for method, operation in operations.items()
    ]


def _resolve_component(document: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    if "$ref" not in item:
        return item
    _, kind, name = item["$ref"].removeprefix("#/").split("/")
    resolved: dict[str, Any] = document["components"][kind][name]
    return resolved


def test_the_committed_file_matches_the_code() -> None:
    assert CONTRACT_FILE.read_text(encoding="utf-8") == render_contract(create_app()), (
        f"packages/contract/openapi.json is out of date: run `{REGENERATE}` and commit it"
    )


def test_generating_the_document_twice_gives_the_same_text() -> None:
    assert render_contract(create_app()) == render_contract(create_app())


def test_the_committed_file_is_valid_openapi(document: dict[str, Any]) -> None:
    validate(document)
    assert document["openapi"].startswith("3.1")


def test_states_the_contract_version_and_its_licence(document: dict[str, Any]) -> None:
    assert document["info"]["version"] == CONTRACT_VERSION
    assert document["info"]["license"] == {"name": "MIT", "identifier": "MIT"}


def test_publishes_exactly_the_six_public_endpoints_with_stable_names(
    document: dict[str, Any],
) -> None:
    published = {(method, path): op["operationId"] for method, path, op in _operations(document)}
    assert published == PUBLIC_OPERATIONS


def test_leaves_out_the_admin_api_metrics_and_documentation_pages(
    document: dict[str, Any],
) -> None:
    for path in document["paths"]:
        assert not path.startswith("/admin")
        assert path not in {"/metrics", "/docs", "/redoc", "/openapi.json"}


def test_no_endpoint_can_carry_a_session_id_in_its_url(document: dict[str, Any]) -> None:
    # Path and query values end up in proxy logs, browser history and Referer
    # headers; the only URL parameter in the whole contract is the assistant id.
    for _, _, operation in _operations(document):
        for parameter in operation.get("parameters", []):
            resolved = _resolve_component(document, parameter)
            if resolved["in"] in {"path", "query"}:
                assert resolved["name"] == "assistant_id"


def test_session_endpoints_take_the_session_id_from_a_required_header(
    document: dict[str, Any],
) -> None:
    for path in (
        "/v1/assistants/{assistant_id}/session",
        "/v1/assistants/{assistant_id}/session/end",
    ):
        operation = next(iter(document["paths"][path].values()))
        header = next(p for p in operation["parameters"] if p.get("name") == "X-Session-Id")
        assert header["in"] == "header"
        assert header["required"] is True
        assert header["schema"]["pattern"] == "^[A-Za-z0-9_-]{43}$"


def test_every_endpoint_accepts_a_request_id_and_every_reply_carries_one(
    document: dict[str, Any],
) -> None:
    for _, _, operation in _operations(document):
        names = [_resolve_component(document, p)["name"] for p in operation["parameters"]]
        assert "X-Request-Id" in names
        for reply in operation["responses"].values():
            assert "X-Request-Id" in reply["headers"]


def test_the_service_key_is_optional_in_the_document(document: dict[str, Any]) -> None:
    # One file describes both modes; standalone mode has no key.
    assert document["components"]["securitySchemes"]["serviceKey"]["scheme"] == "bearer"
    for _, _, operation in _operations(document):
        assert operation["security"] == [{"serviceKey": []}, {}]


def test_the_client_address_header_is_declared_on_v1_endpoints_only(
    document: dict[str, Any],
) -> None:
    for _, path, operation in _operations(document):
        names = [_resolve_component(document, p)["name"] for p in operation["parameters"]]
        assert ("X-Client-IP" in names) == path.startswith("/v1/")


def test_the_chat_reply_is_a_stream_of_the_five_events(document: dict[str, Any]) -> None:
    reply = document["paths"][CHAT_PATH]["post"]["responses"]["200"]
    assert list(reply["content"]) == ["text/event-stream"]
    assert reply["content"]["text/event-stream"]["schema"] == {
        "$ref": "#/components/schemas/ChatStreamEvent"
    }
    assert "X-Accel-Buffering" in reply["headers"]
    events = document["components"]["schemas"]["ChatStreamEvent"]
    assert events["discriminator"]["propertyName"] == "event"
    assert set(events["discriminator"]["mapping"]) == {
        "session",
        "token",
        "sources",
        "done",
        "error",
    }


def test_the_chat_request_refuses_unknown_fields_and_bounds_the_message(
    document: dict[str, Any],
) -> None:
    schema = document["components"]["schemas"]["ChatRequest"]
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["message", "locale"]
    assert schema["properties"]["message"]["maxLength"] == MAX_MESSAGE_CHARS
    assert schema["properties"]["locale"]["const"] == "en"


def test_every_error_reply_uses_the_one_error_format(document: dict[str, Any]) -> None:
    error_ref = {"$ref": "#/components/schemas/ErrorBody"}
    for _, path, operation in _operations(document):
        for status, reply in operation["responses"].items():
            if status.startswith(("4", "5")) and not (path == "/health" and status == "503"):
                assert reply["content"]["application/json"]["schema"] == error_ref, (path, status)
    # FastAPI's own validation format, which echoes input, is not published.
    assert "HTTPValidationError" not in document["components"]["schemas"]


def test_error_codes_are_documented_text_not_a_closed_list(document: dict[str, Any]) -> None:
    # A closed list would make every new code a breaking change after M3.
    code = document["components"]["schemas"]["ErrorBody"]["properties"]["code"]
    assert code["type"] == "string"
    assert "enum" not in code
