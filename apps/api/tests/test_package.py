"""Behaviour tests for the assistant_api package as a whole.

Why: prove the workspace wiring works (the package installs, imports and is
type-checked) before any feature exists. Later features add their own test
modules next to this one.
"""

from importlib.metadata import version

import assistant_api


def test_reports_the_version_of_its_installed_distribution() -> None:
    """The package's version comes from its metadata, so it cannot drift."""
    assert assistant_api.__version__ == version("assistant-api")
