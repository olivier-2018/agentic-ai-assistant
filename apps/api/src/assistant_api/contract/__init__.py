"""The public API contract, version 0 (ADR 0003).

Purpose: the data descriptions (models.py), the error format (errors.py), the
request-id rule (request_id.py), the rules checked on every request (edge.py:
no query strings, no repeated single-value headers), the endpoint declarations
(app.py) and the
builder of packages/contract/openapi.json (openapi.py, run through
``python -m assistant_api.contract export``).

Why it exists: the contract is generated from code, so the server and the
published file cannot drift apart; a test compares them.

Where it fits: the edge of the API, between clients and the runtime that M1
adds. Clients never import this package: they use openapi.json.

Must not: import anything that talks to a model, a database or the network, or
read settings. Building the application has no side effects.

Decision: docs/adr/0003-api-contract-v0.md. Plain-language guide: docs/contract.md.
"""
