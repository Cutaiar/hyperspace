"""The patch picker groups spawnable patches by what they take in and give out."""

from __future__ import annotations

from hyperspace import ui_patch_picker as pick
from hyperspace.surface.patching import sketch_of


def row(name, *ports, note=""):
    return {"name": name, "slug": name, "title": "", "note": note, "words": "", "ports": list(ports),
            "sketch": {"nodes": [], "wires": []}}


FX = row("fx", {"type": "image", "to": "a"}, {"type": "image", "from": "b"})
SRC = row("lfos", {"type": "value", "from": "k"})
DRIVEN = row("driven", {"type": "value", "to": "k"}, {"type": "image", "from": "b"})
GEN = row("gen", {"type": "image", "from": "b"})
LONE = row("lone")


def test_a_patch_is_grouped_by_the_types_it_takes_in_and_gives_out():
    assert [pick.group_of(r) for r in (FX, SRC, DRIVEN, GEN, LONE)] == [
        "picture → picture", "— → control", "control → picture", "— → picture", "stands alone"]


def test_groups_run_picture_to_picture_first_and_stand_alone_last():
    groups = pick.groups_of([LONE, SRC, GEN, FX])
    assert groups[0] == "picture → picture" and groups[-1] == "stands alone"
    assert groups.index("— → picture") < groups.index("— → control")


def test_a_group_filter_keeps_only_that_group_and_a_search_ranks_across_them():
    rows = [SRC, FX, GEN]
    assert pick.answering(rows, "", "— → control") == [SRC]
    assert [r["name"] for r in pick.answering(rows, "", pick.ALL)] == ["fx", "gen", "lfos"]
    assert pick.answering(rows, "lfo", pick.ALL) == [SRC]


def test_a_sketch_wires_the_nodes_the_ends_belong_to():
    doc = {"layout": {"render:a.1": [0, 0], "render:b.1": [10, 0]},
           "wires": [{"from": "a.1", "to": "b.1.slot.1.image"}]}
    assert sketch_of(doc)["wires"] == [["a.1", "b.1"]]
    assert sketch_of({})["nodes"] == []
