"""Assistant settings files: one validated YAML file per assistant (ADR 0004).

Purpose: the data descriptions (models.py), the checks every text gets
(content.py), the safe reader (reader.py), the published JSON Schema
(schema.py) and the ``validate`` and ``schema`` commands (``python -m
assistant_api.config``).

Why it exists: an assistant is described by settings, not code (ADR 0001,
section 18). The real files are private (a separate repository cloned into
``assistants/private/``); ``assistants/example.yaml`` is the public example.

Where it fits: the configuration layer. From M1 the server reads the files at
start-up and refuses to start on an invalid one.

Must not: read the environment, hold defaults, or print values from a file.

Decision: docs/adr/0004-assistant-settings-file.md.
"""
