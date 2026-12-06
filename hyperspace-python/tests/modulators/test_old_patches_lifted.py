"""Old loadable patches the tool lifts load to the state today's would."""

from __future__ import annotations

import pytest
from lifted import lifted
from support.modulator_wiring import make_app

V2, V3 = "hyperspace.preset/2", "hyperspace.preset/3"


@pytest.fixture()
def app(tmp_path):
    return make_app(tmp_path)


def test_a_2_and_a_3_lift_to_the_same_state(app):
    """A /2 and a /3 document, lifted by the tool, load to the same state
    (/2 → /3 is the identity)."""
    app.reg["shape.1.bright"].set(1.5)
    doc = {k: v for k, v in app.loaded_patch.document("p").items() if k != "graph"}
    doc["values"] = {k: v for k, v in doc["values"].items()
                     if not k.startswith(("env.", "seq."))}
    assert app.loaded_patch.load_doc(lifted({**doc, "schema": V2})) == []
    want = app.reg.snapshot(part="patch")
    app.reg["shape.1.bright"].set(0.2)
    assert app.loaded_patch.load_doc(lifted({**doc, "schema": V3})) == []
    assert app.reg.snapshot(part="patch") == want
