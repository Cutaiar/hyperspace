"""The migration's wall: every step that lifts an old file lives in
`tools/migration/`, which only tools/migrate_library.py (and the tests and
tools) import — nothing under `hyperspace/` does. The words the app shares
with it live in two leaves, `schema` and `framewords`, that import only the
graph."""

from __future__ import annotations

import pytest
from walls import PKG, family, reaches, shown

from hyperspace import framewords as W
from hyperspace import graph as G
from tools.migration import graphmigrate as M

# the modules the migration took out of the app
MOVED = ("graphmigrate", "palettecompat", "lookback")
# what the shared leaves may import: the graph and each other
LEAVES = ("schema", "framewords")
LEAF_REACH = {"graph", *LEAVES}

APP = sorted(p for p in PKG.rglob("*.py") if p.is_file())


@pytest.mark.parametrize("path", APP, ids=shown)
def test_nothing_in_the_app_imports_the_tools(path):
    for r in reaches(path):
        assert r.ours is not None or r.mod.split(".")[0] != "tools", \
            f"{shown(path)} imports {r.mod}: the migration is the tool's alone"


@pytest.mark.parametrize("stem", MOVED)
def test_the_migration_modules_are_out_of_the_app(stem):
    assert not (PKG / f"{stem}.py").exists()


@pytest.mark.parametrize("path", [f for s in LEAVES for f in family(s)], ids=shown)
def test_the_shared_leaves_import_only_the_graph(path):
    for r in reaches(path):
        if r.ours is None:
            continue
        assert r.ours and r.ours[0] in LEAF_REACH, f"{shown(path)} imports {r.mod}"


def test_the_factory_frame_is_what_a_patch_with_no_section_migrates_to():
    """A renderer with no loadable patch draws the frame an old file with no
    graph section is lifted to: the old words' factory look, its scene given
    its camera (`cameraids`), its hands and their guide laid over the
    picture by two composites (`outputports`) and the hands drawn by a scene
    of their own (`handsnodes`). The same wires and nodes; the lift writes a
    wire where its step makes it, so their order is its own."""
    import dataclasses

    from tools.migration import cameraids, handsnodes, outputports
    from tools.migration.oldsection import OldWiring

    def unordered(w):
        return dataclasses.replace(w, wires=tuple(sorted(w.wires, key=lambda x: (x.dst, x.src))))

    old = {"graph": cameraids.section(M.wired_of(OldWiring()))}
    lifted = G.read_graph(handsnodes.loadable(outputports.loadable(old))["graph"])
    assert lifted.notes == ()
    assert unordered(W.factory_wiring()) == unordered(lifted.wiring())
    # (each port of the frame takes one wire, so no order among them is the picture's)
    assert len({w.dst for w in lifted.wires}) == len(lifted.wires)


def test_the_dream_primitive_lands_at_the_old_dreams_defaults():
    """GRAPH's dream lands its Resize and Fade where a migrated dream at
    its defaults does."""
    assert W.DREAM_SIZE == M.DREAM_RESIZE[M.DREAM_DEFAULTS["res"]]
    assert W.DREAM_LEVEL == M.DREAM_DEFAULTS["mix"]
