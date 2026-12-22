"""Streaming client for the OpenAI-compatible chat completions API.

Purpose: send one streamed chat request and record *when* each piece of the
answer arrives, without interpreting quality. Everything else (metrics,
reports) is computed from the returned ``StreamResult``.

Why the standard library's ``http.client`` and not a third-party HTTP library:
the tool must run on the server with nothing installed, and ``http.client``
gives direct control over the socket timeout, which is needed to tell "the
model is still reading the prompt" (first-token timeout) from "the model
stopped mid-answer" (stall timeout). It also never follows redirects.

Security notes:
- The base URL comes from the operator who runs the tool on purpose against
  their own model server, so internal addresses are expected (this is not a
  server fetching user-supplied URLs). Still: only http/https, no credentials
  or query in the URL, no redirects, TLS verification left on for https.
- Everything received is bounded: per-line and total size limits, and time
  limits; nothing from the response body is echoed into error messages.
- ``extra_body`` cannot override the request fields the measurement relies on.
"""

from __future__ import annotations

import http.client
import json
import math
import socket
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass, field  # field: StreamResult's list default
from typing import Any
from urllib.parse import urlsplit

#: Largest single line accepted from the stream. A streamed event is far
#: smaller; a longer line means the server is not what we expect.
MAX_LINE_BYTES = 1024 * 1024
#: Largest total response accepted, as a guard against a runaway stream.
MAX_RESPONSE_BYTES = 16 * MAX_LINE_BYTES

#: Largest answer length accepted. ``max_tokens`` is the CPU protection on the
#: model server, so a typo such as 30000 must not get through.
MAX_MAX_TOKENS = 4096

#: Request fields the measurement depends on; ``extra_body`` may not set them.
#: ``max_completion_tokens`` is the newer name for ``max_tokens`` (it would lift
#: the cap) and ``n`` asks for several answers while only the first is measured.
PROTECTED_FIELDS = frozenset(
    {
        "model",
        "messages",
        "stream",
        "stream_options",
        "max_tokens",
        "max_completion_tokens",
        "n",
        "temperature",
        "seed",
    }
)


@dataclass(frozen=True)
class Endpoint:
    """A validated base URL of an OpenAI-compatible API, such as ``http://127.0.0.1:11434/v1``."""

    scheme: str
    host: str
    port: int
    base_path: str

    @classmethod
    def parse(cls, url: str) -> Endpoint:
        """Validate a base URL and split it into its parts.

        Raises:
            ValueError: if the scheme is not http/https, the host is missing, or
                the URL carries credentials, a query or a fragment.
        """
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            raise ValueError("the base URL must start with http:// or https://")
        if not parts.hostname:
            raise ValueError("the base URL needs a host")
        if parts.username or parts.password:
            # Credentials in URLs end up in shell history and logs.
            raise ValueError("credentials in the base URL are not allowed")
        if parts.query or parts.fragment:
            raise ValueError("the base URL must not contain a query or fragment")
        default_port = 443 if parts.scheme == "https" else 80
        return cls(
            scheme=parts.scheme,
            host=parts.hostname,
            port=parts.port or default_port,
            base_path=parts.path.rstrip("/"),
        )

    def connect(self, timeout_s: float) -> http.client.HTTPConnection:
        """Open a connection (not yet connected) with the given socket timeout."""
        if self.scheme == "https":
            return https_connection(self.host, self.port, timeout_s)
        return http.client.HTTPConnection(self.host, self.port, timeout=timeout_s)


def https_connection(host: str, port: int, timeout_s: float) -> http.client.HTTPSConnection:
    """An HTTPS connection that verifies the server's certificate and hostname.

    ``ssl.create_default_context()`` turns on certificate verification
    (``CERT_REQUIRED``) and hostname checking, using the system's trusted
    certificates; a test checks both.

    Static-analysis note: semgrep's ``httpsconnection-detected`` rule flags every
    use of ``HTTPSConnection``, because Python versions before 3.4.3 did not
    verify certificates by default. This project runs Python 3.12 and passes the
    verifying context explicitly, so the finding does not apply; the suppression
    below names only that rule (see docs/security.md, section 3.2).
    """
    context = ssl.create_default_context()
    # nosemgrep: python.lang.security.audit.httpsconnection-detected.httpsconnection-detected
    return http.client.HTTPSConnection(host, port, timeout=timeout_s, context=context)


@dataclass(frozen=True)
class RequestSettings:
    """Fixed generation settings, identical for every request of a benchmark.

    No defaults here: values come from the environment (see llm_bench.config
    and the root .env.example).
    """

    model: str
    max_tokens: int
    temperature: float
    seed: int
    first_token_timeout_s: float
    stall_timeout_s: float
    extra_body: dict[str, Any]

    def __post_init__(self) -> None:
        """Reject settings that would make the measurement meaningless or unsafe."""
        if not self.model:
            raise ValueError("model must not be empty")
        if not 1 <= self.max_tokens <= MAX_MAX_TOKENS:
            raise ValueError(f"max_tokens must be between 1 and {MAX_MAX_TOKENS}")
        # isfinite: NaN and infinity pass "<= 0" checks but break socket timeouts.
        timeouts = (self.first_token_timeout_s, self.stall_timeout_s)
        if not all(math.isfinite(t) and t > 0 for t in timeouts):
            raise ValueError("timeouts must be positive numbers")
        if not (math.isfinite(self.temperature) and self.temperature >= 0):
            raise ValueError("temperature must be a number of at least 0")
        overridden = PROTECTED_FIELDS & self.extra_body.keys()
        if overridden:
            raise ValueError(f"extra_body may not set: {', '.join(sorted(overridden))}")


@dataclass
class StreamResult:
    """What happened during one streamed request. Times are seconds after sending.

    ``token_times_s`` holds the arrival time of every chunk that carried text,
    visible answer or hidden "thinking" alike: both cost generation time.
    """

    first_byte_s: float | None = None
    first_token_s: float | None = None
    first_content_s: float | None = None
    token_times_s: list[float] = field(default_factory=list)
    content_chunks: int = 0
    reasoning_chunks: int = 0
    content_chars: int = 0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_s: float | None = None
    error: str | None = None


def build_body(settings: RequestSettings, messages: list[dict[str, str]]) -> dict[str, Any]:
    """Build the JSON request body: fixed settings first, then permitted extras."""
    body: dict[str, Any] = {
        "model": settings.model,
        "messages": messages,
        "stream": True,
        # Ask for token counts in the last event, so speed is computed from
        # real token counts rather than from the number of chunks.
        "stream_options": {"include_usage": True},
        "max_tokens": settings.max_tokens,
        "temperature": settings.temperature,
        "seed": settings.seed,
    }
    body.update(settings.extra_body)
    return body


def stream_chat(
    endpoint: Endpoint,
    settings: RequestSettings,
    messages: list[dict[str, str]],
    clock: Callable[[], float] = time.monotonic,
    on_chunk: Callable[[bool], None] | None = None,
) -> StreamResult:
    """Send one streamed chat request and record the arrival time of each chunk.

    Never raises for network or server problems: they are recorded in
    ``StreamResult.error`` so one failed run does not stop a benchmark.

    ``on_chunk`` (optional) is called for every chunk that carried text, with
    True for visible answer text and False for hidden thinking, so a progress
    display can show that a long request is still moving. It runs in the
    caller's thread and must be quick.

    Timeouts: until the first token the socket waits up to
    ``first_token_timeout_s`` (the model may need a long time to read a long
    prompt); after it, up to ``stall_timeout_s`` between chunks.
    """
    result = StreamResult()
    payload = json.dumps(build_body(settings, messages)).encode("utf-8")
    conn = endpoint.connect(settings.first_token_timeout_s)
    start = clock()
    try:
        conn.request(
            "POST",
            f"{endpoint.base_path}/chat/completions",
            body=payload,
            headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
        )
        # Keep the socket now: for responses that end by closing the connection,
        # getresponse() detaches it from `conn`, but the response still reads
        # from it, so its timeout can still be changed after the first token.
        sock = conn.sock
        response = conn.getresponse()
        if response.status != http.HTTPStatus.OK:
            # The body is not echoed: it may be large or contain server details.
            result.error = f"http status {response.status}"
            return result
        _read_stream(response, sock, settings, result, start, clock, on_chunk)
    except TimeoutError:
        result.error = "first token timeout" if result.first_token_s is None else "stall timeout"
    except (OSError, http.client.HTTPException) as exc:
        result.error = f"connection error: {type(exc).__name__}"
    finally:
        conn.close()
    if result.error is None:
        result.total_s = clock() - start
    return result


def _read_stream(
    response: http.client.HTTPResponse,
    sock: socket.socket | None,
    settings: RequestSettings,
    result: StreamResult,
    start: float,
    clock: Callable[[], float],
    on_chunk: Callable[[bool], None] | None,
) -> None:
    """Read Server-Sent Events lines until ``[DONE]`` or the end of the stream."""
    received = 0
    while True:
        line = response.readline(MAX_LINE_BYTES + 1)
        if not line:
            return  # end of stream without [DONE]: accepted, as some servers do this
        now = clock() - start
        if result.first_byte_s is None:
            result.first_byte_s = now
        if result.first_token_s is None and now > settings.first_token_timeout_s:
            # Keep-alive lines reset the socket timeout, so the first-token
            # limit is also checked against the elapsed time.
            result.error = "first token timeout"
            return
        if result.token_times_s and now - result.token_times_s[-1] > settings.stall_timeout_s:
            # Same reason after the first token: lines without text (keep-alives,
            # empty deltas) reset the socket timeout but are no progress.
            result.error = "stall timeout"
            return
        received += len(line)
        if len(line) > MAX_LINE_BYTES or received > MAX_RESPONSE_BYTES:
            result.error = "response too large"
            return
        text = line.decode("utf-8", errors="replace").strip()
        if not text.startswith("data:"):
            continue  # blank separators, comments and keep-alives
        data = text[len("data:") :].strip()
        if data == "[DONE]":
            return
        try:
            event = json.loads(data)
        except json.JSONDecodeError:
            result.error = "malformed event"
            return
        if not isinstance(event, dict):
            continue
        answers_before = result.content_chunks
        texts_before = len(result.token_times_s)
        if _record_event(event, result, now) and sock is not None:
            # After the first token, wait at most the stall timeout between chunks.
            sock.settimeout(settings.stall_timeout_s)
        if on_chunk is not None and len(result.token_times_s) > texts_before:
            on_chunk(result.content_chunks > answers_before)


def _record_event(event: dict[str, Any], result: StreamResult, now: float) -> bool:
    """Record one parsed event. Returns True if it carried the first token."""
    usage = event.get("usage")
    if isinstance(usage, dict):
        prompt, completion = usage.get("prompt_tokens"), usage.get("completion_tokens")
        result.prompt_tokens = prompt if isinstance(prompt, int) else None
        result.completion_tokens = completion if isinstance(completion, int) else None
    choices = event.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return False
    delta = choices[0].get("delta")
    if not isinstance(delta, dict):
        return False
    content = delta.get("content")
    # Ollama sends a model's hidden "thinking" as `reasoning`; other servers
    # use `reasoning_content`. It costs time but is not shown to visitors.
    reasoning = delta.get("reasoning") or delta.get("reasoning_content")
    carried = False
    if isinstance(content, str) and content:
        result.content_chunks += 1
        result.content_chars += len(content)
        if result.first_content_s is None:
            result.first_content_s = now
        carried = True
    if isinstance(reasoning, str) and reasoning:
        result.reasoning_chunks += 1
        carried = True
    if not carried:
        return False
    result.token_times_s.append(now)
    first = result.first_token_s is None
    if first:
        result.first_token_s = now
    return first
