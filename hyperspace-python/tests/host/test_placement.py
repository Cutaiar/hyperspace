"""Where each window opens, how screens are named, the places this Mac keeps, and GRAPH's first zoom.

Fake screens throughout, no window system. The laptop is the primary screen; the projector sits to
its right.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from support.app_boundary import _boom, _PlaceGlfw, _TwinGlfw

from host._4 import (
    DISPLAY_LAPTOP,
    DISPLAY_TV_LEFT,
    LAPTOP_MON,
    MSTAR_LEFT,
    MSTAR_RIGHT,
    _cfg,
    _Fake,
    _launch,
    _open,
    _open_twins,
    _OutGlfw,
    _screens_cfg,
)
from hyperspace import app, config, displays, machinestore, placement
from hyperspace.displays import CONTROL, row, wanted
from hyperspace.placement import MARGIN, Screen, place

RENDER = (1280, 820)
CONTROL_WIN = (960, 900)
LAPTOP = Screen("Built-in Retina Display", 0, 38, 1728, 1041)
PROJECTOR = Screen("DELL U2720Q", 1728, 0, 1920, 1080)
BOTH = [LAPTOP, PROJECTOR]

# `TV_L` is left of `TV_R` on the desk, whatever order the window system lists them in.
TV_L = Screen("MStar", 1728, 0, 1920, 1080)
TV_R = Screen("MStar", 3648, 0, 1920, 1080)
TWINS = [LAPTOP, TV_L, TV_R]
PLUGGED_THE_OTHER_WAY = [LAPTOP, TV_R, TV_L]


def entry(x, y, w, h, screen=""):
    return {"x": x, "y": y, "w": w, "h": h, "screen": screen}


def _backend(g):
    """The render window's rect, as overlay.GlfwBackend reads it."""

    class Backend:
        def window_rect(self, win):
            return (*g.pos[win], *g.size[win])

    return Backend()


# ---- where each window opens ----

def test_first_launch_opens_at_the_default_spots():
    x, y, w, _ = LAPTOP.x, LAPTOP.y, LAPTOP.w, LAPTOP.h
    assert place("render", RENDER, [LAPTOP], -1, None) == ((x + 16, y + 16, 1280, 820), "")
    assert place("control", CONTROL_WIN, [LAPTOP], -1, None) == (
        (max(x + w - 960 - 16, x + 16), y + 16, 960, 900), "")
    # a screen narrower than the control window: it starts at the margin
    small = Screen("small", 0, 25, 900, 1000)
    assert place("control", CONTROL_WIN, [small], -1, None)[0][:2] == (16, 41)
    # and an empty file is a first launch
    assert place("render", RENDER, [LAPTOP], -1, {}.get("render"))[0] == (16, 54, 1280, 820)


def test_a_remembered_rect_is_restored_and_clipped_to_its_screen():
    r, note = place("render", RENDER, BOTH, -1, entry(1900, 120, 1000, 700, PROJECTOR.name))
    assert r == (1900, 120, 1000, 700) and note == ""          # position and size
    c, note = place("control", CONTROL_WIN, BOTH, -1, entry(300, 90, 800, 850, LAPTOP.name))
    assert c == (300, 90, 800, 850) and note == ""

    r, _ = place("render", RENDER, BOTH, -1, entry(1800, 40, 5000, 3000, PROJECTOR.name))
    assert r == (1800, 40, PROJECTOR.w, PROJECTOR.h)
    # never under 320 x 240
    r, _ = place("render", RENDER, BOTH, -1, entry(1800, 40, 10, 10, PROJECTOR.name))
    assert r == (1800, 40, 320, 240)
    # the default size is not clipped, so a small screen's size is never what gets remembered
    tiny = Screen("tiny", 0, 0, 800, 600)
    assert placement.default_rect("render", RENDER, tiny) == (16, 16, 1280, 820)
    # but the control window's width is: two panes side by side are wider than a laptop
    assert placement.default_rect("control", (2372, 900), LAPTOP) == (16, 54, 1696, 900)
    assert placement.default_rect("control", (2372, 900), tiny) == (16, 16, 768, 900)
    # a huge rect that the clip would push off its screen is not used
    far = entry(PROJECTOR.x - 4000, 40, 5000, 900)
    r, note = place("render", RENDER, [PROJECTOR], -1, far)
    assert r == placement.default_rect("render", RENDER, PROJECTOR) and note


_MW, _MH = placement.MIN_VISIBLE


@pytest.mark.parametrize(("rect", "saved_on", "said"), [
    # two screens saved, one connected
    ((1900, 120, 1280, 820), PROJECTOR.name, (PROJECTOR.name, "not connected", LAPTOP.name)),
    # only a sliver at the right edge
    ((LAPTOP.x + LAPTOP.w - (_MW - 1), 100, 1280, 820), "", ("on no screen",)),
    # only a sliver at the bottom
    ((100, LAPTOP.y + LAPTOP.h - (_MH - 1), 1280, 820), "", ("on no screen",)),
    # a top edge above the work area
    ((100, LAPTOP.y - 40, 1280, 820), "", ("on no screen",)),
    ((-5000, -5000, 1280, 820), "", ("on no screen",)),
    # just enough showing is enough
    ((LAPTOP.x + LAPTOP.w - _MW, LAPTOP.y + LAPTOP.h - _MH, 1280, 820), "", None),
])
def test_a_rect_gone_or_off_screen_falls_back_with_a_note(rect, saved_on, said):
    default = placement.default_rect("render", RENDER, LAPTOP)
    r, note = place("render", RENDER, [LAPTOP], -1, entry(*rect, saved_on))
    if said is None:
        assert placement.usable(rect, [LAPTOP])
        assert (r, note) == (rect, "")
        return
    assert not placement.usable(rect, [LAPTOP])
    assert r == default
    assert all(s in note for s in said)


def test_a_config_screen_beats_the_remembered_one_and_keeps_a_rect_already_there():
    r, note = place("render", RENDER, BOTH, 1, entry(200, 100, 1000, 700, LAPTOP.name))
    assert r == (PROJECTOR.x + MARGIN, PROJECTOR.y + MARGIN, 1280, 820) and note == ""
    c, _ = place("control", CONTROL_WIN, BOTH, 1, entry(200, 100, 800, 850, LAPTOP.name))
    assert c == (PROJECTOR.x + PROJECTOR.w - 960 - MARGIN, PROJECTOR.y + MARGIN, 960, 900)
    # and with no file at all
    assert place("render", RENDER, BOTH, 1, None)[0][:2] == (PROJECTOR.x + 16, 16)
    # a remembered rect on the configured screen is kept
    r, note = place("render", RENDER, BOTH, 1, entry(1900, 120, 1000, 700, PROJECTOR.name))
    assert r == (1900, 120, 1000, 700) and note == ""


@pytest.mark.parametrize(("monitor", "said"), [
    ("left", "monitor = 'left' matches no screen"),           # a name no screen has
    (7, "monitor = 7, but 2 screens are connected (0–1)"),    # a screen that is not there
    (None, "monitor = None is not a screen index"),
])
def test_a_config_screen_that_cannot_be_used_falls_back_with_a_note(
        monkeypatch, tmp_path, capsys, monitor, said):
    # place() treats an unusable key as -1: the last position if there is one, else the primary
    r, note = place("render", RENDER, BOTH, 2, entry(1900, 120, 1000, 700, PROJECTOR.name))
    assert r == (1900, 120, 1000, 700)
    assert note == ("config: [output] monitor = 2, but 2 screens are connected (0–1) — "
                    "using the last position")
    c, note = place("control", CONTROL_WIN, [LAPTOP], 1, None)
    assert c == placement.default_rect("control", CONTROL_WIN, LAPTOP)
    assert "control_monitor = 1" in note and "1 screen is connected (0)" in note
    # a key that is not a number at all is the same case, said
    r, note = place("render", RENDER, BOTH, "projector", None)
    assert r == placement.default_rect("render", RENDER, LAPTOP) and "not a screen index" in note
    for odd in (float("nan"), float("inf"), None, [1]):
        assert "not a screen index" in place("render", RENDER, BOTH, odd, None)[1]
    # what int() reads is read the same way app._make_output reads it
    for one in (1.0, "1", True):
        assert place("render", RENDER, BOTH, one, None) == (
            placement.default_rect("render", RENDER, PROJECTOR), "")
    # below -1 is -1
    assert place("render", RENDER, BOTH, -7, None) == (
        placement.default_rect("render", RENDER, LAPTOP), "")

    # through _windows: -1 for both windows' keys, and each said once
    from hyperspace.params import Registry

    cfg = {"output": {"monitor": monitor, "control_monitor": monitor, "fullscreen": True}}
    g, render, _ = _open(monkeypatch, cfg, tmp_path)
    assert g.pos[render] == (16, 54)                           # the primary's default spot
    assert cfg["output"]["monitor"] == cfg["output"]["control_monitor"] == -1
    notes = cfg["notes"]
    assert len(notes) == 2 and said in notes[0] and f"control_{said}" in notes[1]
    out = app._make_output(render, Registry(), cfg)            # raised ValueError on "left"
    assert out.monitor == -1 and out.fullscreen is True
    assert cfg["notes"] == notes                               # nothing said twice
    # a cfg that never went through `_windows` or `config.load` does not raise either
    out = app._make_output(render, Registry(), {"output": {"monitor": monitor}})
    assert out.monitor == (7 if monitor == 7 else -1)
    # and what was good stays: an index a screen has, and -1
    for good in (1, 0, -1):
        cfg = {"output": {"monitor": good, "control_monitor": good}}
        g, render, _ = _open(monkeypatch, cfg, tmp_path)
        assert cfg == {"output": {"monitor": good, "control_monitor": good}}
        assert app._make_output(render, Registry(), cfg).monitor == good


def test_the_windows_open_where_placement_says_and_a_placement_failure_opens_defaults(
        monkeypatch, tmp_path, capsys):
    place = placement.place
    # first launch: no file, default config
    cfg = {"output": dict(config.DEFAULTS["output"])}
    g, render, ctrl = _open(monkeypatch, cfg, tmp_path)
    assert (g.size[render], g.pos[render]) == (app.RENDER_SIZE, (16, 54))
    # the control window, wider than the laptop, opens as wide as it (less the margins)
    assert (g.size[ctrl], g.pos[ctrl]) == ((1728 - 32, app.CONTROL_SIZE[1]), (16, 54))
    assert "notes" not in cfg and not (tmp_path / machinestore.FILE).exists()   # a launch only reads

    # remembered: created at the remembered size, put at the remembered spot
    placement.save(tmp_path, (300, 90, 800, 850), [(1900, 120, 1000, 700)],
                   placement.screens(g))
    g, render, ctrl = _open(monkeypatch, cfg, tmp_path)
    assert (g.size[render], g.pos[render]) == ((1000, 700), (1900, 120))
    assert (g.size[ctrl], g.pos[ctrl]) == ((800, 850), (300, 90))

    # the config's screens win: the control window on control_monitor, the
    # render window (remembered on the projector) on monitor 0
    cfg = {"output": {"monitor": 0, "control_monitor": 1}}
    g, render, ctrl = _open(monkeypatch, cfg, tmp_path)
    assert (g.size[render], g.pos[render]) == (app.RENDER_SIZE, (16, 54))
    assert (g.size[ctrl], g.pos[ctrl]) == ((1920 - 32, app.CONTROL_SIZE[1]), (1728 + 16, 16))
    assert "notes" not in cfg

    # the projector unplugged, and a config index with no screen: default
    # spots on the primary, said on stderr and in cfg["notes"]
    cfg = {"output": {"monitor": -1, "control_monitor": 1}, "notes": ["an earlier note"]}
    capsys.readouterr()
    g, render, ctrl = _open(monkeypatch, cfg, tmp_path, {"Built-in": (0, 38, 1728, 1041)})
    assert (g.size[render], g.pos[render]) == (app.RENDER_SIZE, (16, 54))
    assert (g.size[ctrl], g.pos[ctrl]) == ((800, 850), (300, 90))     # -1 after the note
    assert cfg["notes"][0] == "an earlier note" and len(cfg["notes"]) == 3
    assert '"Projector", which is not connected' in cfg["notes"][1]
    assert "control_monitor = 1, but 1 screen is connected" in cfg["notes"][2]
    err = capsys.readouterr().err
    assert all(n in err for n in cfg["notes"][1:])

    # no screens at all: default sizes, no position set
    g, render, ctrl = _open(monkeypatch, cfg, tmp_path, {})
    assert (g.size[render], g.size[ctrl]) == (app.RENDER_SIZE, app.CONTROL_SIZE) and g.pos == {}

    # placement raising on something nobody foresaw: default spots and a note, never a dead launch
    cfg = {"output": {}}
    monkeypatch.setattr(placement, "place", _boom)
    g, render, ctrl = _open(monkeypatch, cfg, tmp_path)
    assert (g.pos[render], g.pos[ctrl]) == ((16, 54), (16, 54))
    assert len(cfg["notes"]) == 1 and cfg["notes"][0].startswith("placement: ")
    # and a later output whose screen is not connected stays closed then too, while one on a
    # connected screen opens
    cfg = {"output": {"screens": [{}, {"monitor": 5}, {"monitor": 1}]}}
    g = _PlaceGlfw()
    monkeypatch.setattr(app, "glfw", g)
    slots, _ = app._windows(False, cfg, tmp_path)
    assert [s.opened for s in slots] == [True, False, True]
    assert slots[1].missing == "screen 5 is not connected"
    monkeypatch.setattr(placement, "place", place)

    # and with no home given nothing is read: the old one-argument call
    g = _PlaceGlfw()
    monkeypatch.setattr(app, "glfw", g)
    slots, ctrl = app._windows(False)
    render = slots[0].win
    assert (g.pos[render], g.pos[ctrl]) == ((16, 54), (16, 54))


class _Glfw:
    def __init__(self, mons):
        self.mons = mons

    def get_monitors(self):
        return list(self.mons)

    def get_monitor_workarea(self, m):
        return self.mons[m]

    def get_monitor_pos(self, m):
        return self.mons[m][:2]

    def get_monitor_name(self, m):
        return m.encode()              # pyGLFW hands back bytes


def test_screens_reads_the_work_areas_in_monitor_order():
    g = _Glfw({"Built-in": (0, 38, 1728, 1041), "DELL": (1728, 0, 1920, 1080)})
    assert placement.screens(g) == [Screen("Built-in", 0, 38, 1728, 1041, (0, 38)),
                                    Screen("DELL", 1728, 0, 1920, 1080, (1728, 0))]
    assert placement.screens(_Glfw({})) == []
    assert placement.screens(object()) == []                   # a window system that will not say
    # with no screens there is nothing to place on: the size comes back, no note
    assert place("render", RENDER, [], 1, entry(1, 2, 3, 4)) == ((16, 16, 1280, 820), "")


def test_a_control_window_seeded_onto_a_renders_display_stays_there(monkeypatch):
    laptop, tv_left = DISPLAY_LAPTOP, DISPLAY_TV_LEFT
    rows_ = displays.seed_rows(_cfg(monitor=1, control_monitor=1), [laptop, tv_left], {}, [])
    assert rows_ == {"TV": row("output.1", floats_control=True)}
    g, _slots, ctrl, cfg, want = _launch(
        monkeypatch, {"Projector": row("output.1", floats_control=True)})
    assert want.control is None and want.floats.display == "Projector"
    assert g.pos[ctrl][0] >= 1728 and cfg["output"]["control_monitor"] == 1
    # a row that has it wins, and with neither it's where it was
    assert wanted({"Built-in": row(CONTROL), "TV": row("output.1", floats_control=True)},
                  [laptop, tv_left]).control.index == 0
    assert displays.seed_rows(_cfg(), [laptop], {}, []) == {"Built-in": row("output.1")}


# ---- screens by name ----

def test_a_name_is_exact_and_whole():
    long = [LAPTOP, Screen("TV Samsung", 1728, 0, 1920, 1080)]
    assert placement.match("TV", long) == -1
    assert placement.match("TV Samsung", long) == 1
    assert placement.match("Samsung", long) == -1
    assert placement.match("tv samsung", long) == -1            # case and all
    assert placement.match("  TV Samsung ", long) == 1          # the file's spaces are not the name
    assert placement.match("TV Samsung #1", long) == 1
    assert placement.match("TV Samsung #2", long) == -1


@pytest.mark.parametrize(("mons", "first", "second"), [
    ((LAPTOP_MON, MSTAR_LEFT, MSTAR_RIGHT), 1, 2),
    ((LAPTOP_MON, MSTAR_RIGHT, MSTAR_LEFT), 2, 1),
])
def test_twins_are_numbered_across_the_desk_by_their_frames(monkeypatch, tmp_path, mons, first,
                                                            second):
    assert placement.match("MStar #1", TWINS) == 1
    assert placement.match("MStar #2", TWINS) == 2
    assert placement.match("MStar #3", TWINS) == -1
    assert placement.match("MStar #0", TWINS) == -1

    # the replug: the window system lists the twins the other way round, so an index would swap
    # the outputs. The ordinal does not.
    for want, screen in (("MStar #1", TV_L), ("MStar #2", TV_R)):
        assert PLUGGED_THE_OTHER_WAY[placement.match(want, PLUGGED_THE_OTHER_WAY)] == screen
        assert TWINS[placement.match(want, TWINS)] == screen
    # top to bottom when one stands over the other
    stacked = [Screen("TV", 0, 1080, 800, 600), Screen("TV", 0, 0, 800, 600)]
    assert placement.match("TV #1", stacked) == 1

    # a Dock on the left moves the upper one's work area right of the lower one's: the ordinal
    # goes by the monitor's frame
    upper = Screen("TV", 70, 25, 1850, 1055, (0, 0))
    lower = Screen("TV", 0, 1080, 1920, 1080, (0, 1080))
    for scr, want_first in (([upper, lower], 0), ([lower, upper], 1)):
        assert placement.match("TV #1", scr) == want_first

    # through _windows: named outputs land on their own screens however the window system lists
    # them. Output.monitor and Slot.monitor are the index the name found on this launch.
    from hyperspace.params import Registry

    cfg = {"output": {**config.DEFAULTS["output"], "control_monitor": "Built-in",
                      "screens": [{**config.SCREEN, "monitor": "MStar #1"},
                                  {**config.SCREEN, "monitor": "MStar #2"}]}}
    cfg["output"]["monitor"] = "MStar #1"
    g, (slots, ctrl) = _open_twins(monkeypatch, cfg, tmp_path, *mons)
    assert g.pos[slots[0].win] == (1728 + 16, 16)
    assert g.pos[slots[1].win] == (3648 + 16, 16)
    assert g.pos[ctrl][0] < 1728                               # on the laptop
    assert [s.monitor for s in slots] == [first, second]
    assert cfg["output"]["monitor"] == first and cfg["output"]["control_monitor"] == 0
    assert app._make_output(slots[0].win, Registry(), cfg).monitor == first
    assert app._later_output(slots[1]).monitor == second
    assert "notes" not in cfg


def test_a_macs_own_numbers_do_not_count():
    left, right = Screen("DELL (2)", 0, 0, 800, 600), Screen("DELL (1)", 800, 0, 800, 600)
    scr = [right, left]
    assert placement.labels(scr) == ["DELL #2", "DELL #1"]
    assert placement.match("DELL #1", scr) == 1 and placement.match("DELL #2", scr) == 0
    # an exact name asked for is that name, and it says what it risks
    i, said = placement.resolve("DELL (1)", scr)
    assert i == 0 and "plug order" in said and "'DELL #2'" in said
    # the bare family is two screens, as twins of one name are
    i, said = placement.resolve("DELL", scr)
    assert i == 1 and "is 2 screens (DELL #1, DELL #2)" in said
    # a lone "(n)" keeps its name, and a year in brackets is no such number
    lone = [Screen("TV (1)", 0, 0, 800, 600), Screen("Model (2023)", 800, 0, 800, 600)]
    assert placement.labels(lone) == ["TV (1)", "Model (2023)"]
    assert placement.resolve("TV (1)", lone) == (0, "")
    assert placement.match("Model", lone) == -1
    # a real "Foo" beside a real "Foo (2)": each exact name is its own, unsaid
    both = [Screen("Foo (2)", 0, 0, 800, 600), Screen("Foo", 800, 0, 800, 600)]
    assert placement.resolve("Foo", both) == (1, "")


def test_a_lone_twin_or_ambiguous_bare_name_is_used_with_a_note():
    # the partial replug: the left twin is out, and "MStar #1" on the one left can't know it is
    # the right one. It uses that screen and says so; "MStar #2" says how many there are.
    alone = [LAPTOP, TV_R]
    i, said = placement.resolve("MStar #1", alone)
    assert i == 1 and "only one is connected" in said and "'MStar'" in said
    assert placement.resolve("MStar #1", alone) == (i, said)
    i, said = placement.resolve("MStar #2", alone)
    assert i == -1 and "asks for number 2 of 'MStar', and 1 connected" in said
    assert "Built-in Retina Display, MStar" in said
    # with both there, nothing to say; and the bare name of a lone screen is sure
    assert placement.resolve("MStar #1", TWINS) == (1, "")
    assert placement.resolve("MStar", alone) == (1, "")

    # a bare name on two screens is never quietly the first: the note gives the words that pick
    out = {"monitor": "MStar"}
    assert placement.settle(out, TWINS) == [
        ("config: [output] monitor = 'MStar' is 2 screens (MStar #1, MStar #2) — "
         "using the first; say which to be sure")]
    assert out["monitor"] == 1


def test_an_ordinal_past_the_family_falls_through_to_a_screen_really_called_that():
    # every screen has a word: `labels` needs "TV #2" for the second twin, and the screen really
    # called that is "TV #2 #1"
    odd = [Screen("TV", 0, 0, 800, 600), Screen("TV", 800, 0, 800, 600),
           Screen("TV #2", 1600, 0, 800, 600)]
    assert placement.match("TV #2", odd) == 1
    assert placement.match("TV #2 #1", odd) == 2
    # with no second twin, the name is found as written
    assert placement.match("TV #2", [odd[0], odd[2]]) == 1


def test_a_hostile_ordinal_never_raises():
    for odd in ("MStar #" + "9" * 5000, "MStar #٣", "MStar #-1", "MStar #", "#2", "#"):
        assert placement.match(odd, TWINS) == -1
        assert placement.resolve(odd, TWINS)[0] == -1


def test_every_label_finds_its_own_screen():
    a, b, c = (0, 0, 800, 600), (800, 0, 800, 600), (1600, 0, 800, 600)
    for scr in (BOTH, TWINS, PLUGGED_THE_OTHER_WAY, [LAPTOP, TV_R],
                [Screen("TV", *a), Screen("TV", *b), Screen("TV #2", *c)],
                [Screen("TV #2", *a), Screen("TV", *b), Screen("TV", *c)],
                [Screen("TV #1", *a), Screen("TV", *b)],
                [Screen("TV #2", *a), Screen("TV #2 #1", *b), Screen("TV", *c)],
                [Screen("TV", *a), Screen("TV", *b), Screen("TV #2", *c),
                 Screen("TV #2 #1", 2400, 0, 800, 600)],
                [Screen("DELL (1)", *a), Screen("DELL (2)", *b), Screen("DELL", *c)],
                [Screen("DELL (1)", *a), Screen("DELL #1", *b)]):
        for i, label in enumerate(placement.labels(scr)):
            assert placement.match(label, scr) == i, (scr, label)
    assert placement.labels(TWINS) == [LAPTOP.name, "MStar #1", "MStar #2"]
    assert placement.labels(PLUGGED_THE_OTHER_WAY) == [LAPTOP.name, "MStar #2", "MStar #1"]


def test_settle_turns_names_into_indices_once_and_places_there(monkeypatch, tmp_path):
    out = {"monitor": "MStar #2", "control_monitor": 0}
    assert placement.settle(out, TWINS) == [] and out == {"monitor": 2, "control_monitor": 0}
    assert placement.settle(out, TWINS) == [] and out == {"monitor": 2, "control_monitor": 0}
    out = {"monitor": "nothing"}
    assert placement.settle(out, TWINS) == [
        ("config: [output] monitor = 'nothing' matches no screen (connected: "
         "Built-in Retina Display, MStar #1, MStar #2) — using the last position")]
    assert out == {"monitor": -1}
    assert placement.settle({}, TWINS) == []

    # a settled name places the window on that screen
    out = {"monitor": "MStar #2"}
    placement.settle(out, TWINS)
    assert place("control", CONTROL_WIN, TWINS, out["monitor"], None) == (
        placement.default_rect("control", CONTROL_WIN, TV_R), "")
    # the configured screen against the remembered one, as an index does
    kept = entry(TV_R.x + 40, 60, 1000, 700, "MStar")
    assert place("render", RENDER, TWINS, 2, kept)[0] == (TV_R.x + 40, 60, 1000, 700)
    assert place("render", RENDER, TWINS, 1, kept)[0] == placement.default_rect(
        "render", RENDER, TV_L)

    # `_slots` leaves output 1 to `settle`, which reads `[output] monitor`: `config.load` copies
    # the list's first entry there, so a name given only in `[[output.screens]]` reaches it
    p = tmp_path / "config.toml"
    p.write_text('[[output.screens]]\nmonitor = "MStar #2"\n')
    cfg = config.read_toml(p)
    g, (slots, _) = _open_twins(monkeypatch, cfg, tmp_path, LAPTOP_MON, MSTAR_RIGHT, MSTAR_LEFT)
    assert g.pos[slots[0].win] == (3648 + 16, 16) and slots[0].monitor == 1
    assert "notes" not in cfg
    # a name no screen has: -1, as output 1 always opens, and said once
    p.write_text('[[output.screens]]\nmonitor = "nothing"\n')
    cfg = config.read_toml(p)
    g, (slots, _) = _open_twins(monkeypatch, cfg, tmp_path, LAPTOP_MON, MSTAR_LEFT)
    assert slots[0].opened and slots[0].monitor == -1
    assert cfg["notes"] == [("config: [output] monitor = 'nothing' matches no screen "
                             "(connected: Built-in, MStar) — using the last position")]


# ---- the places this Mac keeps ----

def _kept(home, windows) -> None:
    """The machine store with `windows` as the windows' namespace."""
    (home / machinestore.FILE).write_text(json.dumps(
        {"schema": machinestore.SCHEMA, machinestore.WINDOWS: windows}))


def test_the_windows_places_round_trip_atomically_by_display_label(tmp_path):
    placement.save(tmp_path, (300, 90, 960, 900), [(1900, 120, 1280, 820)], BOTH)
    doc = json.loads((tmp_path / machinestore.FILE).read_text())[machinestore.WINDOWS]
    assert doc == {
        "control": {"x": 300, "y": 90, "w": 960, "h": 900, "screen": LAPTOP.name},
        "render": [{"x": 1900, "y": 120, "w": 1280, "h": 820, "screen": PROJECTOR.name}],
    }
    assert isinstance(doc["render"], list) and len(doc["render"]) == 1
    assert placement.load(tmp_path) == doc
    assert not list(tmp_path.glob("*.tmp"))                    # atomic: nothing left behind
    # and what was saved is what opens
    assert place("control", CONTROL_WIN, BOTH, -1, doc["control"]) == ((300, 90, 960, 900), "")
    assert place("render", RENDER, BOTH, -1, doc["render"][0]) == ((1900, 120, 1280, 820), "")
    # a second output is a second entry
    placement.save(tmp_path, None, [(1900, 120, 1280, 820), (10, 60, 640, 480)], BOTH)
    doc = placement.load(tmp_path)
    assert [e["screen"] for e in doc["render"]] == [PROJECTOR.name, LAPTOP.name]


def test_a_window_not_saved_keeps_its_old_entry(tmp_path):
    placement.save(tmp_path, (300, 90, 960, 900), [(1900, 120, 1280, 820)], BOTH)
    placement.save(tmp_path, None, [(50, 60, 1280, 820)], BOTH)
    doc = placement.load(tmp_path)
    assert doc["control"]["x"] == 300 and doc["render"][0]["x"] == 50
    placement.save(tmp_path, (310, 90, 960, 900), [None], BOTH)
    doc = placement.load(tmp_path)
    assert doc["control"]["x"] == 310 and doc["render"][0]["x"] == 50
    # so does a rect no launch would restore: the OS's own fullscreen (the
    # content area above the work area), or a window off every screen
    placement.save(tmp_path, (0, 0, 1728, 1117), [(9000, 9000, 1280, 820)], BOTH)
    assert placement.load(tmp_path) == doc
    # nothing before it to keep: the slot is empty, and an empty slot is a first launch
    other = tmp_path / "other"
    other.mkdir()
    placement.save(other, None, [None], BOTH)
    doc = placement.load(other)
    assert doc["control"] is None and doc["render"] == [None]
    assert place("render", RENDER, BOTH, -1, doc["render"][0]) == (
        placement.default_rect("render", RENDER, LAPTOP), "")


@pytest.mark.parametrize(("kind", "bad"), [
    ("file", "not json {"),
    ("file", "[1, 2, 3]"),
    ("file", '"windows"'),
    ("file", json.dumps({"schema": "hyperspace.machine/2",
                         "windows": {"render": [entry(100, 100, 800, 600)]}})),
    ("file", json.dumps({"windows": {"render": [entry(100, 100, 800, 600)]}})),    # no schema
    ("file", json.dumps({"schema": machinestore.SCHEMA, "windows": [1]})),         # no object
    ("file", json.dumps({"schema": machinestore.SCHEMA,
                         "windows": {"render": entry(100, 100, 800, 600)}})),      # not a list
    *[("entry", bad) for bad in (
        "left", 7, [1, 2, 3, 4], {}, {"x": 1, "y": 2},
        entry("100", 100, 800, 600), entry(True, 100, 800, 600),
        entry(100, 100, 0, 600), entry(100, 100, 800, -600),
        entry(float("nan"), 100, 800, 600), entry(float("inf"), 100, 800, 600),
        entry(10 ** 30, 100, 800, 600), entry(100, 10 ** 400, 800, 600))],
], ids=lambda v: v if isinstance(v, str) and v in ("file", "entry") else None)
def test_bad_kept_places_cost_only_their_bad_entries(tmp_path, kind, bad):
    if kind == "file":
        (tmp_path / machinestore.FILE).write_text(bad)
        assert placement.load(tmp_path) == {}
        return
    # wrong types inside a well-formed file: that window opens at its default spot (with a
    # note), the other still where it was
    assert placement.load(tmp_path) == {}                      # no file at all
    default = placement.default_rect("render", RENDER, LAPTOP)
    _kept(tmp_path, {"control": entry(300, 90, 960, 900), "render": [bad]})
    doc = placement.load(tmp_path)
    r, note = place("render", RENDER, [LAPTOP], -1, doc["render"][0])
    assert r == default and "not a rect" in note, bad
    assert place("control", CONTROL_WIN, [LAPTOP], -1, doc["control"])[0] == (300, 90, 960, 900)


def test_an_unwritable_home_costs_only_the_memory(tmp_path, capsys):
    gone = tmp_path / "no-such-folder"
    placement.save(gone, (300, 90, 960, 900), [(1900, 120, 1280, 820)], BOTH)   # no raise
    assert not gone.exists()                                   # and no folder made
    assert "windows: machine.json not written" in capsys.readouterr().err
    # a home whose store cannot be replaced (it is a folder): the same
    (tmp_path / machinestore.FILE).mkdir()
    placement.save(tmp_path, (300, 90, 960, 900), [(1900, 120, 1280, 820)], BOTH)
    assert (tmp_path / machinestore.FILE).is_dir() and not list(tmp_path.glob("*.tmp"))
    assert placement.load(tmp_path) == {}


def test_the_exits_save_each_windowed_rect_by_its_display(monkeypatch, tmp_path):
    import inspect

    from hyperspace import library
    from hyperspace.overlay import Output

    # the windowed rects, by quit and by restart
    home = tmp_path / "windowed"
    home.mkdir()
    g, render, ctrl = _open(monkeypatch, {}, home)
    out = Output(render, _backend(g))
    g.pos[render], g.size[render] = (1900, 120), (1000, 700)   # dragged to the projector
    g.pos[ctrl] = (300, 90)

    # quit: main's helper writes both windows' rects
    app._save_windows(home, render, ctrl, out)
    doc = placement.load(home)
    assert doc["control"] == {"x": 300, "y": 90, "w": 1728 - 32, "h": 900, "screen": "Built-in"}
    assert doc["render"] == [{"x": 1900, "y": 120, "w": 1000, "h": 700, "screen": "Projector"}]

    # fullscreen at the exit: the windowed rect, never the cover of the screen
    out._applied["mode"], out._saved_rect = "fullscreen", (1900, 120, 1000, 700)
    g.pos[render], g.size[render] = (1728, 0), (1920, 1080)
    g.pos[ctrl] = (340, 90)
    app._save_windows(home, render, ctrl, out)
    doc = placement.load(home)
    assert doc["render"][0]["w"] == 1000 and doc["render"][0]["x"] == 1900
    assert doc["control"]["x"] == 340

    # a minimised window keeps its old entry
    g.iconified = {ctrl, render}
    g.pos[ctrl] = (-32000, -32000)
    app._save_windows(home, render, ctrl, out)
    assert placement.load(home) == doc

    # restart: saved before the windows go, and a save that raises stops nothing
    log: list[str] = []
    g.make_context_current = lambda w: None
    g.terminate = lambda: log.append("terminate")
    monkeypatch.setattr(app.os, "execv", lambda *a: log.append("execv"))
    audio = SimpleNamespace(stop=lambda: log.append("audio"))
    impl = SimpleNamespace(shutdown=lambda: log.append("shutdown"))
    g.iconified = set()
    g.pos[ctrl] = (360, 90)

    def save():
        log.append("save")
        app._save_windows(home, render, ctrl, out)

    app._restart(audio, (), impl, ctrl, save=save)
    assert log == ["save", "audio", "shutdown", "terminate", "execv"]
    assert placement.load(home)["control"]["x"] == 360
    log.clear()
    app._restart(audio, (), impl, ctrl, save=_boom)
    assert log == ["audio", "shutdown", "terminate", "execv"]
    app._restart(audio, (), impl, ctrl)                       # and none given is none
    # an unwritable home costs only the memory
    app._save_windows(home / "gone", render, ctrl, out)

    # both exits are wired in main: the restart is handed the same save, and the home is the one
    # config.load uses (library.home(): $HYPERSPACE_HOME)
    src = inspect.getsource(app.main)
    assert "save=save_windows" in src and "home = library_home()" in src
    assert app.library_home is library.home

    # one rect per output, in the config's order; an output not opened this run (or minimised)
    # keeps its old entry, and an old one-entry file still loads for a two-output environment
    home = tmp_path / "per_output"
    home.mkdir()
    g = _OutGlfw()
    monkeypatch.setattr(app, "glfw", g)
    placement.save(home, (300, 90, 960, 900), [(40, 60, 800, 500)], placement.screens(g))
    slots, ctrl = app._windows(False, _screens_cfg({}, {"monitor": 1}, {"monitor": 7}), home)
    assert g.pos[slots[0].win] == (40, 60) and g.size[slots[0].win] == (800, 500)
    assert g.pos[slots[1].win] == (1728 + 16, 16)          # no entry for it yet: its default spot

    outs = [Output(s.win, _backend(g)) if s.opened else None for s in slots]
    g.pos[slots[1].win] = (2000, 100)
    app._save_windows(home, slots[0].win, ctrl, outs[0], outs[1:])
    doc = placement.load(home)
    assert [r and r["x"] for r in doc["render"]] == [40, 2000, None]     # 3: never opened
    assert doc["render"][1]["screen"] == "Projector"
    # a third entry from an earlier run survives a run that did not open it
    placement.save(home, None, [None, None, (3000, 100, 640, 400)], placement.screens(g))
    app._save_windows(home, slots[0].win, ctrl, outs[0], outs[1:])
    assert [r and r["x"] for r in placement.load(home)["render"]] == [40, 2000, 3000]
    # minimised: its old entry
    g.iconified = {slots[1].win}
    g.pos[slots[1].win] = (-32000, -32000)
    app._save_windows(home, slots[0].win, ctrl, outs[0], outs[1:])
    assert placement.load(home)["render"][1]["x"] == 2000

    # every window's spot by its display
    home = tmp_path / "by_display"
    home.mkdir()
    fake = _TwinGlfw({"TV|a": (0, 0, 1920, 1080), "TV|b": (1920, 0, 1920, 1080)})
    rows = {"TV #1": row("output.2"), "TV #2": row("output.2")}
    _, slots, ctrl, *_ = _launch(monkeypatch, rows, fake=fake)
    two = slots[1]
    two.output = Output(two.win, _backend(fake))
    two.also[0].output = Output(two.also[0].win, _backend(fake))
    app._save_windows(home, None, ctrl, None, [s.output for s in slots[1:]], slots)
    doc = placement.load(home)
    assert doc["displays"]["TV"]["x"] == 16 and doc["displays"]["TV #2"]["x"] == 1936


def test_a_spot_goes_by_the_display_not_the_outputs_place(monkeypatch, tmp_path):
    fake = _Fake()
    monkeypatch.setattr(app, "glfw", fake)
    scr = placement.screens(fake)
    placement.save(tmp_path, None, [(100, 100, 800, 500)], scr,
                   {"Projector": (1900, 120, 1000, 700)})
    doc = placement.load(tmp_path)
    assert doc["displays"]["Projector"]["x"] == 1900
    assert doc["render"][0]["x"] == 100, "still there for an older build"
    g, slots, *_ = _launch(monkeypatch, {"Projector": row("output.3")}, home=tmp_path)
    assert g.pos[slots[2].win] == (1900, 120) and g.size[slots[2].win] == (1000, 700)
    # the other display's output finds its own, not the output's old place
    placement.save(tmp_path, None, [], scr, {"Built-in": (30, 90, 700, 500)})
    g, slots, *_ = _launch(monkeypatch, {"Built-in": row("output.3")}, home=tmp_path)
    assert g.pos[slots[2].win] == (30, 90)
    assert placement.load(tmp_path)["displays"]["Projector"]["x"] == 1900, "and each keeps its own"


# ---- GRAPH's first zoom ----

@pytest.mark.parametrize(("height", "zoom"), [
    (1080, 1.3),            # the show's 1080p display
    (1050, 1.3),            # less its menu bar
    (985, 1.3),             # and a dock
    (960, 1.3),
    (1084, 1.3),            # the laptop's own screen
    (840, 1.15),            # a small display eases
    (768, 1.06),
    (720, 1.0),             # 1:1
    (600, 1.0),
    (1440, 1.3),            # a 5K panel: its height's wish is under what a word needs
    (2160, 2 ** 0.5),       # an 8K at 2x: taller than 1825 points, so over ZOOM_READ
    (2046, (2046 / 1080) ** 0.5),   # a 4K panel at 1x
    (2700, 1.5),            # capped, under what a 900-point window can't use
])
def test_graphs_first_zoom_follows_the_display_height(height, zoom):
    assert placement.start_zoom(height) == pytest.approx(zoom)


class _Windows:
    """The glfw calls `window_zoom` makes, on two screens."""

    @staticmethod
    def get_monitors():
        return ["big", "laptop"]

    @staticmethod
    def get_monitor_workarea(m):
        return {"big": (0, 30, 3840, 2046), "laptop": (3840, 1076, 1728, 1084)}[m]

    @staticmethod
    def get_monitor_name(m):
        return m

    @staticmethod
    def get_monitor_pos(m):
        return {"big": (0, 0), "laptop": (3840, 1000)}[m]

    def __init__(self, pos):
        self.pos = pos

    def get_window_pos(self, _win):
        return self.pos

    @staticmethod
    def get_window_size(_win):
        return (960, 720)


def test_graphs_zoom_reads_the_display_the_window_is_on_and_never_stops_a_launch():
    assert placement.window_zoom(_Windows((100, 100)), None) == pytest.approx((2046 / 1080) ** 0.5)
    assert placement.window_zoom(_Windows((4000, 1200)), None) == pytest.approx(1.3)

    class Silent:
        def get_window_pos(self, _win):
            raise RuntimeError("no window system")

    assert placement.window_zoom(Silent(), None) == placement.ZOOM_READ
    off = _Windows((90000, 90000))      # on no screen at all
    assert placement.window_zoom(off, None) == placement.ZOOM_READ
