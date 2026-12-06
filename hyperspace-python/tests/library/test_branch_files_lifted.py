"""Files an older branch wrote load, through the tool's lift, with what
they said, and save the current schema with it."""

import pytest
from lifted import lifted
from support.loadable import boot
from support.modulator_wiring import make_app

from hyperspace.schema import SAVE_SCHEMA

V2, V3 = "hyperspace.preset/2", "hyperspace.preset/3"
V6 = SAVE_SCHEMA
# what the pattern family's code (a pattern, `/3`) and the media family's (one
# view value, `/2`) wrote for the same state
V3_ONLY = {"schema": V3, "name": "pattern", "units": {"camera.pan": "world"},
           "values": {"seq.1.1": True, "seq.3.5": True, "env.1.attack": 0.4}}
MEDIA_FREE = {"schema": V2, "name": "plain", "units": {"camera.pan": "world"},
              "values": {"view.bright": 1.5}}


@pytest.fixture()
def app(tmp_path):
    return make_app(tmp_path)


def test_what_each_branch_wrote_loads_and_saves_as_6(app, tmp_path):
    """The files the pattern family's code (a pattern, `/3`) and the media
    family's (one view value, `/2`) wrote for the same state, lifted by the
    tool, load with what they said and save the current schema with it."""
    doc = dict(V3_ONLY)
    assert doc["schema"] == V3
    assert app.loaded_patch.load_doc(lifted(doc)) == []
    reg = app.reg
    assert reg["seq.1.1"].value is True and reg["seq.3.5"].value is True
    assert reg["env.1.attack"].value == pytest.approx(0.4)
    out = app.loaded_patch.document("pattern")
    assert out["schema"] == V6 and out["values"]["seq.1.1"] is True
    r = boot(tmp_path / "plain")
    doc = dict(MEDIA_FREE)
    assert doc["schema"] == V2
    assert r.loaded_patch.load_doc(lifted(doc)) == []
    assert r.reg["shape.1.bright"].value == pytest.approx(1.5)
    out = r.loaded_patch.document("plain")
    assert out["schema"] == V6 and out["values"]["shape.1.bright"] == pytest.approx(1.5)
