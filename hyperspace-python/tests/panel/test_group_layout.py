"""A group's frame in the side pane: the preset strip stays on one line where it fits, and a
cell's header has room for its whole label."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.ui_pane import WIDE, _spills, _st
from support.ui_shell import build_rig

from hyperspace import ui, ui_fields
from hyperspace.field import NAMES

from .test_node_pads import ADDED, LAYOUTS, select, tall_rig

NODES = [("render:camera.1", "camera"), ("render:instances.1", "instances")]


@pytest.mark.parametrize("scrolled", [False, True], ids=["whole", "scrolled"])
@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("node,kind", NODES)
def test_the_preset_strip_keeps_inside_the_pane_and_is_one_line_where_it_fits(
        tmp_path, monkeypatch, node, kind, layout, scrolled):
    ADDED.setdefault(node, kind)
    with build_rig(tmp_path) as r:
        d = tall_rig(r, monkeypatch, layout)
        if scrolled:                    # a window short of the pane's body: a scrollbar
            imgui.get_io().display_size = imgui.ImVec2(WIDE[0], 700)
        select(r, d, node)
        group = node.split(":")[1].split(".")[0]
        name, reset = d.rect(f"strip.{group}:name"), d.rect(f"strip.{group}:reset")
        assert not _spills(d, _st(r))
        if layout == "default":
            assert reset[1] == name[1]          # the actions share the stepper's row
        else:
            assert reset[1] > name[1]           # SIDE_MIN: they take a row of their own


def test_the_perspective_label_is_not_cut(tmp_path, monkeypatch):
    ADDED.setdefault("render:instances.1", "instances")
    with build_rig(tmp_path) as r:
        d = tall_rig(r, monkeypatch, "default")
        select(r, d, "render:instances.1")
        r.panel.reg["instances.1.layout"].set(NAMES.index("fcc"))      # a lattice has perspective
        d.run(d.wait(3))
        p = r.panel.reg["instances.1.perspective"]
        words = ui_fields.group_label("Instances 1", p.label)
        assert words == "Perspective"
        content = d.rect("instances.1.fit")[2] - d.rect("instances.1.count")[0]
        cells, _h = ui_fields.rows(content, [[("spacing", 20), ("perspective", 20)]])
        header_w = cells["perspective"][2] - 8.0                   # less the gap to the readout
        shown = ui_fields.readout(words, p.text())
        assert ui.fit_micro(words, header_w - ui._readout_width(shown)) == words
