"""The patch strip: the loaded name and its dirty dot, save lit solid while there is something to
write, New, and the saved groups' list. An edit changes the live table and params (the dot lights) and
writes no patch file until a save."""

from __future__ import annotations

import json
from pathlib import Path

import frame_runs
import pytest
from imgui_bundle import imgui
from support.loadable import put
from support.ui_shell import _click, _output_page, build_rig, frame, page_frame

from hyperspace import loadable, routing, ui, ui_loadable
from hyperspace.library import LOADABLE, PATCHES

ACID_WASH = Path(__file__).resolve().parents[1] / "fixtures" / "patches" / "acid-wash.json"
STRIP = f"strip.{LOADABLE}"


def _rects(panel):
    return dict(ui_loadable._state(panel)["rects"])


def _page(panel, n: int = 2):
    """The PRESETS page drawn `n` frames; the page's state."""
    page_frame(panel, "loadable")
    for _ in range(n - 1):
        page_frame(panel)
    return ui_loadable._state(panel)


def _poll(panel) -> None:
    """Frames enough for the page's polled list to look again."""
    for _ in range(int(ui_loadable.LIST_POLL * 60) + 2):
        page_frame(panel)


def test_the_dirty_dot_follows_edits_undo_save_and_load(tmp_path):
    with build_rig(tmp_path) as r:
        panel, lib, reg = r.panel, r.lib, r.reg
        patch = lib.loaded_patch
        path = patch.save_as("shown")
        _page(panel)
        assert not lib.is_dirty(LOADABLE) and f"{STRIP}.dot" not in _rects(panel)
        assert ui_loadable._state(panel)["save"][STRIP] == ("save", False)
        was = reg["shape.1.bright"].value
        reg["shape.1.bright"].set(was * 0.5 + 0.1)
        assert lib.is_dirty(LOADABLE)                             # lib agrees at once
        assert ui_loadable.dirty(panel, LOADABLE)
        _poll(panel)                                              # the dot, within the poll interval
        assert ui_loadable.dirty(panel, LOADABLE, polled=True)
        assert f"{STRIP}.dot" in _rects(panel)
        assert ui_loadable._state(panel)["save"][STRIP] == ("save", True)    # solid while dirty
        reg["shape.1.bright"].set(was)                               # what an undo writes back
        assert not lib.is_dirty(LOADABLE)
        _poll(panel)
        assert not ui_loadable.dirty(panel, LOADABLE, polled=True)
        assert f"{STRIP}.dot" not in _rects(panel)
        assert ui_loadable._state(panel)["save"][STRIP] == ("save", False)
        # save writes the loaded file and leaves the patch clean
        reg["shape.1.bright"].set(0.37)
        _poll(panel)
        before = path.read_bytes()
        _click(panel, _rects(panel)[f"{STRIP}.save"])
        assert path.read_bytes() != before and lib.current(LOADABLE) == "shown"
        assert not lib.is_dirty(LOADABLE)
        _poll(panel)
        assert not ui_loadable.dirty(panel, LOADABLE, polled=True)
        # a load leaves it clean too
        reg["shape.1.bright"].set(0.9)
        assert lib.is_dirty(LOADABLE)
        lib.load(LOADABLE, "shown")
        assert not lib.is_dirty(LOADABLE) and reg["shape.1.bright"].value == pytest.approx(0.37)

    with build_rig(tmp_path / "install") as r:             # the footer's dot, over the bank
        lib, p = r.panel.library, r.reg["output.alpha"]
        lib.install.save("a")
        assert not lib.install.is_dirty()
        was = p.base
        p.set_value(0.4)
        assert lib.install.is_dirty()                 # the next ask, not a poll later
        p.set_value(was)                              # (what an undo writes)
        assert not lib.install.is_dirty()
        p.set_value(0.4)
        lib.install.save("b")
        assert not lib.install.is_dirty()
        lib.install.load("a")
        assert p.base == was and not lib.install.is_dirty()


def test_the_footer_names_the_loaded_patch_beside_the_install(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        panel, lib, reg = r.panel, r.lib, r.reg
        lib.install.save("venue")
        lib.loaded_patch.save_as("shown")
        _page(panel)
        assert [(t, d) for t, d, _ in panel._footer_names()] == [
            ("shown", False), ("·", False), ("venue", False)]
        # the patch's dot is its own: an edit to the patch leaves the install's name clean
        reg["shape.1.bright"].set(reg["shape.1.bright"].value * 0.5 + 0.1)
        _poll(panel)
        assert [(t, d) for t, d, _ in panel._footer_names()] == [
            ("shown ●", True), ("·", False), ("venue", False)]
        texts = _texts(monkeypatch)
        frame(panel)
        assert texts[-3:] == ["shown ●", "·", "venue"]            # drawn, at the line's end
        # the message slot leaves room for both names with their dots
        assert [t for t, _, _ in panel._footer_names(widest=True)] == ["shown ●", "·", "venue ●"]


def _texts(monkeypatch) -> list[str]:
    """Every text the page draws, from here on."""
    texts: list[str] = []
    for fn in ("text", "text_disabled", "text_wrapped"):
        real = getattr(imgui, fn)
        monkeypatch.setattr(imgui, fn, lambda s, _real=real: (texts.append(s), _real(s))[1])
    real_c = imgui.text_colored
    monkeypatch.setattr(imgui, "text_colored", lambda c, s: (texts.append(s), real_c(c, s))[1])
    return texts


def test_edits_change_the_live_table_and_write_no_patch_file(tmp_path, monkeypatch):
    with build_rig(tmp_path) as rig:
        panel, lib, reg, table = rig.panel, rig.lib, rig.reg, rig.router.table
        table.write()
        path = routing.bindings_path(tmp_path)
        before = (path.read_text(), path.stat().st_mtime_ns)
        put(tmp_path, "SHOW",
            routes=[{"source": "hand:7", "target": "shape.1.bright", "op": "position"}],
            macros={"macro.1": {"label": "Heat", "subs": [
                        {"base": "shape.1.depth4", "from": 0.2, "to": 0.8},
                        {"depth": {"source": "hand:7", "target": "shape.1.bright"},
                         "from": 0.0, "to": 1.0}]}})
        lib.load(LOADABLE, "SHOW")
        shown = (tmp_path / "loadable" / "show.json").read_bytes()
        texts = _texts(monkeypatch)
        frame(panel, "routing")
        frame(panel)
        assert "desk layer: patch" in texts                       # the head names the layer
        assert not lib.is_dirty(LOADABLE)
        # an edit on the page: a subscriber's `to` dragged
        real = imgui.slider_float
        hit = []

        def drag(label, v, lo, hi, fmt="%.3f", *a):
            if label == "##to" and not hit:
                hit.append(label)
                real(label, v, lo, hi, fmt, *a)
                return True, 0.9
            return real(label, v, lo, hi, fmt, *a)
        monkeypatch.setattr(imgui, "slider_float", drag)
        frame(panel)
        frame(panel)                                              # the drag's write lands
        assert table.macros["macro.1"].subs[0].hi == pytest.approx(0.9)
        assert lib.is_dirty(LOADABLE)
        frame(panel)
        assert "head.dot" in ui_loadable._state(panel)["rects"]   # the head's dot lights
        assert (tmp_path / "loadable" / "show.json").read_bytes() == shown   # no patch file written
        assert (path.read_text(), path.stat().st_mtime_ns) == before
        # SHIFT latched: the head says so
        table.set_layer("global")
        texts.clear()
        frame(panel)
        assert "desk layer: global" in texts

        # an output's mute is the window's own: it dirties nothing and leaves the graph section
        acid = frame_runs.as_saved(frame_runs.section("acid.1", trail=1))
        put(lib.home, "Free", graph=acid)

        lib.load(LOADABLE, "Free")
        gs = lib.loaded_patch.graph
        graph_before = gs.spec.to_json()
        assert not lib.is_dirty(LOADABLE)
        reg["output.2.picture"].set(False)
        assert not lib.is_dirty(LOADABLE) and gs.spec.to_json() == graph_before
        drawn, _ = _output_page(rig, monkeypatch)
        # each window's one tick is its picture mute: the hands are the patch's nodes
        assert drawn.count("picture") == 4 and not [s for s in drawn if s.startswith("hands")]
        assert reg["output.2.picture"].value is False
        assert not lib.is_dirty(LOADABLE) and gs.spec.to_json() == graph_before


def test_new_then_save_never_writes_over_untitled(tmp_path, monkeypatch):
    # the new chip starts the blank patch; save on it begins naming
    with build_rig(tmp_path / "chip") as rig:
        panel, lib = rig.panel, rig.lib
        called = []
        monkeypatch.setattr(lib.loaded_patch, "new",
                            lambda at: called.append(1) or [loadable.NEW_SAID])
        rects = _page(panel)["rects"]
        assert "strip.loadable.new" in rects and "strip.loadable.save" in rects
        assert rects["strip.loadable.new"][2] <= rects["strip.loadable.save"][0]
        assert [k for k in rects if k.endswith(".new") and k.startswith("strip.")] == [
            "strip.loadable.new"]
        _click(panel, rects["strip.loadable.new"])
        assert called == [1]
        monkeypatch.undo()
        lib.loaded_patch.new()
        assert lib.current("loadable") == loadable.UNTITLED_PATCH
        page_frame(panel)
        _click(panel, _rects(panel)["strip.loadable.save"])
        assert ui_loadable._state(panel)["naming"] == "loadable"

    # a patch already named `untitled`: New, then save, opens naming and leaves its file's bytes
    with build_rig(tmp_path / "file") as rig:
        panel, lib = rig.panel, rig.lib
        path = lib.loaded_patch.save_as(loadable.UNTITLED_PATCH)
        was = path.read_bytes()
        assert not lib.loaded_patch.unsaved
        lib.loaded_patch.new()
        assert lib.loaded_patch.unsaved and lib.path_of("loadable", loadable.UNTITLED_PATCH) == path
        _page(panel)
        _click(panel, _rects(panel)["strip.loadable.save"])
        st = ui_loadable._state(panel)
        assert st["naming"] == "loadable" and st["buf"] == ""
        assert path.read_bytes() == was
        st["naming"] = None
        page_frame(panel)
        _click(panel, _rects(panel)["strip.loadable.as"])
        assert st["naming"] == "loadable" and st["buf"] == ""
        st["naming"] = None
        lib.loaded_patch.save_as("blank")
        assert not lib.loaded_patch.unsaved
        lib.loaded_patch.new()
        lib.loaded_patch.load("blank")
        assert not lib.loaded_patch.unsaved


def test_the_launch_default_never_writes_over_a_saved_patch_of_its_name(tmp_path):
    """A library with a patch called `hypercube` keeps it: the default patch
    was opened from no file, so save acts as the as chip and the file's bytes stand."""
    with build_rig(tmp_path / "home") as rig:
        panel, lib = rig.panel, rig.lib
        path = lib.loaded_patch.save_as(loadable.DEFAULT_PATCH)
        was = path.read_bytes()
        lib.loaded_patch.default()                      # as a launch lands it
        assert lib.current(LOADABLE) == loadable.DEFAULT_PATCH and lib.loaded_patch.unsaved
        _page(panel)
        _click(panel, _rects(panel)[f"{STRIP}.save"])
        st = ui_loadable._state(panel)
        assert st["naming"] == LOADABLE and st["buf"] == ""
        assert path.read_bytes() == was
        st["naming"] = None
        lib.loaded_patch.load(loadable.DEFAULT_PATCH)   # opened from the file: save writes it
        assert not lib.loaded_patch.unsaved
        page_frame(panel)
        _click(panel, _rects(panel)[f"{STRIP}.save"])
        assert ui_loadable._state(panel)["naming"] is None


def _chord(panel, key, *mods) -> None:
    """A chord pressed on the whole panel, and the frames what it sent takes to land."""
    io = imgui.get_io()
    for k in (*mods, key):
        io.add_key_event(k, True)
    frame(panel)
    for k in (key, *mods):
        io.add_key_event(k, False)
    frame(panel)
    frame(panel)


def test_the_patchs_keys_save_save_as_and_make_a_new_one(tmp_path):
    with build_rig(tmp_path) as rig:
        panel, lib = rig.panel, rig.lib
        lib.loaded_patch.save_as("moo")
        frame(panel, "graph")
        st = ui_loadable._state(panel)
        path = lib.path_of(LOADABLE, "moo")
        lib.reg["shape.1.bright"].set(0.31)
        was = path.read_bytes()
        _chord(panel, imgui.Key.s, imgui.Key.mod_ctrl)              # save: over its file
        assert path.read_bytes() != was and st["naming"] is None
        _chord(panel, imgui.Key.s, imgui.Key.mod_ctrl, imgui.Key.mod_shift)
        assert st["naming"] == LOADABLE and st["buf"] == "moo"      # save as: the name field,
        assert ui.PAGE_KEYS[panel.page] == "loadable"               # in the patches section
        st["naming"] = None
        frame(panel)
        frame(panel)                                                # the field let go of the keys
        _chord(panel, imgui.Key.n, imgui.Key.mod_ctrl)              # new: a patch with no file
        assert lib.loaded_patch.unsaved
        _chord(panel, imgui.Key.s, imgui.Key.mod_ctrl)              # its save asks for a name
        assert st["naming"] == LOADABLE and st["buf"] == ""
        assert lib.loaded_patch.unsaved


def _open_groups(panel) -> None:
    """The spawnable patches' list, opened by a click on its chip."""
    page_frame(panel, "loadable")
    page_frame(panel)
    _click(panel, ui_loadable._state(panel)["page"]["rects"]["groups"])
    page_frame(panel)


def test_the_saved_groups_list_trashes_and_renames_and_a_pick_loads_nothing(tmp_path,
                                                                           monkeypatch):
    with build_rig(tmp_path) as rig:
        panel, lib = rig.panel, rig.lib
        (lib.home / PATCHES).mkdir(parents=True, exist_ok=True)
        (lib.home / PATCHES / "acid-wash.json").write_text(ACID_WASH.read_text())
        mine = json.loads(ACID_WASH.read_text())
        mine["name"] = "my wash"
        (lib.home / PATCHES / "my-wash.json").write_text(json.dumps(mine))
        real_chip, real_selectable = ui.chip, imgui.selectable
        loads = []
        monkeypatch.setattr(lib, "load", lambda *a, **k: loads.append(a))
        monkeypatch.setattr(imgui, "selectable", lambda label, *a, **k: (
            (True, True) if label == "my wash##pick" else real_selectable(label, *a, **k)))
        _open_groups(panel)
        drawn = ui_loadable._state(panel)["patches"]
        assert drawn["group"] == PATCHES and drawn["foot"] == []
        assert drawn["rows"] == [("acid wash", ("rename", "×")), ("my wash", ("rename", "×"))]
        assert loads == []                                     # a pick loads nothing
        assert {"row.acid wash", "rename.acid wash", "×.acid wash"} <= set(drawn["rects"])
        # × on a patch: to the trash (restorable)
        trashed = len(lib.trash())
        monkeypatch.setattr(ui, "chip", lambda label, *a, **k: (
            label == "×##×.acid wash" or real_chip(label, *a, **k)))
        page_frame(panel)
        monkeypatch.setattr(ui, "chip", real_chip)
        page_frame(panel)                                      # the trash lands
        assert lib.list(PATCHES) == ["my wash"]
        assert not (lib.home / PATCHES / "acid-wash.json").exists()
        assert len(lib.trash()) == trashed + 1 and lib.trash()[0].group == PATCHES
        # rename: the row becomes the name field under the patch's own key
        monkeypatch.setattr(ui, "chip", lambda label, *a, **k: (
            label == "rename##rename.my wash" or real_chip(label, *a, **k)))
        page_frame(panel)
        st = ui_loadable._state(panel)
        assert st["naming"] == f"rename:{PATCHES}:my wash" and st["buf"] == "my wash"
        monkeypatch.setattr(ui, "chip", real_chip)
        page_frame(panel)
        assert st["patches"]["rows"] == [("my wash", ("field",))]
        ui_loadable._rename(panel, "my wash", "their wash", PATCHES)
        st["naming"] = None
        page_frame(panel)                                      # the rename lands
        page_frame(panel)
        assert st["patches"]["rows"] == [("their wash", ("rename", "×"))]
        assert lib.list(PATCHES) == ["their wash"]
        assert (lib.home / PATCHES / "their-wash.json").is_file()



def test_a_library_verb_the_engine_refuses_is_said_on_the_footer(tmp_path):
    from hyperspace import ui_client
    from hyperspace.surface import Command
    with build_rig(tmp_path) as r:
        ui_loadable._send(r.panel, Command("trash", LOADABLE, {"name": "gone since"}), "trash")
        ui_client.frame(r.panel)                    # the verb lands in the next frame
        assert "no patch 'gone since'" in ui_client.of(r.panel).warning


def test_the_presets_page_compares_the_loadable_patch_once_a_frame(tmp_path, monkeypatch):
    from hyperspace import ui_client
    with build_rig(tmp_path) as r:
        client = ui_client.of(r.panel)
        asked = []
        real = client.library
        monkeypatch.setattr(client, "library", lambda group, *, dirty=True: (
            asked.append((group, dirty)), real(group, dirty=dirty))[1])
        page_frame(r.panel, "loadable")
        asked.clear()
        page_frame(r.panel, "loadable")
        assert asked.count((LOADABLE, True)) == 1
