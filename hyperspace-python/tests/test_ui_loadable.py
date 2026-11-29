"""The PRESETS page (2026-10-28: one tier — nothing is factory, nothing is
hidden) — headless imgui over the controls rig (tests/test_ui_shell.py),
on a scratch home.

Top to bottom (ui_loadable.page): the preset strip — ◀ name ● ▶ · new ·
save · as…, the name a readout — then every loadable patch as a list that fills
the page (a click loads, `rename` and × on each row), the trash's foot
while the trash holds something, the patches fold, one line for the show
(its name ●, open ▾, save, as…, new) and the library's notes. No bank
pills, no "starts on", no loadable patch combo, no module-preset fold.
"""

import json
from pathlib import Path

import pytest
from imgui_bundle import imgui
from test_ui_shell import (  # noqa: F401 — the fixture
    CONTROL_SIZE,
    _click,
    frame,
    page_frame,
    rig,
)

from hyperspace import ui, ui_kit, ui_loadable
from hyperspace.library import HOME_UNSET, LOADABLE, PATCHES, RETIRED_MODULES
from hyperspace.ui import PAGE_KEYS

ACID_WASH = Path(__file__).resolve().parent / "fixtures" / "patches" / "acid-wash.json"
# what the page must never say (the owner, 2026-10-28): whole words, lower case


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _rects(panel):
    return dict(ui_loadable._state(panel)["rects"])


def _page(panel, n: int = 2):
    """The PRESETS page drawn `n` frames; the page's state."""
    page_frame(panel, "loadable")
    for _ in range(n - 1):
        page_frame(panel)
    return ui_loadable._state(panel)


def _open_patches(monkeypatch):
    real = imgui.collapsing_header
    monkeypatch.setattr(imgui, "collapsing_header", lambda label, *a, **k: (
        label == "patches##presets.patches" or real(label, *a, **k)))


# ------------------------------------------------------------ the page, top to bottom

def test_the_page_is_strip_then_show_and_lists_no_patch_to_load(rig):  # noqa: F811
    """The strip's rects, the show line under it — and no list and no
    arrows: choosing a patch to load is the meta controller's (load… on
    GRAPH's deck row). Nothing of the old page either: no bank pill, no
    "starts on", no loadable patch combo, no "more"."""
    panel = rig.panel
    st = _page(panel)
    rects, page = st["rects"], st["page"]
    assert {"strip.loadable.name", "strip.loadable.new",
            "strip.loadable.save", "strip.loadable.as"} <= set(rects)
    assert "strip.loadable.next" not in rects and page["rows"] == []
    assert not [k for k in page["rects"] if k.startswith("row.")]
    assert {"show.line", "show.name", "show.menu", "show.save", "show.save_as",
            "show.new"} <= set(rects)
    assert not [k for k in rects if k.startswith(("preset.", "starts_on", "strip.loadable.reset"))]
    assert "bank_labels" not in st and "slot_menu" not in st and "dangling" not in st
    new, save, as_ = (rects[f"strip.loadable.{k}"] for k in ("new", "save", "as"))
    assert new[2] <= save[0] < save[2] <= as_[0]                 # new · save · as…, in a row
    assert rects["strip.loadable.name"][3] <= rects["show.line"][1]   # the show line under it
    assert rects["show.line"][3] <= rects["show.name"][1]        # then the show's own row
    assert page["group"] == "loadable"


def test_the_shows_row_is_never_covered(rig):  # noqa: F811
    """The layout bug the owner hit once (the startup combo over the show's
    name): the name, open ▾, save, as… and new share a row and none covers
    another; the row sits under its own line."""
    panel = rig.panel
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    rects = _page(panel, 3)["rects"]
    name, line = rects["show.name"], rects["show.line"]
    assert line[3] <= name[1] and line[0] <= name[0]
    keys = ["show.name", "show.menu", "show.save", "show.save_as", "show.new"]
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            assert not _overlap(rects[a], rects[b]), (a, b)
        assert rects[a][1] < name[3] and name[1] < rects[a][3], a   # one row
    assert rects["show.new"][2] <= ui_loadable._state(panel)["page"]["right"] + 1


# ------------------------------------------------------------ the strip

def _dirty(r):
    """An edit the loaded patch does not hold: the loadable patches group (and the
    view's) is dirty."""
    reg = r.reg
    reg["view.bright"].set(reg["view.bright"].value * 0.5 + 0.1)
    assert r.lib.is_dirty("loadable")


@pytest.mark.parametrize("width", [258.0, 340.0, 600.0])
def test_a_module_strip_does_not_overlap(rig, monkeypatch, width):  # noqa: F811
    """Audit U10: plan 49's `strip_name_w` squeezes the name, and at 258 px the chips
    now wrap, but `same_line(avail - w)` counts from the window's edge, so at 340 px the
    save chip still covered ▶ by 6 px. Every module strip with its reset, and the
    loadable patches' strip, dirty, clear themselves and the strip's right edge: where
    it wraps, where it squeezes, and where it has room."""
    panel, lib = rig.panel, rig.lib
    monkeypatch.setattr(ui_loadable, "dirty", lambda *a, **k: True)
    groups = [g for g in lib.groups() if g not in lib.kinds and g not in RETIRED_MODULES]
    assert "view" in groups and "pattern" in groups
    modules = groups
    groups = [*modules, LOADABLE]
    imgui.new_frame()
    imgui.set_next_window_pos(imgui.ImVec2(0, 0))
    imgui.set_next_window_size(imgui.ImVec2(width + 2 * imgui.get_style().window_padding.x, 800))
    imgui.begin("strips", None, imgui.WindowFlags_.no_scrollbar)
    avail = imgui.get_content_region_avail().x
    right = imgui.get_cursor_screen_pos().x + avail
    for group in groups:
        ui_loadable.strip(panel, group)
    imgui.end()
    imgui.end_frame()
    assert avail == pytest.approx(width)
    rects = _rects(panel)
    for group in groups:
        items = {k: v for k, v in rects.items() if k.startswith(f"strip.{group}.")}
        chips = ("name", "next", "save", "as", "reset") if group in modules else ("name", "new", "save", "as")
        assert {f"strip.{group}.{k}" for k in chips} <= set(items), group
        keys = sorted(items)
        for i, a in enumerate(keys):
            assert items[a][2] <= right + 1, a
            for b in keys[i + 1:]:
                assert not _overlap(items[a], items[b]), (a, b, items[a], items[b])


def test_the_strip_has_a_new_chip(rig, monkeypatch):  # noqa: F811
    """Plan 35 T7 (row 387): `new` sits before `save` on the loadable patches' strip
    and starts the blank loadable patch; `save` on the untitled loadable patch begins
    naming, since it has no file to write over."""
    from hyperspace import loadable

    panel, lib = rig.panel, rig.lib
    called = []
    monkeypatch.setattr(lib.loaded_patch, "new", lambda at: called.append(1) or [loadable.NEW_SAID])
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


def test_new_then_save_never_writes_over_a_loadable_named_untitled(rig):  # noqa: F811
    """R17 (final review): a loadable patch named `untitled` exists; New, then
    save, opens naming (the new loadable patch is unsaved, whatever its name) and
    the file is the bytes it was; `as…` on it prefills nothing. A save
    clears the flag: save on the saved loadable patch writes over it."""
    from hyperspace import loadable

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


# ------------------------------------------------------------ the trash (plan 19 WP4)

def _trash_view(panel):
    st = _page(panel)
    _click(panel, st["page"]["rects"]["trash"])
    page_frame(panel)
    return st, st["trash_view"]


def test_old_trash_rows_say_so_and_nothing_to_empty_draws_no_chip(rig, monkeypatch):  # noqa: F811
    """Plan 48 review: a row from the library's old trash carries
    "patch · library" in itself; when only such rows are listed there is
    nothing "empty" would remove, so no chip to arm."""
    from hyperspace.library import Trashed
    panel, lib = rig.panel, rig.lib
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    old = Trashed(lib.home / "trash" / "loadable" / "gone.20261001-120000.json", "loadable",
                  "GONE", "Oct 1 12:00", "", True)
    monkeypatch.setattr(lib, "trash", lambda: [old])
    ui_loadable.invalidate(panel, "loadable")
    _st, view = _trash_view(panel)
    assert view["rows"] == [("loadable", "GONE", "Oct 1 12:00")]
    assert view["tags"] == ["patch · library"] and view["old"] == 1
    assert view["empty"] is None and "empty" not in view["rects"]


def test_the_patches_fold_lists_patches_with_rename_and_cross_and_no_pick(
        rig, monkeypatch):  # noqa: F811
    """The **patches** fold: every patch, each a row of the preset list's
    own — rename and × (to the trash) on each, one tier. A pick loads
    nothing: a patch is spawned on GRAPH."""
    panel, lib = rig.panel, rig.lib
    (lib.home / PATCHES).mkdir(parents=True, exist_ok=True)
    (lib.home / PATCHES / "acid-wash.json").write_text(ACID_WASH.read_text())
    mine = json.loads(ACID_WASH.read_text())
    mine["name"] = "my wash"
    (lib.home / PATCHES / "my-wash.json").write_text(json.dumps(mine))
    _open_patches(monkeypatch)
    real_chip, real_selectable = ui.chip, imgui.selectable
    loads = []
    monkeypatch.setattr(lib, "load", lambda *a, **k: loads.append(a))
    monkeypatch.setattr(imgui, "selectable", lambda label, *a, **k: (
        (True, True) if label == "my wash##pick" else real_selectable(label, *a, **k)))
    page_frame(panel, "loadable")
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
    page_frame(panel)
    assert st["patches"]["rows"] == [("their wash", ("rename", "×"))]
    assert lib.list(PATCHES) == ["their wash"]
    assert (lib.home / PATCHES / "their-wash.json").is_file()


# ------------------------------------------------------------ the show line


# ------------------------------------------------------------ the page's words


# ------------------------------------------------------------ the footer's library lines


def test_a_line_said_twice_shows_twice(rig, monkeypatch):  # noqa: F811
    """Plan 16 WP7: every line that reports something that just happened
    goes through `Library.say`, so the same press giving the same words
    shows them again — an empty F-key, home on a show that names no
    startup loadable patch, a pad naming no file, a show saved twice."""
    panel, lib, reg = rig.panel, rig.lib, rig.reg
    proj = lib.install
    clock = [1000.0]
    monkeypatch.setattr(ui.time, "monotonic", lambda: clock[0])
    page_frame(panel, "view")                                      # the first look only remembers
    assert panel._message() == ("", False)
    proj.bank[2] = None
    empty = "F3: an empty slot — hold its pad (or ⇧F3) to save the live state into it"
    proj.startup = None
    for trigger, line in (("preset.load.2", empty), ("preset.home", HOME_UNSET)):
        for _ in range(2):                                    # the second press too
            clock[0] += ui.MESSAGE_S + 1
            assert panel._message() == ("", False)
            reg[trigger].fire()
            assert lib.warning == line and panel._message() == (line, True), trigger
    proj.bank[3] = "GONE"                                     # a pad naming no file
    for _ in range(2):
        clock[0] += ui.MESSAGE_S + 1
        assert panel._message() == ("", False)
        reg["preset.load.3"].fire()
        assert panel._message() == ("F4: no patch 'GONE'", True)
    for _ in range(2):                                        # a status as well
        clock[0] += ui.MESSAGE_S + 1
        assert panel._message() == ("", False)
        proj.save("MINE")
        assert panel._message() == ("install: saved MINE", False)


def test_a_line_assigned_every_frame_does_not_pin_the_footer(rig, monkeypatch):  # noqa: F811
    """…and nothing holds the slot open: a line assigned in the same words
    every frame is not said again (only `say` counts), and a panel left
    alone, drawing every page in turn, says nothing at all."""
    panel, lib = rig.panel, rig.lib
    clock = [1000.0]
    monkeypatch.setattr(ui.time, "monotonic", lambda: clock[0])
    frame(panel, "view")
    lib.say(warning=HOME_UNSET)
    said = dict(lib.said)
    shown = []
    for k in range(60):                                       # six seconds at 10 fps
        clock[0] += 0.1
        lib.warning = HOME_UNSET                              # the same words, every frame
        lib.status = "show: party"
        frame(panel, PAGE_KEYS[k % len(PAGE_KEYS)])                # every page's own code runs
        shown.append(panel._message()[0])
    assert shown[0] == HOME_UNSET and shown[-1] == "" and lib.said == said
    assert "" in shown and all(s == "" for s in shown[shown.index(""):])
    assert abs(shown.index("") * 0.1 - ui.MESSAGE_S) < 0.25   # gone on time
    # a knob on `scene.select` sends the same scene many times in one turn:
    # said once, when it changes, and never again while it is the same
    # (review of PR #92)
    scene = rig.reg["scene.select"]
    panel.control.library = lib                               # as app.py wires it
    clock[0] += ui.MESSAGE_S + 1
    scene.set(1)
    line = lib.status
    assert line.startswith("analyzer: ") and panel._message() == (line, False)
    said = dict(lib.said)
    lib.say(warning=HOME_UNSET)                               # news, a frame later
    seen = []
    for _ in range(50):
        scene.set(1)
        assert lib.status == line
        seen.append(panel._message()[0])
        clock[0] += 0.1
    # the warning kept the slot for its four seconds, then nothing
    assert seen[0] == HOME_UNSET and set(seen) == {HOME_UNSET, ""} and seen[-1] == ""
    assert lib.said["status"] == said["status"]
    scene.set(2)
    assert lib.status != line and panel._message() == (lib.status, False)


# ---- a list row on the kit: its actions shown on its hover ----

@pytest.mark.skipif(not ui_kit.enabled(), reason="the kit is switched off (HYPERSPACE_KIT=0)")
def test_a_rows_actions_show_on_its_hover_and_take_a_click_unseen(rig, monkeypatch):  # noqa: F811
    """On the kit a list row's `rename` and × (the patches fold's, a module
    strip's list) are icons shown while the row is hovered — eased in, and
    gone again when the pointer leaves; and a click on where one is takes
    it whether it shows yet or not (the driver's click, a quick pointer)."""
    panel, lib = rig.panel, rig.lib
    (lib.home / PATCHES).mkdir(parents=True, exist_ok=True)
    (lib.home / PATCHES / "acid-wash.json").write_text(ACID_WASH.read_text())
    mine = json.loads(ACID_WASH.read_text())
    mine["name"] = "my wash"
    (lib.home / PATCHES / "my-wash.json").write_text(json.dumps(mine))
    _open_patches(monkeypatch)
    st = _page(panel)
    assert ui_kit.ready()
    anim = panel.__dict__[ui_kit.STATE]["ui"].anim      # the panel's kit state (ui_kit.begin)

    def reveal(name: str) -> float:
        return anim._t[f"row:{name}:reveal"].value

    assert reveal("acid wash") == 0.0 and reveal("my wash") == 0.0     # at rest: hidden
    x0, y0, _x1, y1 = st["patches"]["rects"]["row.acid wash"]
    io = imgui.get_io()
    io.add_mouse_pos_event(x0 + 20, (y0 + y1) / 2)
    for _ in range(20):                                            # past the 150 ms ease
        page_frame(panel)
    assert reveal("acid wash") == pytest.approx(1.0) and reveal("my wash") == 0.0
    io.add_mouse_pos_event(-1.0, -1.0)
    for _ in range(20):
        page_frame(panel)
    assert reveal("acid wash") == pytest.approx(0.0)
    _click(panel, st["patches"]["rects"]["×.acid wash"])           # unseen, still there
    assert lib.list(PATCHES) == ["my wash"]
