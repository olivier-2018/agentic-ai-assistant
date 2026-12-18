"""Assistant API package.

Purpose: the server side of the assistant platform. It will hold the chat API
(streamed answers), the admin API, the LangGraph orchestration, session
recording and visitor limits (see docs/architecture.md).

Why it exists now: an empty but importable package gives the linters, the type
checker and the test runner something real to check from the first commit, so
the quality gates are in place before features arrive.

Must not: import heavy libraries at package import time, or read settings or
secrets here; configuration is loaded explicitly at application start (M1).

Decisions: docs/adr/0001-foundational-decisions.md.
"""

from importlib.metadata import version as _distribution_version

#: Version of the installed distribution, read from its metadata so the number
#: is defined once (in apps/api/pyproject.toml) and cannot drift.
__version__: str = _distribution_version("assistant-api")

__all__ = ["__version__"]
