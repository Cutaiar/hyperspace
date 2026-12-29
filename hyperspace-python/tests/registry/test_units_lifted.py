"""The tool's units passes: a marked document is passed as it is, an
unmarked one converted on a copy."""

import pytest

from hyperspace.fx import FxState
from hyperspace.params import DEPTH_TAPER, DEPTH_UNIT, UNITS
from tools.migration import loadables
from tools.migration.retaper import retaper_depths


@pytest.fixture()
def files():
    return FxState().files


def test_a_marked_document_passes_as_the_same_object_and_an_unmarked_one_is_converted_on_a_copy(
        files):
    marked = {"values": {"camera.pan.x": 3.0}, "units": {"camera.pan": "world"}}
    assert loadables.pan_world(marked) == (marked, False)
    assert loadables.pan_world(marked)[0] is marked
    plain = {"values": {"view.bright": 1.0}, "macros": {}}
    assert loadables.pan_world(plain) == (plain, False)
    sub = {"base": "camera.pan.x", "from": 0.25, "to": 0.75}
    old = {"values": {"camera.pan.x": 324.0, "camera.pan.y": 0.0},
           "macros": {"macro.1": {"label": "", "subs": [dict(sub)]}}}
    new, changed = loadables.pan_world(old)
    assert changed and new["values"] == {"camera.pan.x": 1.0, "camera.pan.y": 0.0}
    # a subscriber's ends are fractions of the range (`Sub.at` lands a norm)
    assert new["macros"]["macro.1"]["subs"] == [sub]
    assert old["values"]["camera.pan.x"] == 324.0      # a copy: the file's dict is untouched
    doc = {"values": {}, "units": {"camera.pan": "world", DEPTH_UNIT: DEPTH_TAPER},
           "routes": [{"source": "hand:right.y", "target": "warp.1.amount", "op": "push",
                       "value": 0.3}]}
    assert retaper_depths(doc, files) == (doc, [])
    assert retaper_depths(doc, files)[0] is doc
    assert UNITS[DEPTH_UNIT] == DEPTH_TAPER
    # a `units` that is not an object is no marker (as the pan's is not)
    odd = {"values": {}, "units": "world", "routes": [
        {"source": "hand:right.y", "target": "warp.1.amount", "op": "push", "value": 0.3}]}
    out, moved = retaper_depths(odd, files)
    assert out["units"] == {DEPTH_UNIT: DEPTH_TAPER} and len(moved) == 1
    assert odd["units"] == "world" and odd["routes"][0]["value"] == 0.3   # the caller's is untouched
    # and a second pass over the result finds nothing to do
    assert retaper_depths(out, files) == (out, [])
