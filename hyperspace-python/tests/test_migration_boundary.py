"""The one-way migration's wall: `graphmigrate` is imported only by the
three readers that still run it on load (a loadable patch's, a fragment's
and a show's), and the words the app shares with it live in two leaves,
`schema` and `framewords`, that import nothing of it."""

from __future__ import annotations

import pytest
from walls import PKG, family, module_of, reaches, shown

from hyperspace import framewords as W
from hyperspace import graph as G
from hyperspace import graphmigrate as M

MIGRATION = "graphmigrate"
# the readers that run the migration on load, and the migration itself
READERS = {MIGRATION, "loadable", "library", "patches"}
# what the shared leaves may import: the graph and each other
LEAVES = ("schema", "framewords")
LEAF_REACH = {"graph", *LEAVES}

APP = sorted(p for p in PKG.rglob("*.py") if p.is_file())


@pytest.mark.parametrize("path", APP, ids=shown)
def test_only_the_readers_import_the_migration(path):
    if module_of(path)[:1] and module_of(path)[0] in READERS:
        return
    for r in reaches(path):
        assert not (r.ours and r.ours[0] == MIGRATION), \
            f"{shown(path)} imports {r.mod}: only {sorted(READERS - {MIGRATION})} may"


@pytest.mark.parametrize("path", [f for s in LEAVES for f in family(s)], ids=shown)
def test_the_shared_leaves_import_only_the_graph(path):
    for r in reaches(path):
        if r.ours is None:
            continue
        assert r.ours and r.ours[0] in LEAF_REACH, f"{shown(path)} imports {r.mod}"


def test_the_factory_frame_is_what_a_patch_with_no_section_migrates_to():
    """A renderer with no loadable patch draws the frame an old file with no
    graph section would land as."""
    assert W.factory_wiring() == M.wired_wiring(G.Wiring())
    assert W.factory_wiring().wired


def test_the_dream_primitive_lands_at_the_old_dreams_defaults():
    """GRAPH's dream lands its Resize and Fade where a migrated dream at
    its defaults does."""
    assert W.DREAM_SIZE == M.DREAM_RESIZE[M.DREAM_DEFAULTS["res"]]
    assert W.DREAM_LEVEL == M.DREAM_DEFAULTS["mix"]
