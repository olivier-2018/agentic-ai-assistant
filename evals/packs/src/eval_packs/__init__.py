"""Evaluation packs: the data that answer quality and retrieval are measured on.

Purpose: define the pack format (ADR 0002, section 2), validate packs, show
them safely to the reviewer, and record the reviewer's approval, so that no
unreviewed text ever reaches a model (ADR 0002, section 5).

Modules:
- ``model``: the pack format and its validation (structure, safety, consistency).
- ``display``: plain-text rendering with hidden characters written out, and flags.
- ``approval``: fingerprints, the approval records, and loading approved packs only.
- ``cli``: the review tool's commands (``validate``, ``show``, ``approve``, ``check``).

Must not: call a model or any network service, or depend on anything outside
the Python standard library. Pack contents are untrusted data: they are parsed
and displayed, never executed or interpreted as instructions.
"""

__all__: list[str] = []
