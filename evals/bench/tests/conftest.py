"""Test helpers: a fake OpenAI-compatible model server and a complete settings set.

Why a fake server: tests must be deterministic and need no real model. The
server runs in a background thread on 127.0.0.1 with a free port, and each
test chooses what it sends (tokens, thinking, errors, pauses).
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@dataclass
class Behaviour:
    """What the fake server does for each chat request."""

    tokens: list[str] = field(default_factory=lambda: ["Hello", " there", ",", " friend", "."])
    reasoning: list[str] = field(default_factory=list)
    status: int = 200
    delay_before_first_s: float = 0.0
    pause_after_first_s: float = 0.0
    keepalive_after_first_s: float = 0.0
    send_usage: bool = True
    requests: list[dict[str, object]] = field(default_factory=list)


def _handler(behaviour: Behaviour) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            """Keep test output quiet."""

        def do_GET(self) -> None:
            if self.path == "/api/ps":
                body = json.dumps({"models": [{"name": "fake", "size": 10, "size_vram": 0}]})
                self._send(200, body.encode(), "application/json")
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            behaviour.requests.append(json.loads(self.rfile.read(length)))
            if behaviour.status != 200:
                self._send(behaviour.status, b"internal details that must not leak", "text/plain")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            time.sleep(behaviour.delay_before_first_s)
            chunks = [{"reasoning": r} for r in behaviour.reasoning]
            chunks += [{"content": t} for t in behaviour.tokens]
            try:
                for index, delta in enumerate(chunks):
                    self._event({"choices": [{"index": 0, "delta": delta}]})
                    if index == 0:
                        time.sleep(behaviour.pause_after_first_s)
                        # Lines without text: they keep the connection alive
                        # but are no progress (a stall the client must notice).
                        until = time.monotonic() + behaviour.keepalive_after_first_s
                        while time.monotonic() < until:
                            self.wfile.write(b": keep-alive\n\n")
                            self.wfile.flush()
                            time.sleep(0.05)
                if behaviour.send_usage:
                    usage = {"prompt_tokens": 123, "completion_tokens": len(chunks)}
                    self._event({"choices": [], "usage": usage})
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass  # the client gave up (timeout tests)

        def _event(self, payload: dict[str, object]) -> None:
            self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())
            self.wfile.flush()

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


@dataclass
class FakeServer:
    """A running fake server: its base URL and its adjustable behaviour."""

    base_url: str
    behaviour: Behaviour


@pytest.fixture
def fake_server() -> Iterator[FakeServer]:
    """Start the fake server on a free local port for one test."""
    behaviour = Behaviour()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(behaviour))
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield FakeServer(f"http://127.0.0.1:{server.server_address[1]}/v1", behaviour)
    finally:
        server.shutdown()
        server.server_close()


def unquote(value: str) -> str:
    """Remove one pair of surrounding quotes, as `uv run --env-file` does.

    Only what .env.example uses: a value wrapped in single quotes is taken
    literally; double quotes are removed too. Unquoted values stay as they are.
    """
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def env_example_values() -> dict[str, str]:
    """The variables and values of the repository's .env.example, quotes removed."""
    pattern = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")
    values: dict[str, str] = {}
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        match = pattern.match(line.strip())
        if match:
            values[match.group(1)] = unquote(match.group(2))
    return values


@pytest.fixture
def environ(tmp_path: Path) -> dict[str, str]:
    """The documented settings, adjusted for fast tests against the fake server."""
    values = env_example_values()
    values.update(
        {
            "BENCH_MODEL": "fake-model",
            "BENCH_LENGTHS": "300",
            "BENCH_RUNS": "2",
            "BENCH_WARMUP": "0",
            "BENCH_OUTPUT_DIR": str(tmp_path / "results"),
        }
    )
    return values
