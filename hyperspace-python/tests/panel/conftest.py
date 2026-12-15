"""With ``HYPERSPACE_ENCODED=1`` every panel client in these tests reaches
the control API as a client in another process would: each call and answer
through the wire's JSON (`tests/support/encoded.py`). CI runs this folder so."""

import os

import pytest
from support import encoded


@pytest.fixture(autouse=True)
def _encoded_panel(monkeypatch):
    if os.environ.get(encoded.ENV) == "1":
        encoded.install(monkeypatch)
