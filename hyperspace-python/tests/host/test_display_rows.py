"""The display rows: what each display shows, the shared displays.json, the library away, the seed from config.toml and which library opens."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
from imgui_bundle import imgui
from support.app_boundary import _Ctx, _PlaceGlfw, _Pres, _Renderer, _rig_root, _SwapGlfw
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import app, config, displays, placement, sharedfile, ui_displays
from hyperspace.displays import CONTROL, COPY, FILE, SCHEMA, DisplayList, Running, row, wanted
from hyperspace.placement import Screen
from hyperspace.ui import PAGE_KEYS

LAPTOP = Screen("Built-in", 0, 38, 1728, 1041, (0, 0))
TV_LEFT = Screen("TV", 1728, 0, 1920, 1080, (1728, 0))
TV_RIGHT = Screen("TV", 3648, 0, 1920, 1080, (3648, 0))
SCREENS = [LAPTOP, TV_RIGHT, TV_LEFT]       # listed out of order, as a plug order may


@pytest.fixture
def macs(tmp_path):
    """The library, and two homes."""
    root, one, two = tmp_path / "Drive", tmp_path / "one", tmp_path / "two"
    for d in (root, one, two):
        d.mkdir()
    return root, one, two


def _dirs(base: Path):
    """A library and a home under `base`."""
    root, home = base / "Drive", base / "home"
    root.mkdir(parents=True)
    home.mkdir()
    return root, home


def on_disk(root: Path) -> dict:
    return json.loads((root / FILE).read_text())["displays"]


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def opened(root, home, seed=None, **kw) -> DisplayList:
    store = DisplayList(root, home, seed=seed, **kw)
    store.sync()
    return store


def read(store, tag):
    return displays.read_row(store.rows[tag])["target"]


def read_flip(store, tag):
    return displays.read_row(store.rows[tag])["flip_x"]


def _cfg(**output):
    return {"output": {**config.DEFAULTS["output"], **output}}


class _Fake(_PlaceGlfw):
    def __init__(self, mons=None):
        super().__init__(mons)
        self.titles: dict = {}

    def create_window(self, w, h, title, mon, share):
        win = super().create_window(w, h, title, mon, share)
        self.titles[win] = title
        return win


def _launch(monkeypatch, rows, cfg=None, home=None, fake=None):
    g = fake if fake is not None else _Fake()
    monkeypatch.setattr(app, "glfw", g)
    cfg = cfg if cfg is not None else _cfg()
    want = wanted(rows, placement.screens(g))
    slots, ctrl = app._windows(False, cfg, home, "root", want)
    return g, slots, ctrl, cfg, want


class _Win:
    """A window's settings, as the rows see them."""

    def __init__(self):
        self.fullscreen = False


def _running(store, scr, slots, opened_now):
    return Running(store, lambda: scr, slots, opened_now)


@pytest.fixture
def rows(tmp_path, monkeypatch):
    """The real panel over four slots and a real store in a scratch library, over stand-in
    displays: two with one name, and a render on both, each with its own flips."""
    root = tmp_path / "Drive"
    root.mkdir()
    (tmp_path / "home").mkdir()
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(1600, 900)
        r.store = opened(root, tmp_path / "home", seed={
            "Built-in": row(CONTROL), "TV #1": row("output.1", flip_x=True), "TV #2": row("output.1", flip_y=True)})
        r.root = root
        slots = r.panel.outputs
        slots[0].win, slots[0].display = "w1", "TV #1"
        slots[0].switches.flip_x = True
        slots[0].output = r.panel.output
        r.also = app.Also("TV #2", win="w2", flip_y=True, output=_Win())
        slots[0].also = [r.also]
        for sl in slots[1:]:
            sl.win = None
        r.panel.displays = _running(r.store, SCREENS, slots, {
            "Built-in": CONTROL, "TV": "output.1", "TV #2": "output.1"})
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        r.reg["ui.page"].set(PAGE_KEYS.index("output"))
        d.run(d.wait(3))
        r.d = d
        yield r


def _texts(r, d):
    """The words a frame of the section drew."""
    said: list[str] = []
    real = imgui.text_colored
    imgui.text_colored = lambda c, t: (said.append(t), real(c, t))[1]
    try:
        d.run(d.wait(1))
    finally:
        imgui.text_colored = real
    return said


# ---- what should be open


def test_a_display_has_one_target_and_a_target_may_go_to_several():
    want = wanted({"Built-in": row(CONTROL), "TV #1": row("output.1", flip_x=True),
                   "TV #2": row("output.1", fullscreen=True)}, SCREENS)
    assert want.control.display == "Built-in"
    (left, right) = want.renders[1]
    assert (left.display, left.index, left.flip_x, left.fullscreen) == ("TV #1", 2, True, False)
    assert (right.display, right.index, right.flip_x, right.fullscreen) == ("TV #2", 1, False, True)
    assert want.shown == {"Built-in": CONTROL, "TV #1": "output.1", "TV #2": "output.1"}


def test_the_control_window_goes_to_one_display(rows):
    want = wanted({"Built-in": row(CONTROL), "TV #1": row(CONTROL), "TV #2": row("output.9")}, SCREENS)
    assert want.control.display == "Built-in", "the first across the desk"
    assert want.shown["TV #1"] == "" and want.shown["TV #2"] == ""
    assert not want.renders
    assert len(want.notes) == 2 and "goes to one" in want.notes[0] and "output.9" in want.notes[1]

    r, d = rows, rows.d
    d.run(d.pick("display.1.target", 1), d.park(), d.wait(2))
    r.store.sync()
    disk = on_disk(r.root)
    assert disk["TV"]["target"] == CONTROL and disk["Built-in"]["target"] == ""
    assert wanted(r.store.current, SCREENS).control.display == "TV #1"
    assert "display.1.flip_x" not in r.d.rects


def test_a_row_on_a_display_away_opens_nothing():
    want = wanted({"Projector": row("output.2")}, [LAPTOP])
    assert not want.renders and want.away == {2: ["Projector"]} and want.shown == {"Built-in": ""}


def test_the_panel_has_a_target_row_per_connected_display(rows):
    drawn = rows.d.rects
    assert {f"display.{k}.target" for k in range(3)} <= set(drawn)
    assert "display.3.target" not in drawn
    assert "display.0.flip_x" not in drawn, "the control window has neither"
    assert "display.1.flip_x" in drawn and "display.2.fullscreen" in drawn


def test_a_change_of_target_is_written_and_acts_at_once(rows):
    r, d = rows, rows.d
    d.run(d.pick("display.2.target", 3), d.park(), d.wait(2))     # nothing, control, output 1, output 2
    r.store.sync()
    assert on_disk(r.root)["TV #2"]["target"] == "output.2"
    assert r.store.chosen, "what a running app acts on"
    want = wanted(r.store.current, SCREENS)
    assert [o.display for o in want.renders[2]] == ["TV #2"]
    assert [o.display for o in want.renders[1]] == ["TV #1"]
    assert not any("⌘R" in t for t in _texts(r, d))
    assert "⌘R" not in ui_displays.TIP_TARGET


def test_flips_and_fullscreen_ticks_go_to_their_own_display(rows):
    r, d = rows, rows.d
    one = r.panel.outputs[0]

    # a fullscreen tick reads what the desk set
    assert r.panel.output.fullscreen is False
    r.reg["output.fullscreen"].set(True)
    d.run(d.wait(2))
    d.run(d.click("display.1.fullscreen"), d.park(), d.wait(2))
    assert r.panel.output.fullscreen is False, "one click takes it off"
    r.store.sync()
    assert on_disk(r.root)["TV"]["fullscreen"] is False

    # a retargeted display keeps its flips
    d.run(d.pick("display.1.target", 3), d.park(), d.wait(2))
    d.run(d.click("display.1.flip_y"), d.park(), d.wait(2))
    assert one.switches.flip_y is False, "what's open is output 1's until the window has changed"
    r.store.sync()
    assert on_disk(r.root)["TV"]["flip_y"] is True
    d.run(d.click("display.1.flip_y"), d.park(), d.wait(2))     # put it back as it was
    d.run(d.pick("display.1.target", 2), d.park(), d.wait(2))
    assert (one.switches.flip_x, one.switches.flip_y) == (True, False)

    # a render on two displays has flips on each at once
    d.run(d.click("display.1.flip_y"), d.park(), d.wait(2))
    assert (one.switches.flip_x, one.switches.flip_y) == (True, True), "its first display's: the param"
    assert (r.also.flip_x, r.also.flip_y) == (False, True), "the other's are its own"
    d.run(d.click("display.2.flip_x"), d.park(), d.wait(2))
    assert (r.also.flip_x, r.also.flip_y) == (True, True)
    assert (one.switches.flip_x, one.switches.flip_y) == (True, True)
    d.run(d.click("display.2.fullscreen"), d.park(), d.wait(2))
    assert r.also.output.fullscreen is True and r.panel.output.fullscreen is False
    d.run(d.click("display.1.fullscreen"), d.park(), d.wait(2))
    assert r.panel.output.fullscreen is True
    r.store.sync()
    disk = on_disk(r.root)
    assert (disk["TV"]["flip_x"], disk["TV"]["flip_y"], disk["TV"]["fullscreen"]) == (True, True, True)
    assert (disk["TV #2"]["flip_x"], disk["TV #2"]["flip_y"], disk["TV #2"]["fullscreen"]) == (True, True, True)


def test_every_output_slot_exists_from_launch(monkeypatch):
    from hyperspace.overlay import register_switches
    from hyperspace.params import Registry

    g, slots, ctrl, _cfgd, _ = _launch(monkeypatch, {"Projector": row("output.3")})
    assert [s.n for s in slots] == [1, 2, 3, 4]
    assert slots[2].opened and not slots[0].opened and not slots[1].opened and not slots[3].opened
    assert g.pos[slots[2].win] == (1728 + 16, 16)
    assert set(g.size) == {slots[2].win, ctrl}
    reg = Registry()
    ids = register_switches(reg, slots)
    assert {f"output.{n}.{k}" for n in (1, 2, 3, 4) for k in ("picture", "hands", "flip_x", "flip_y", "dim", "cut_through")} == set(ids)


def test_the_switches_are_registered_from_the_configs_launch_values(monkeypatch, tmp_path):
    from hyperspace.overlay import register_switches
    from hyperspace.params import Registry

    g = _Fake()
    monkeypatch.setattr(app, "glfw", g)
    cfg = {"output": {"screens": [dict(e) for e in ({"name": "glass"}, {
        "name": "projector", "monitor": 1, "picture": False, "flip_x": True, "dim": 0.5})]}}
    slots, _ = app._windows(False, cfg, tmp_path)
    reg = Registry()
    register_switches(reg, slots)
    assert reg["output.2.picture"].value is False and reg["output.2.flip_x"].value is True
    assert reg["output.2.dim"].value == 0.5 and reg["output.1.dim"].value == 1.0
    reg["output.2.picture"].set(True)
    log: list[str] = []
    sizes = {"win1": (640, 400), "win3": (640, 400)}
    monkeypatch.setattr(app, "glfw", _SwapGlfw(log, sizes))
    for sl in slots:
        sl.presenter = _Pres(log, sl.name)
    r = _Renderer(log)
    app._draw_render(r, _Ctx(log), object(), slots, _rig_root(log, slots), flush=lambda: None)
    assert r.calls[0][1].switches is slots[1].switches and r.calls[0][1].switches.picture


def test_names_survive_plug_order_and_twins_come_and_go_as_one_memory(macs, tmp_path, monkeypatch):
    # a lone display and the first of a pair are one memory
    assert wanted({"TV": row("output.1")}, [LAPTOP, TV_LEFT, TV_RIGHT]).shown["TV #1"] == "output.1"
    assert wanted({"TV #1": row("output.1")}, [LAPTOP, TV_LEFT]).shown["TV"] == "output.1"
    both = wanted({"TV": row("output.1", at=1.0), "TV #1": row("output.2", at=2.0)}, [TV_LEFT, TV_RIGHT])
    assert both.shown["TV #1"] == "output.2" and both.shown["TV #2"] == "", "the later of the two"
    assert both.away == {}, "and neither is away"

    # an order of plugging doesn't move a job
    plug_rows = {"TV #1": row("output.1"), "TV #2": row("output.2")}
    a = wanted(plug_rows, [LAPTOP, TV_LEFT, TV_RIGHT])
    b = wanted(plug_rows, [LAPTOP, TV_RIGHT, TV_LEFT])
    assert a.renders[1][0].index == 1 and b.renders[1][0].index == 2
    assert a.renders[2][0].index == 2 and b.renders[2][0].index == 1

    # a second TV plugged in and out is one memory
    root, one, _ = macs
    store = opened(root, one, seed={"TV": row("output.1")})
    pair = [TV_LEFT, TV_RIGHT]
    tag = placement.labels(pair)[0]
    assert tag == "TV #1"
    store.set(tag, flip_x=True)
    store.sync()
    assert list(store.rows) == ["TV"] and on_disk(root)["TV"]["flip_x"] is True
    want = wanted(store.current, pair)
    assert want.away == {} and want.renders[1][0].flip_x is True and want.renders[1][0].display == "TV #1"
    store.set("TV #2", target="output.2")
    assert set(store.rows) == {"TV", "TV #2"}
    alone = wanted(store.current, [TV_LEFT])
    assert alone.renders[1][0].display == "TV" and alone.renders[1][0].flip_x is True
    assert alone.away == {2: ["TV #2"]}, "the second's job waits for it"
    assert placement.memory("TV #1") == placement.memory("TV") == "TV"
    assert placement.memory("TV #2") == "TV #2" and placement.memory("DELL (2)") == "DELL"

    # a second of a name plugged in mid-run is the same window
    mid_root, mid_home = _dirs(tmp_path / "mid")
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(1600, 900)
        store = opened(mid_root, mid_home, seed={"Built-in": row(CONTROL), "TV": row("output.1")})
        slots = r.panel.outputs
        slots[0].win, slots[0].display, slots[0].output = "w1", "TV", r.panel.output
        slots[0].also = []
        scr = [LAPTOP, TV_LEFT]
        run = Running(store, lambda: scr, slots, displays.opened_of(slots, displays.Opening("Built-in", 0)))
        r.panel.displays = run
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        r.reg["ui.page"].set(PAGE_KEYS.index("output"))
        d.run(d.wait(3))
        assert run.opened == {"TV": "output.1", "Built-in": CONTROL}
        scr.append(TV_RIGHT)                # the second plugged in: "TV" is "TV #1" now
        assert placement.labels(scr) == ["Built-in", "TV #1", "TV #2"]
        d.run(d.wait(2))
        assert run.window_on("TV #1") == (slots[0], None) and run.opened_on("TV #1") == "output.1"
        d.run(d.click("display.1.flip_x"), d.park(), d.wait(2))
        assert slots[0].switches.flip_x is True, "the tick reaches it"
        store.sync()
        assert on_disk(mid_root)["TV"]["flip_x"] is True and "TV #1" not in on_disk(mid_root)
        # unplugged again: one row, one window
        scr.pop()
        d.run(d.wait(2))
        assert run.window_on("TV") == (slots[0], None)


def test_a_row_under_an_old_label_is_put_right_once(macs):
    root, one, _ = macs
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "displays": {"TV #1": row("output.1", at=5.0)}}))
    store = opened(root, one)
    assert list(on_disk(root)) == ["TV"] and list(store.rows) == ["TV"]


# ---- the file


def test_two_macs_converge_with_no_ping_pong(macs, monkeypatch):
    root, one, two = macs
    wrote = []
    real = sharedfile.put
    monkeypatch.setattr(sharedfile, "put", lambda p, t, n=None: (wrote.append(p.name), real(p, t, n)))
    wall_a, wall_b = Clock(100.0), Clock(100.0)
    a = opened(root, one, wall=wall_a)
    b = opened(root, two, wall=wall_b)
    a.set("TV", target="output.1")
    wall_b.t = 101.0
    b.set("TV", target="output.2")      # the same display, chosen on both, the later wins
    b.set("DELL", target=CONTROL)
    for _ in range(3):
        a.sync()
        b.sync()
    assert a.rows == b.rows == on_disk(root)
    assert read(a, "TV") == "output.2" and read(a, "DELL") == CONTROL
    wrote.clear()
    for _ in range(6):
        a.sync()
        b.sync()
    assert FILE not in wrote, "the file says it, so neither writes"


def test_an_older_copy_landing_over_ours_loses_but_keeps_its_rows(macs):
    root, one, _ = macs
    store = opened(root, one, wall=Clock(500.0))
    store.set("TV", target="output.2")
    store.sync()
    good = (root / FILE).read_text()
    old = {"TV": row("output.1", at=1.0), "Gone": row("output.3", at=2.0)}
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "displays": old}))
    store.sync()
    assert on_disk(root)["TV"] == store.rows["TV"] and read(store, "TV") == "output.2"
    assert read(store, "Gone") == "output.3", "and what it held that we didn't is kept"
    assert json.loads(good)["displays"]["TV"] == on_disk(root)["TV"]


def test_an_edit_beats_the_row_it_replaces_whatever_the_clock(macs):
    root, one, _ = macs
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "displays": {"TV": row("output.1", at=9e9)}}))
    store = opened(root, one, wall=Clock(5.0))
    store.set("TV", target="output.2")
    store.sync()
    assert on_disk(root)["TV"]["target"] == "output.2"


@pytest.mark.parametrize("junk", ['{"schema": "displ', "not json", '{"schema": "displays/2", "displays": {}}',
                                  '{"schema": "displays/1", "displays": {"TV": 3}}', "[1]", "\xff"])
def test_an_unreadable_displays_json_is_never_written_over(macs, junk):
    root, one, _ = macs
    (root / FILE).write_text(junk, encoding="latin-1")
    store = opened(root, one, seed={"TV": row("output.1")})
    assert (root / FILE).read_text(encoding="latin-1") == junk
    assert store.current == {"TV": row("output.1")} and "could not be read" in store.said
    store.set("DELL", target="output.2")
    store.sync()
    assert (root / FILE).read_text(encoding="latin-1") == junk
    # good again: what stood goes in, with no restart
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "displays": {"Other": row("output.3")}}))
    store.sync()
    assert set(on_disk(root)) == {"TV", "DELL", "Other"} and store.said == ""


# ---- the library away


def test_the_library_away_runs_on_this_macs_copy_and_catches_up(macs):
    root, one, _ = macs
    opened(root, one, seed={"TV": row("output.1")})
    gone = root.with_name("elsewhere")
    root.rename(gone)
    store = opened(root, one)
    assert store.rows == {"TV": row("output.1")} and "isn't there" in store.said
    assert not root.exists(), "nothing is made in a folder that isn't there"
    store.set("TV", target="output.2")
    store.sync()
    json_copy = json.loads((one / COPY).read_text())
    assert json_copy["displays"]["TV"]["target"] == "output.2", "the change waits in the copy"
    # a restart while it's away: the copy carries the change
    store = opened(root, one)
    assert read(store, "TV") == "output.2"
    # back, with no restart
    gone.rename(root)
    store.sync()
    assert on_disk(root)["TV"]["target"] == "output.2" and store.said == ""


def test_a_stalled_drive_holds_up_neither_the_launch_nor_a_frame(macs, monkeypatch):
    root, one, _ = macs
    release = threading.Event()
    real = displays._cycle
    monkeypatch.setattr(displays, "LAUNCH_S", 0.05)
    monkeypatch.setattr(displays, "_cycle", lambda *a: (release.wait(displays.SYNC_S), real(*a))[1])
    clock = Clock(10.0)
    store = DisplayList(root, one, seed={"TV": row("output.1")}, clock=clock)
    assert store.rows == {"TV": row("output.1")} and "isn't answering" in store.said
    store.set("TV", target="output.2")
    store.look()
    clock.t += displays.STALL_S + 1
    store.look()
    assert "isn't answering" in store.said
    release.set()
    store.sync()
    assert on_disk(root)["TV"]["target"] == "output.2" and store.said == ""


def test_a_quit_writes_this_macs_copy_and_says_when_it_cannot(tmp_path, monkeypatch, capsys):
    root, one = _dirs(tmp_path / "stuck")
    store = opened(root, one, seed={"TV": row("output.1")})
    hold, entered = threading.Event(), threading.Event()
    real = sharedfile.put
    real_close_s = displays.CLOSE_S

    def stuck(path, text, tmp_name=None, still=None):
        if tmp_name is None:            # the worker's write, not the quit's
            entered.set()
            hold.wait(displays.SYNC_S)
        real(path, text, tmp_name, still)

    monkeypatch.setattr(sharedfile, "put", stuck)
    monkeypatch.setattr(displays, "CLOSE_S", 0.0)
    store.set("TV", target="output.2")
    assert entered.wait(displays.SYNC_S)
    store.set("TV", flip_x=True)
    store.close()
    saved = json.loads((one / COPY).read_text())["displays"]["TV"]
    assert saved["target"] == "output.2" and saved["flip_x"] is True, "the newest, at the quit"
    hold.set()
    assert store._local.wait(displays.SYNC_S)
    assert json.loads((one / COPY).read_text())["displays"]["TV"]["flip_x"] is True, "and it stays"
    monkeypatch.setattr(sharedfile, "put", real)
    monkeypatch.setattr(displays, "CLOSE_S", real_close_s)
    again = opened(root, one)
    assert displays.read_row(again.current["TV"])["flip_x"] is True

    root, one = _dirs(tmp_path / "full")
    notes = []
    store = opened(root, one, notes=notes)
    store.set("TV", target="output.2")
    store.sync()

    def refused(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr(sharedfile, "put", refused)
    store.close()
    assert any("not saved at quit" in n for n in notes) and "not saved at quit" in capsys.readouterr().err


# ---- the seed


def test_the_seed_turns_the_configs_output_keys_into_rows():
    notes = []
    cfg = _cfg(monitor="TV #2", control_monitor=0, fullscreen=True)
    assert displays.seed_rows(cfg, SCREENS, {}, notes) == {
        "TV #2": row("output.1", fullscreen=True), "Built-in": row(CONTROL)}
    assert not notes

    notes = []
    cfg = _cfg(screens=[{**config.SCREEN, "monitor": 1, "flip_x": True},
                        {**config.SCREEN, "monitor": "TV #1", "fullscreen": True},
                        {**config.SCREEN, "monitor": 1},
                        {**config.SCREEN, "window": False, "syphon": "x"}])
    rows = displays.seed_rows(cfg, SCREENS, {}, notes)
    assert rows["TV #2"] == row("output.1", flip_x=True)
    assert rows["TV"] == row("output.2", fullscreen=True), "a first's memory"
    assert "output.3" not in {e["target"] for e in rows.values()}
    assert len(notes) == 1 and "output 3" in notes[0] and "one target" in notes[0]


def test_with_no_say_the_seed_follows_where_the_windows_were():
    notes = []
    rows = displays.seed_rows(_cfg(), [LAPTOP], {}, notes)
    assert rows == {"Built-in": row("output.1")}, "one display: the render has it, the control floats"
    seen = {"render": [{"x": 3700, "y": 100, "w": 800, "h": 500}], "control": {"x": 100, "y": 90, "w": 800, "h": 800}}
    rows = displays.seed_rows(_cfg(), [LAPTOP, TV_LEFT, TV_RIGHT], seen, notes)
    assert rows == {"TV #2": row("output.1"), "Built-in": row(CONTROL)}


def test_a_name_away_is_seeded_and_an_index_away_is_not():
    notes = []
    assert displays.seed_rows(_cfg(monitor="Projector", control_monitor=9), [LAPTOP], {}, notes) == {
        "Projector": row("output.1")}
    assert any("control_monitor = 9" in n for n in notes)


def test_the_seed_is_spent_once_per_mac(tmp_path):
    root, one = _dirs(tmp_path / "first")
    notes = []
    opened(root, one, seed={"TV": row("output.1")}, notes=notes)
    assert on_disk(root) == {"TV": row("output.1")}
    assert json.loads((root / FILE).read_text())["schema"] == SCHEMA == "displays/1"
    assert any("made from" in n for n in notes)
    notes = []
    opened(root, one, seed={"TV": row("output.2"), "New": row("output.3")}, config_says=["monitor"], notes=notes)
    assert on_disk(root) == {"TV": row("output.1")}, "the seed is spent"
    assert any("config.toml's monitor isn't read" in n for n in notes)

    # the home as the library spends it too
    home = tmp_path / "homelib"
    home.mkdir()
    a, b = Screen("A", 0, 0, 1920, 1080, (0, 0)), Screen("B", 1920, 0, 1920, 1080, (1920, 0))
    store = DisplayList.open(_cfg(monitor=-1), home, [a, b])
    store.sync()
    store.close()
    assert store.path.parent == home and (home / COPY).exists()
    store = DisplayList.open(_cfg(monitor=-1), home, [b, a])
    store.sync()
    assert set(store.rows) == {"A"} and list(wanted(store.current, [b, a]).renders[1]) == [
        displays.Opening("A", 1)]

    # a launch that saw no displays spends nothing
    root, home = _dirs(tmp_path / "none")
    cfg = {**_cfg(monitor=0), "library": {"path": str(root)}}
    store = DisplayList.open(cfg, home, [])
    store.sync()
    store.close()
    assert not store.seeded and not json.loads((home / COPY).read_text())["seeded"]
    store = DisplayList.open(cfg, home, [LAPTOP])
    store.sync()
    assert store.seeded and on_disk(root) == {"Built-in": row("output.1")}


def test_a_second_mac_adds_only_what_the_rows_lack(tmp_path):
    root, one = _dirs(tmp_path / "macs")
    two = tmp_path / "macs" / "two"
    two.mkdir()
    opened(root, one, seed={"TV": row("output.1")})
    opened(root, two, seed={"TV": row("output.2"), "DELL": row(CONTROL)})
    assert on_disk(root) == {"TV": row("output.1"), "DELL": row(CONTROL)}

    # a Mac with no say adds no display to rows it finds
    root, home = _dirs(tmp_path / "nosay")
    cfg = {**_cfg(), "library": {"path": str(root)}}
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "displays": {"Projector": row("output.1", at=5.0)}}))
    store = DisplayList.open(cfg, home, [LAPTOP])
    store.sync()
    assert set(store.rows) == {"Projector"}, "output 1 has a row: nothing added"
    (root / FILE).unlink()
    (home / COPY).unlink()
    store = DisplayList.open(cfg, home, [LAPTOP])
    store.sync()
    assert on_disk(root) == {"Built-in": row("output.1")}

    # an existing row keeps its target
    root, home = _dirs(tmp_path / "keeps")
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "displays": {"Built-in": {"target": "output.2"}}}))
    store = DisplayList.open({**_cfg(), "library": {"path": str(root)}}, home, [LAPTOP])
    store.sync()
    assert displays.read_row(store.current["Built-in"])["target"] == "output.2"


def test_a_config_that_did_not_read_seeds_nothing_and_runs_on_a_default(tmp_path):
    root, one = _dirs(tmp_path / "held")
    held = opened(root, one, seed={"TV": row("output.1")}, hold_seed=True)
    assert not (root / FILE).exists(), "a default nobody chose isn't written"
    assert held.current == {"TV": row("output.1")} and "didn't read" in held.said
    # a display chosen meanwhile is kept
    held.set("DELL", target="output.2")
    held.sync()
    assert list(on_disk(root)) == ["DELL"]
    again = opened(root, one, seed={"TV": row("output.1")})
    assert set(on_disk(root)) == {"TV", "DELL"} and again.seeded, "the next good launch reads it"

    # a choice under a held seed keeps the default's other rows
    store = DisplayList(Path("/nonexistent-sc2"), None, seed={"Built-in": row("output.1"), "B": row("")},
                        hold_seed=True, local_only=True)
    store.set("B", flip_x=True)
    assert wanted(store.current, [LAPTOP]).renders[1][0].display == "Built-in"
    assert read_flip(store, "B")

    # real rows read under a held seed replace the default
    root, one = _dirs(tmp_path / "real")
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "displays": {"TV": row("output.2", at=5.0)}}))
    store = opened(root, one, seed={"Built-in": row("output.1")}, hold_seed=True)
    assert set(store.current) == {"TV"}, "a default nobody chose gives way"

    # with the library away the default is unspent
    root, home = tmp_path / "away" / "Drive", tmp_path / "away" / "home"
    home.mkdir(parents=True)
    cfg = {**_cfg(), "library": {"path": str(root)}}
    store = DisplayList.open(cfg, home, [LAPTOP])
    assert wanted(store.current, [LAPTOP]).renders[1][0].display == "Built-in" and not store.seeded
    store.close()
    root.mkdir()
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "displays": {"Projector": row("output.1", at=5.0)}}))
    store = DisplayList.open(cfg, home, [LAPTOP])
    store.sync()
    assert set(store.current) == {"Projector"} and store.seeded


def test_the_library_opened_is_the_configs_or_this_macs_last_never_the_home(tmp_path):
    root, home = _dirs(tmp_path / "cfg")
    cfg = {**_cfg(monitor=0), "library": {"path": str(root)}}
    store = DisplayList.open(cfg, home, [LAPTOP])
    store.sync()
    assert on_disk(root) == {"Built-in": row("output.1")} and store.path.parent == root
    assert (home / COPY).exists()
    bad = {**_cfg(), "library": {"path": str(root)}, "error": "config.toml: bad"}
    (home / COPY).unlink()
    store = DisplayList.open(bad, home, [LAPTOP])
    assert not store.seeded and store.held

    # a config that won't parse finds the library from this Mac's copy
    root, home = _dirs(tmp_path / "typo")
    good = {**_cfg(monitor=0), "library": {"path": str(root)}}
    store = DisplayList.open(good, home, [LAPTOP])
    store.sync()
    store.close()
    typo = {**_cfg(), "library": {"path": ""}, "error": "config: bad"}
    store = DisplayList.open(typo, home, [LAPTOP])
    assert store.root == root and displays.read_row(store.current["Built-in"])["target"] == "output.1"
    store.set("Built-in", flip_x=True)
    store.sync()
    assert on_disk(root)["Built-in"]["flip_x"] is True
    assert not (home / FILE).exists(), "nothing goes astray in the home"

    # with no library known a choice is kept for a good launch
    root, home = _dirs(tmp_path / "unknown")
    store = DisplayList.open(typo, home, [LAPTOP])
    assert store.local_only and store.current == {"Built-in": row("output.1")}
    store.set("Built-in", flip_y=True)
    store.sync()
    store.close()
    assert not (home / FILE).exists() and not (root / FILE).exists()
    good = {**_cfg(), "library": {"path": str(root)}}
    store = DisplayList.open(good, home, [LAPTOP])
    store.sync()
    assert on_disk(root)["Built-in"]["flip_y"] is True, "what was chosen reaches the library"

    # a library in the home is still found with no copy
    bare = tmp_path / "bare"
    bare.mkdir()
    (bare / FILE).write_text(json.dumps({"schema": SCHEMA, "displays": {"TV": row("output.2", at=5.0)}}))
    store = DisplayList.open(typo, bare, [LAPTOP])
    assert not store.local_only and displays.read_row(store.current["TV"])["target"] == "output.2"
    assert set(store.current) == {"TV"}


# ---- --laptop


def test_laptop_opens_one_plain_window_and_leaves_the_rows_alone(monkeypatch):
    g = _Fake()
    monkeypatch.setattr(app, "glfw", g)
    cfg = _cfg(monitor=1, fullscreen=True, screens=[{**config.SCREEN, "monitor": 1}, {**config.SCREEN}])
    config.laptop(cfg)
    slots, _ = app._windows(False, cfg, None, "root")
    assert len(slots) == 1 and slots[0].opened and slots[0].monitor == -1 and not slots[0].fullscreen
    assert "neither read nor written" in cfg["notes"][-1]
