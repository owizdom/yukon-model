"""Fixtures for the edits tests: the census tests' isolation, reused.

Git runs with no user configuration and only the local file transport, and any
socket connection raises. The edits tests never touch the network, start a
model, or run a Rust build.
"""

from __future__ import annotations

from tests.census.conftest import isolated_environment, module_environment  # noqa: F401
