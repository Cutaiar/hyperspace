"""A patch file's layout round-trips through a load and a panel's save: the
same ``layout`` key and shape, the file's positions where the panel moved
nothing and the panel's where it did; the engine's map stays the file's."""

import json

import pytest
from support.loadable import boot, put

from hyperspace import ui_client
from hyperspace.library import layout_map, saving

FILE = {"render:scene": [0, 0], "render:shape.1": [-800, 0], "render:camera.1": [-800, -400]}


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path)


def test_a_files_layout_round_trips_through_a_load_and_a_panels_save(rig):
    lib, lp = rig.lib, rig.loaded_patch
    put(lib.home, "Laid", layout=FILE)
    lib.load("loadable", "Laid")
    mine, other = ui_client.Layout(), ui_client.Layout()
    assert lp.layout == FILE and mine.placed(layout_map(lp)) == FILE == other.placed(layout_map(lp))
    mine.put(layout_map(lp), "render:scene", (120.4, -30.6))
    mine.forget(layout_map(lp), ["render:camera.1"])
    other.put(layout_map(lp), "render:shape.1", (5, 5))
    with saving(mine):
        path = lp.save_as("Laid")
    doc = json.loads(path.read_text())
    assert doc["layout"] == {"render:scene": [120, -31], "render:shape.1": [-800, 0]}
    assert lp.layout == FILE                         # the engine's: as the file was loaded
    assert other.placed(layout_map(lp))["render:shape.1"] == [5, 5]
    # loaded again: every panel takes the file's, its own positions let go
    lib.load("loadable", "Laid")
    assert lp.layout == doc["layout"] == mine.placed(layout_map(lp)) == other.placed(layout_map(lp))
    # a save from a client with no layout writes the file's as it stands
    with saving(None):
        again = json.loads(lp.save_as("Laid").read_text())
    assert again["layout"] == doc["layout"]
    assert set(again) == set(doc)


def test_a_shows_layout_is_written_from_the_saving_panel_and_dirties_it(rig):
    show = rig.lib.install
    show.layout.update({"device:pad": [10, 20]})
    show.save("laid show")
    assert not show.is_dirty()
    mine = ui_client.Layout()
    mine.put(layout_map(show), "device:pad", (30, 40))
    with saving(mine):
        assert show.is_dirty()                       # what this panel would write differs
        doc = json.loads(show.save("laid show").read_text())
        assert not show.is_dirty()
    assert doc["layout"] == {"device:pad": [30, 40]}
    assert show.layout == {"device:pad": [10, 20]}   # the engine's map: as it was loaded
