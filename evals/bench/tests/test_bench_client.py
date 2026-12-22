"""Behaviour tests for the streaming client (llm_bench.client), against the fake server."""

from __future__ import annotations

import http.client
import ssl
from typing import Any

import pytest

from conftest import FakeServer
from llm_bench.client import Endpoint, RequestSettings, stream_chat

MESSAGES = [{"role": "user", "content": "hi"}]


def settings(**changes: Any) -> RequestSettings:
    values: dict[str, Any] = {
        "model": "fake-model",
        "max_tokens": 50,
        "temperature": 0.0,
        "seed": 1,
        "first_token_timeout_s": 5.0,
        "stall_timeout_s": 5.0,
        "extra_body": {},
    }
    values.update(changes)
    return RequestSettings(**values)


def test_records_every_token_and_the_servers_token_counts(fake_server: FakeServer) -> None:
    result = stream_chat(Endpoint.parse(fake_server.base_url), settings(), MESSAGES)
    assert result.error is None
    assert result.content_chunks == 5
    assert result.completion_tokens == 5
    assert result.prompt_tokens == 123
    assert len(result.token_times_s) == 5
    assert result.first_content_s is not None
    assert result.total_s is not None
    assert result.token_times_s == sorted(result.token_times_s)


def test_sends_the_fixed_settings_and_asks_for_usage(fake_server: FakeServer) -> None:
    stream_chat(Endpoint.parse(fake_server.base_url), settings(), MESSAGES)
    body = fake_server.behaviour.requests[0]
    assert body["model"] == "fake-model"
    assert body["stream"] is True
    assert body["stream_options"] == {"include_usage": True}
    assert body["max_tokens"] == 50


def test_counts_thinking_separately_and_waits_for_visible_text(fake_server: FakeServer) -> None:
    fake_server.behaviour.reasoning = ["hmm", " let me think"]
    result = stream_chat(Endpoint.parse(fake_server.base_url), settings(), MESSAGES)
    assert result.reasoning_chunks == 2
    assert result.content_chunks == 5
    assert result.first_token_s is not None
    assert result.first_content_s is not None
    assert result.first_content_s >= result.first_token_s


def test_signals_each_text_chunk_as_answer_or_thinking(fake_server: FakeServer) -> None:
    fake_server.behaviour.reasoning = ["hmm"]
    seen: list[bool] = []
    stream_chat(Endpoint.parse(fake_server.base_url), settings(), MESSAGES, on_chunk=seen.append)
    assert seen == [False, True, True, True, True, True]  # usage event is not a chunk


def test_reports_a_server_error_without_its_body(fake_server: FakeServer) -> None:
    fake_server.behaviour.status = 500
    result = stream_chat(Endpoint.parse(fake_server.base_url), settings(), MESSAGES)
    assert result.error == "http status 500"


def test_stops_when_the_first_token_takes_too_long(fake_server: FakeServer) -> None:
    fake_server.behaviour.delay_before_first_s = 1.0
    result = stream_chat(
        Endpoint.parse(fake_server.base_url), settings(first_token_timeout_s=0.2), MESSAGES
    )
    assert result.error == "first token timeout"


def test_stops_when_the_answer_stalls(fake_server: FakeServer) -> None:
    fake_server.behaviour.pause_after_first_s = 1.0
    result = stream_chat(
        Endpoint.parse(fake_server.base_url), settings(stall_timeout_s=0.2), MESSAGES
    )
    assert result.error == "stall timeout"
    assert result.first_token_s is not None


def test_stops_when_only_keep_alive_lines_arrive_after_the_first_token(
    fake_server: FakeServer,
) -> None:
    fake_server.behaviour.keepalive_after_first_s = 1.0
    result = stream_chat(
        Endpoint.parse(fake_server.base_url), settings(stall_timeout_s=0.3), MESSAGES
    )
    assert result.error == "stall timeout"


def test_reports_an_unreachable_server_as_a_connection_error() -> None:
    # Port 9 on loopback is normally closed; nothing leaves the machine.
    result = stream_chat(Endpoint.parse("http://127.0.0.1:9/v1"), settings(), MESSAGES)
    assert result.error is not None
    assert result.error.startswith("connection error")


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.org/v1",
        "http://user:secret@127.0.0.1:11434/v1",
        "http://127.0.0.1:11434/v1?x=1",
        "http:///v1",
    ],
)
def test_rejects_unsafe_or_malformed_base_urls(url: str) -> None:
    with pytest.raises(ValueError, match="base URL"):
        Endpoint.parse(url)


def test_https_connections_require_a_valid_certificate_and_matching_hostname() -> None:
    # Backs the semgrep suppression in client.https_connection(). The connection
    # object is only created, never opened: no network is used.
    conn = Endpoint.parse("https://model-server.invalid/v1").connect(1.0)
    assert isinstance(conn, http.client.HTTPSConnection)
    context = vars(conn)["_context"]
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True


@pytest.mark.parametrize(
    "field", ["model", "messages", "stream", "max_tokens", "max_completion_tokens", "n"]
)
def test_extra_fields_cannot_override_the_measured_settings(field: str) -> None:
    with pytest.raises(ValueError, match="extra_body may not set"):
        settings(extra_body={field: "x"})


@pytest.mark.parametrize(
    "changes",
    [
        {"max_tokens": 0},
        {"max_tokens": 30000},
        {"stall_timeout_s": float("nan")},
        {"first_token_timeout_s": float("inf")},
        {"temperature": float("nan")},
        {"temperature": -1.0},
    ],
)
def test_rejects_settings_that_would_break_or_overload_a_run(changes: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="must be"):
        settings(**changes)
