"""The display rows: what each display shows, the shared displays.json, the library away, the seed from config.toml and which library opens."""

from __future__ import annotations

from pathlib import Path

import pytest
from imgui_bundle import imgui
from support.app_boundary import _Ctx, _PlaceGlfw, _Pres, _Renderer, _rig_root, _SwapGlfw
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import app, config, displays, machinestore, metastore, placement, ui_displays
from hyperspace.displays import CONTROL, DisplayList, Running, row, wanted
from hyperspace.placement import Screen
from hyperspace.ui import PAGE_KEYS

LAPTOP = Screen("Built-in", 0, 38, 1728, 1041, (0, 0))
TV_LEFT = Screen("TV", 1728, 0, 1920, 1080, (1728, 0))
TV_RIGHT = Screen("TV", 3648, 0, 1920, 1080, (3648, 0))
SCREENS = [LAPTOP, TV_RIGHT, TV_LEFT]       # listed out of order, as a plug order may


def _home(base: Path) -> Path:
    """A home under `base`."""
    base.mkdir(parents=True)
    return base


def on_disk(home: Path) -> dict:
    """The rows this Mac's store holds."""
    return machinestore.read(home, machinestore.DEVICES)[displays.KEY]


def put_rows(home: Path, rows: dict) -> None:
    machinestore.write(home, machinestore.DEVICES, {displays.KEY: rows})


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def opened(home, seed=None, **kw) -> DisplayList:
    store = DisplayList(home, seed=seed, **kw)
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
    (tmp_path / "home").mkdir()
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(1600, 900)
        r.store = opened(tmp_path / "home", seed={
            "Built-in": row(CONTROL), "TV #1": row("output.1", flip_x=True), "TV #2": row("output.1", flip_y=True)})
        r.root = tmp_path / "home"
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
        r.panel.go_page(PAGE_KEYS.index("output"))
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
    assert {f"output.{n}.{k}" for n in (1, 2, 3, 4) for k in ("picture", "flip_x", "flip_y", "dim", "cut_through")} == set(ids)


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


def test_names_survive_plug_order_and_twins_come_and_go_as_one_memory(tmp_path, monkeypatch):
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
    one = _home(tmp_path / "one")
    store = opened(one, seed={"TV": row("output.1")})
    pair = [TV_LEFT, TV_RIGHT]
    tag = placement.labels(pair)[0]
    assert tag == "TV #1"
    store.set(tag, flip_x=True)
    store.sync()
    assert list(store.rows) == ["TV"] and on_disk(one)["TV"]["flip_x"] is True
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
    mid_home = _home(tmp_path / "mid")
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(1600, 900)
        store = opened(mid_home, seed={"Built-in": row(CONTROL), "TV": row("output.1")})
        slots = r.panel.outputs
        slots[0].win, slots[0].display, slots[0].output = "w1", "TV", r.panel.output
        slots[0].also = []
        scr = [LAPTOP, TV_LEFT]
        run = Running(store, lambda: scr, slots, displays.opened_of(slots, displays.Opening("Built-in", 0)))
        r.panel.displays = run
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        r.panel.go_page(PAGE_KEYS.index("output"))
        d.run(d.wait(3))
        assert run.opened == {"TV": "output.1", "Built-in": CONTROL}
        scr.append(TV_RIGHT)                # the second plugged in: "TV" is "TV #1" now
        assert placement.labels(scr) == ["Built-in", "TV #1", "TV #2"]
        d.run(d.wait(2))
        assert run.window_on("TV #1") == (slots[0], None) and run.opened_on("TV #1") == "output.1"
        d.run(d.click("display.1.flip_x"), d.park(), d.wait(2))
        assert slots[0].switches.flip_x is True, "the tick reaches it"
        store.sync()
        assert on_disk(mid_home)["TV"]["flip_x"] is True and "TV #1" not in on_disk(mid_home)
        # unplugged again: one row, one window
        scr.pop()
        d.run(d.wait(2))
        assert run.window_on("TV") == (slots[0], None)


def test_a_row_under_an_old_label_is_put_right_once(tmp_path):
    one = _home(tmp_path / "one")
    put_rows(one, {"TV #1": row("output.1", at=5.0)})
    store = opened(one)
    assert list(store.rows) == ["TV"]
    store.set("TV", flip_x=True)
    store.sync()
    assert list(on_disk(one)) == ["TV"]


# ---- this Mac's store


def test_an_edit_beats_the_row_it_replaces_whatever_the_clock(tmp_path):
    one = _home(tmp_path / "one")
    put_rows(one, {"TV": row("output.1", at=9e9)})
    store = opened(one, wall=Clock(5.0))
    store.set("TV", target="output.2")
    store.sync()
    assert on_disk(one)["TV"]["target"] == "output.2"


def test_a_change_is_written_off_the_frame_once_it_has_stood(tmp_path):
    one = _home(tmp_path / "one")
    clock = Clock(10.0)
    store = DisplayList(one, seed={"TV": row("output.1")}, clock=clock)
    store.set("TV", target="output.2")
    store.look()
    assert displays.stored(one) is None, "nothing written on the frame"
    clock.t += metastore.SAVE_S + 1
    store.look()
    store.sync()
    assert on_disk(one)["TV"]["target"] == "output.2"
    assert [p.name for p in one.iterdir()] == [machinestore.FILE]


def test_a_quit_writes_what_waits_and_says_when_it_cannot(tmp_path, monkeypatch, capsys):
    one = _home(tmp_path / "quit")
    store = opened(one, seed={"TV": row("output.1")})
    store.set("TV", target="output.2")
    store.set("TV", flip_x=True)
    store.close()
    saved = on_disk(one)["TV"]
    assert saved["target"] == "output.2" and saved["flip_x"] is True, "the newest, at the quit"
    again = opened(one)
    assert displays.read_row(again.current["TV"])["flip_x"] is True

    full = _home(tmp_path / "full")
    notes = []
    store = opened(full, notes=notes)

    def refused(*_a, **_k):
        raise machinestore.StoreError("disk full")

    monkeypatch.setattr(machinestore, "write", refused)
    store._saver._write = refused
    store.set("TV", target="output.2")
    store.close()
    assert any("a row just chosen is lost" in n for n in notes)
    assert "disk full" in capsys.readouterr().err and "disk full" in store.said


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
    one = _home(tmp_path / "first")
    opened(one, seed={"TV": row("output.1")})
    assert on_disk(one) == {"TV": row("output.1")}
    notes = []
    opened(one, seed={"TV": row("output.2"), "New": row("output.3")}, config_says=["monitor"], notes=notes)
    assert on_disk(one) == {"TV": row("output.1")}, "the seed is spent"
    assert any("config.toml's monitor isn't read" in n for n in notes)

    a, b = Screen("A", 0, 0, 1920, 1080, (0, 0)), Screen("B", 1920, 0, 1920, 1080, (1920, 0))
    home = _home(tmp_path / "home")
    store = DisplayList.open(_cfg(monitor=-1), home, [a, b])
    store.close()
    store = DisplayList.open(_cfg(monitor=-1), home, [b, a])
    assert set(store.rows) == {"A"} and list(wanted(store.current, [b, a]).renders[1]) == [
        displays.Opening("A", 1)]

    # a launch that saw no displays spends nothing
    home = _home(tmp_path / "none")
    store = DisplayList.open(_cfg(monitor=0), home, [])
    store.close()
    assert displays.stored(home) is None
    store = DisplayList.open(_cfg(monitor=0), home, [LAPTOP])
    store.sync()
    assert on_disk(home) == {"Built-in": row("output.1")}


def test_a_window_with_no_say_adds_no_display_where_its_target_has_one():
    store = DisplayList(None, seed={"Built-in": row("output.1"), "TV": row("output.1")},
                        no_say={"TV"})
    assert set(store.rows) == {"Built-in"}, "output 1 has a row: nothing added"
    store = DisplayList(None, seed={"Built-in": row(CONTROL), "TV": row("output.1")},
                        no_say={"TV"})
    assert set(store.rows) == {"Built-in", "TV"}


def test_a_config_that_did_not_read_seeds_nothing_and_runs_on_a_default(tmp_path):
    one = _home(tmp_path / "held")
    held = opened(one, seed={"TV": row("output.1")}, hold_seed=True)
    assert displays.stored(one) is None, "a default nobody chose isn't written"
    assert held.current == {"TV": row("output.1")} and "didn't read" in held.said
    # a display chosen meanwhile is kept
    held.set("DELL", target="output.2")
    held.sync()
    assert list(on_disk(one)) == ["DELL"]

    # a choice under a held seed keeps the default's other rows
    store = DisplayList(None, seed={"Built-in": row("output.1"), "B": row("")}, hold_seed=True)
    store.set("B", flip_x=True)
    assert wanted(store.current, [LAPTOP]).renders[1][0].display == "Built-in"
    assert read_flip(store, "B")

    # rows this Mac holds replace the default
    real = _home(tmp_path / "real")
    put_rows(real, {"TV": row("output.2", at=5.0)})
    store = opened(real, seed={"Built-in": row("output.1")}, hold_seed=True)
    assert set(store.current) == {"TV"}, "a default nobody chose gives way"


# ---- --laptop


def test_laptop_opens_one_plain_window_and_leaves_the_rows_alone(monkeypatch):
    g = _Fake()
    monkeypatch.setattr(app, "glfw", g)
    cfg = _cfg(monitor=1, fullscreen=True, screens=[{**config.SCREEN, "monitor": 1}, {**config.SCREEN}])
    config.laptop(cfg)
    slots, _ = app._windows(False, cfg, None, "root")
    assert len(slots) == 1 and slots[0].opened and slots[0].monitor == -1 and not slots[0].fullscreen
    assert "neither read nor written" in cfg["notes"][-1]
