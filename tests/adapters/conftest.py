"""Never prompt for real secrets or write identity state outside the test directory."""

import subprocess

import pytest

from adapters import cli, identity


@pytest.fixture(autouse=True)
def private_inputs(monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("No external commands in adapter tests")

    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: "token-private")
    monkeypatch.setattr(identity, "identity_path", lambda: tmp_path / "state" / "identity.key")
    monkeypatch.setattr(subprocess, "Popen", forbidden)
