"""Fixtures for the census tests.

Every test runs with git isolated from the user's configuration and with
network connections refused, in this process (a patched socket) and in the
subprocesses it starts (git limited to the local file transport, HTTP clients
pointed at a dead local proxy). The census tests never touch the network.
"""

from __future__ import annotations

import socket

import pytest

from tests.census import helpers


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    for name, value in helpers.environment_overrides().items():
        monkeypatch.setenv(name, value)

    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def refuse(self, address):
        raise AssertionError(f"a census test opened a network connection to {address!r}")

    def guarded_connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6):
            refuse(self, address)
        return real_connect(self, address)

    def guarded_connect_ex(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6):
            refuse(self, address)
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)


@pytest.fixture(scope="module")
def module_environment():
    """The same git isolation for module-scoped fixtures, which run before the
    function-scoped autouse fixture above."""
    patch = pytest.MonkeyPatch()
    for name, value in helpers.environment_overrides().items():
        patch.setenv(name, value)
    yield
    patch.undo()
