"""The control window is never hidden: its display gone, it waits the hold and moves to a display no
render is on, or floats over one. A display's row acts here at once, what the other Mac chose waits
behind a line and a button, and displays keep their numbers by uid for the run."""

from __future__ import annotations

from types import SimpleNamespace

from imgui_bundle import imgui
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from devices._14 import Mon, _laptop, _projector, _tv, rig  # noqa: F401
from hyperspace import hotplug, placement, ui, ui_displays
from hyperspace.displays import CONTROL, DisplayList, Running, row, wanted
from hyperspace.hotplug import HOLD_S, SETTLE_S
from hyperspace.overlay import GlfwBackend
from hyperspace.ui import PAGE_KEYS


def test_the_control_window_waits_the_hold_moves_to_a_free_display_and_comes_back(rig):  # noqa: F811
    r = rig(mons=[_laptop(), _tv(), _projector()],
            rows={"Built-in": row(CONTROL), "TV": row("output.1")})
    laptop, _, pr = r.g.mons
    r.g.set_window_pos(r.ctrl, 100, 100)
    r.plug._note_where()
    assert r.plug._ctrl_on == "Built-in"
    r.g.unplug(laptop)
    r.tick()
    assert r.plug._ctrl_gone_at is not None, "it can't be hidden, and it waits out the hold"
    r.run_for(HOLD_S)
    assert r.on(r.ctrl, pr), "the display no render is on"
    assert r.plug.floating is False
    assert r.plug.lines() == ["The control window is on Projector while Built-in is away."]
    r.g.plug(laptop)
    r.run_for(SETTLE_S)
    assert r.on(r.ctrl, laptop) and r.g.get_window_pos(r.ctrl) == (100, 100), "where it was"
    assert r.plug.lines() == []

    # it left a display with no row saying, which comes back and goes again inside `SETTLE_S`
    r = rig(mons=[_laptop(), _tv(), _projector()], rows={"TV": row("output.1")})
    laptop, _, pr = r.g.mons
    r.g.set_window_pos(r.ctrl, 100, 100)
    r.plug._note_where()
    r.g.unplug(laptop)
    r.run_for(HOLD_S + 0.1)
    assert r.on(r.ctrl, pr) and r.plug._ctrl_left == "Built-in"
    r.g.plug(laptop)
    r.tick()
    r.g.unplug(laptop)
    r.run_for(SETTLE_S + 1.0)
    assert not r.plug.failed and not any("failed" in s for s in r.warned), r.warned
    assert r.on(r.ctrl, pr) and not r.plug._arrived
    r.g.plug(laptop)
    r.run_for(SETTLE_S)
    assert r.on(r.ctrl, laptop) and r.plug._ctrl_left == ""

    # `Panel.panel_rect` follows the OS window every frame, so the move has to leave a window that
    # fits: its full 2372 x 900 on a 1280 x 720 display, and the panel is off the edge
    small = Mon("Small", (1728, 0, 1280, 720), 5)
    r = rig(mons=[_laptop(), small], rows={"Built-in": row(CONTROL)})
    laptop = r.g.mons[0]
    r.g.set_window_pos(r.ctrl, 10, 10)
    r.g.set_window_size(r.ctrl, 1700, 1000)
    r.run_for(1.2)
    r.g.unplug(laptop)
    r.run_for(HOLD_S + 0.1)
    x, y = r.g.get_window_pos(r.ctrl)
    w, h = r.g.get_window_size(r.ctrl)
    assert r.on(r.ctrl, small) and x >= small.rect[0] and x + w <= small.rect[0] + 1280 and y + h <= 720
    for desk, pad in ((False, False), (True, False), (False, True), (True, True)):
        px, py, pw, ph = ui.panel_rect((w, h), desk, pad)
        assert 0 <= px and px + pw <= w and 0 <= py and py + ph <= h and pw > 0 and ph > 0
    r.g.plug(laptop)
    r.run_for(SETTLE_S)
    assert r.g.get_window_size(r.ctrl) == (1700, 1000), "and its own size, back on its own"


def test_the_control_window_floats_over_a_render_with_nowhere_free(rig, monkeypatch):  # noqa: F811
    floated = []
    monkeypatch.setattr(GlfwBackend, "float_over_renders", lambda self, win, on: floated.append((win, on)))
    r = rig(mons=[_laptop(), _tv()], rows={"Built-in": row(CONTROL), "TV": row("output.1", fullscreen=True)})
    laptop, tv = r.g.mons
    r.g.set_window_pos(r.ctrl, 100, 100)
    r.plug._note_where()
    r.g.unplug(laptop)
    r.run_for(HOLD_S + 0.1)
    assert r.on(r.ctrl, tv) and r.plug.floating and floated == [(r.ctrl, True)]
    assert r.shown() == {"TV": 1}, "and the render isn't touched"
    # a free display arrives, unknown: it goes there
    new = Mon("Dell", (-1920, 0, 1920, 1080), 9)
    r.g.plug(new)
    r.run_for(SETTLE_S)
    assert r.on(r.ctrl, new) and not r.plug.floating and floated[-1] == (r.ctrl, False)
    assert "Dell" not in r.shown()

    # the leftmost is a render too: a projector in the room; it floats on the display its row names
    monkeypatch.setattr(GlfwBackend, "float_over_renders", lambda self, win, on: None)
    r = rig(mons=[_laptop(), _projector(x=1728), _tv(x=3648)],
            rows={"Built-in": row(CONTROL), "Projector": row("output.2"), "TV": row("output.1", floats_control=True)})
    laptop, _, tv = r.g.mons
    r.g.set_window_pos(r.ctrl, 100, 100)
    r.plug._note_where()
    r.g.unplug(laptop)
    r.run_for(HOLD_S + 0.1)
    assert r.on(r.ctrl, tv) and r.plug.floating

    # a render chosen on the control window's display moves it or floats it
    r = rig(mons=[_laptop(), _tv()], rows={"Built-in": row(CONTROL), "TV": row("output.1")})
    laptop, _ = r.g.mons
    r.g.set_window_pos(r.ctrl, 100, 100)
    r.plug._note_where()
    r.store.set_target("Built-in", "output.2", ["Built-in", "TV"])
    r.tick()
    assert r.shown() == {"Built-in": 2, "TV": 1}, "at once"
    assert r.on(r.ctrl, laptop) and r.plug.floating, "both displays have a render"


def test_a_row_chosen_on_this_mac_acts_at_once(rig):  # noqa: F811
    r = rig()
    tv = r.g.mons[1]
    old = r.slots[0].win
    r.store.set_target("TV", "output.3", ["Built-in", "TV", "Projector"])
    r.tick()                    # the next frame: no settling for a choice
    assert r.shown() == {"TV": 3, "Projector": 2} and old not in r.g.windows
    assert not r.slots[0].opened and r.main.win is None
    assert r.on(r.slots[2].win, tv)
    assert r.run.opened["TV"] == "output.3" and r.root.pacer.owner == r.slots[1].win
    # nothing on it: it closes, and the row is remembered
    r.store.set_target("TV", "", ["Built-in", "TV", "Projector"])
    r.tick()
    assert r.shown() == {"Projector": 2}
    # the control window goes to one
    r.store.set_target("TV", CONTROL, ["Built-in", "TV", "Projector"])
    r.tick()
    assert r.on(r.ctrl, tv) and r.run.opened["TV"] == CONTROL

    # a new unknown display waits with no target until a row is chosen
    r = rig()
    new = Mon("Dell", (-1920, 0, 1920, 1080), 9)
    before = set(r.g.windows)
    r.g.plug(new)
    r.run_for(1.0)
    assert set(r.g.windows) == before
    assert r.run.labels(r.plug.screens)[-1] == "Dell"
    assert wanted(r.plug.acting, r.plug.screens).shown["Dell"] == ""
    # chosen, it acts at once
    r.store.set_target("Dell", "output.3", ["Dell"])
    r.tick()
    assert r.shown()["Dell"] == 3 and r.on(r.slots[2].win, new)
    assert r.run.opened["Dell"] == "output.3"

    # a row chosen while its display is away acts when it returns
    r = rig()
    tv = r.g.mons[1]
    r.g.unplug(tv)
    r.run_for(HOLD_S + 0.1)
    r.store.set("TV", target="output.4", fullscreen=True, flip_x=True)
    r.tick()
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert r.shown()["TV"] == 4
    assert r.slots[3].switches.flip_x is True and r.slots[3].output.fullscreen is True

    # a row changed during the hold is honoured, and a desk's change is kept
    r = rig(rows={"Built-in": row(CONTROL), "TV": row("output.1"), "Projector": row("output.2")})
    tv = r.g.mons[1]
    sl = r.slots[0]
    win = sl.win
    r.run_for(0.5)
    sl.switches.flip_y = True       # a desk's, on the param: no row knows
    r.g.unplug(tv)
    r.tick()
    r.store.set("TV", flip_x=True, fullscreen=True)
    r.tick()
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert sl.win == win, "the same window"
    assert sl.switches.flip_x is True and r.main.fullscreen is True, "what the panel says"
    assert sl.switches.flip_y is True, "and what the row never touched stands"
    r.tick()
    assert r.main.mode == "fullscreen" and r.g.get_window_pos(win) == tv.rect[:2]


def test_what_the_other_mac_chose_waits_behind_a_line_and_a_button(rig, tmp_path, monkeypatch):  # noqa: F811
    # both have a "Built-in Retina Display", so a shared row mustn't move a window in a show
    r = rig()
    r.store.rows["TV"] = row("output.2", at=2e9)        # as the merge lands it
    r.g.log.clear()
    r.run_for(1.0)
    assert r.shown() == {"TV": 1, "Projector": 2} and r.g.log == [], "nothing moved"
    assert r.plug.others_chose() == [("TV", "output.2")]
    # a display that isn't here takes its row as it comes, and acts on it when it arrives
    r.store.rows["Dell"] = row("output.3", at=2e9)
    new = Mon("Dell", (-1920, 0, 1920, 1080), 9)
    r.g.plug(new)
    r.run_for(SETTLE_S)
    assert r.shown()["Dell"] == 3, "not here to move"
    assert r.shown()["TV"] == 1, "still waiting"
    # the panel's button
    r.plug.take_others()
    r.tick()
    assert r.shown()["TV"] == 2 and r.plug.others_chose() == []

    # one's own pick isn't the other Mac's
    r = rig()
    r.run_for(0.5)
    r.store.set_target("TV", "output.3", ["Built-in", "TV", "Projector"])
    assert r.plug.others_chose() == [], "a frame from being acted on, no warning flashes"
    r.tick()
    assert r.plug.others_chose() == []

    # the panel shows the line and its button takes them
    root = tmp_path / "Drive"
    root.mkdir()
    (tmp_path / "home").mkdir()
    with build_rig(tmp_path) as rg:
        rg.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(1600, 900)
        store = DisplayList(root, tmp_path / "home", seed={"Built-in": row(CONTROL)})
        store.sync()
        taken = []
        plug = SimpleNamespace(lines=lambda: ["TV has gone: output 1 waits for it, and the other pictures go on."],
                               others_chose=lambda: [("Built-in", "output.1")], take_others=lambda: taken.append(1))
        scr = [placement.Screen("Built-in", 0, 0, 1728, 1117, (0, 0), 1)]
        run = Running(store, lambda: scr, rg.panel.outputs, plug=plug)
        rg.panel.displays = run
        d = Driver(step=lambda: frame(rg.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        rg.reg["ui.page"].set(PAGE_KEYS.index("output"))
        d.run(d.wait(3))
        said: list[str] = []
        real = imgui.text_colored
        imgui.text_colored = lambda c, t: (said.append(t), real(c, t))[1]
        try:
            d.run(d.wait(1))
        finally:
            imgui.text_colored = real
        assert any("TV has gone" in t for t in said)
        assert any(t.startswith(hotplug.OTHER_MAC) and "Built-in" in t for t in said)
        d.run(d.click("display.others"), d.park(), d.wait(2))
        assert taken == [1]
        assert ui_displays.TIP_TAKE


def test_displays_keep_their_numbers_for_the_run_by_uid(rig):  # noqa: F811
    # a twin plugged in on the left leaves the window on its display
    r = rig(mons=[_laptop(), _tv(x=3648, uid=2)], rows={"Built-in": row(CONTROL), "TV": row("output.1")})
    _, right = r.g.mons
    win = r.slots[0].win
    twin = _tv(x=1728, uid=7)
    r.g.plug(twin)
    r.run_for(SETTLE_S)
    assert r.slots[0].win == win and win in r.g.windows, "the same window"
    assert r.on(win, right)
    tags = r.run.labels(r.plug.screens)
    assert tags == ["Built-in", "TV #1", "TV #2"], "numbered by arrival, for the run"
    assert placement.labels(r.plug.screens)[1] == "TV #2", "where a restart would number it"
    assert r.slots[0].display == "TV #1"
    assert r.shown() == {"TV #1": 1}, "the new one waits: it has no row"
    assert any("A restart numbers them" in s for s in r.plug.lines())

    # either twin going leaves the other its job
    rows = {"Built-in": row(CONTROL), "TV #1": row("output.1"), "TV #2": row("output.2")}
    r = rig(mons=[_laptop(), _tv(x=1728, uid=2), _tv(x=3648, uid=7)], rows=rows)
    _, left, right = r.g.mons
    one, two = r.slots[0].win, r.slots[1].win
    # the left goes: by place the right would be "TV", the left's row
    r.g.unplug(left)
    r.run_for(HOLD_S + 0.1)
    assert r.slots[1].win == two and r.slots[1].display == "TV #2" and not r.slots[0].opened
    assert r.run.labels(r.plug.screens) == ["Built-in", "TV #2"]
    r.g.plug(left)
    r.run_for(SETTLE_S)
    assert r.shown() == {"TV #1": 1, "TV #2": 2} and r.slots[1].win == two
    assert r.on(r.slots[0].win, left)
    # the right goes
    one = r.slots[0].win
    r.g.unplug(right)
    r.run_for(HOLD_S + 0.1)
    assert r.shown() == {"TV": 1} and r.slots[0].win == one
    r.g.plug(right)
    r.run_for(SETTLE_S)
    assert r.shown() == {"TV #1": 1, "TV #2": 2} and r.on(r.slots[1].win, right)

    # twins both out and back in turn keep their jobs by the Mac's id
    rows = {"TV #1": row("output.1"), "TV #2": row("output.2"), "Built-in": row(CONTROL)}
    r = rig(mons=[_laptop(), _tv(x=1728, uid=2), _tv(x=3648, uid=7)], rows=rows)
    _, left, right = r.g.mons
    r.g.unplug(left, right)
    r.run_for(HOLD_S + 0.1)
    r.g.plug(right)         # the right first: lone, by name it would be the first's
    r.run_for(SETTLE_S)
    assert r.shown() == {"TV #2": 2} and r.on(r.slots[1].win, right)
    r.g.plug(left)
    r.run_for(SETTLE_S)
    assert r.shown() == {"TV #1": 1, "TV #2": 2}

    # a number given away is never claimed back: two connected twins must never claim one number,
    # or a live window changes job by list order, with nobody choosing
    a, b = placement.Screen("TV", 0, 0, 10, 10, (0, 0), 1), placement.Screen("TV", 10, 0, 10, 10, (10, 0), 2)
    c = placement.Screen("TV", 20, 0, 10, 10, (20, 0), 3)
    held: dict = {}
    assert placement.labels([a, b], held) == ["TV #1", "TV #2"]
    assert placement.labels([b], held) == ["TV #2"]
    assert placement.labels([b, c], held) == ["TV #2", "TV #1"], "the lowest free"
    assert placement.labels([a, b, c], held) == ["TV #3", "TV #2", "TV #1"], "C keeps it, whatever the order"
    assert placement.labels([c, a, b], held) == ["TV #1", "TV #3", "TV #2"]
    assert len(set(held.values())) == len(held)
    # with its number still free, it takes it back
    held2: dict = {}
    placement.labels([a, b], held2)
    placement.labels([b], held2)
    assert placement.labels([a, b], held2) == ["TV #1", "TV #2"]
