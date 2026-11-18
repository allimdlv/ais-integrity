"""Shared test setup.

Hard rule: unit tests never touch the network (and never aisstream.io). This autouse fixture
makes any outbound socket connection fail loudly, so a test that forgets to mock I/O breaks
instead of silently calling a live service.
"""

import socket

import pytest


class NetworkBlockedError(RuntimeError):
    pass


@pytest.fixture(autouse=True)
def _block_network(monkeypatch):
    def guard(*args, **kwargs):
        raise NetworkBlockedError("Network access is disabled in unit tests")

    monkeypatch.setattr(socket.socket, "connect", guard)
    monkeypatch.setattr(socket.socket, "connect_ex", guard)
    monkeypatch.setattr(socket, "create_connection", guard)
