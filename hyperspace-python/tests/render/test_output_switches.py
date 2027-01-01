"""The output switches and the window cover as environment settings, headless against a fake backend."""

from types import SimpleNamespace

import pytest
from support.analyzer import engine
from support.presses import hand_on

from hyperspace.control import Control
from hyperspace.overlay import Output
from hyperspace.params import Kind, build_registry
from hyperspace.view import ViewState


class FakeBackend:
    """Records every window-system call; two monitors, window on the first."""

    def __init__(self):
        self.calls = []
        self.rect = (100, 100, 1280, 820)
        self.mons = [("Built-in", (0, 0, 1728, 1117)), ("Studio", (1728, 0, 2560, 1440))]

    def monitors(self):
        return [m[0] for m in self.mons]

    def monitor_name(self, m):
        return m

    def monitor_rect(self, m):
        return dict(self.mons)[m]

    def window_rect(self, win):
        return self.rect

    def set_rect(self, win, x, y, w, h):
        self.rect = (x, y, w, h)
        self.calls.append(("rect", (x, y, w, h)))

    def set_attrib(self, win, name, on):
        self.calls.append((name, on))

    def set_opacity(self, win, a):
        self.calls.append(("opacity", a))

    def raise_over_spaces(self, win, on):
        self.calls.append(("spaces", on))


def _registry():
    audio, _ = engine()
    return build_registry(ViewState(), Control(audio), audio)


def _make(allowed):
    reg = _registry()
    b = FakeBackend()
    out = Output("win", b, allowed=True) if allowed else Output("win", b)
    out.register(reg)
    return SimpleNamespace(reg=reg, out=out, b=b)


@pytest.fixture()
def rig():
    return _make(True)


@pytest.fixture()
def gated():
    """`[output] overlay = false`, the default: Output's own default too."""
    return _make(False)


def _slots(*names, missing=()):
    from hyperspace.outputs import Slot, Switches

    return [Slot(k + 1, name=n, switches=Switches(),
                 win=None if k + 1 in missing else f"w{k + 1}") for k, n in enumerate(names)]


def test_dim_is_a_meta_setting_that_starts_bright(rig):
    from hyperspace.params import part_of

    assert Output(None, None).dim == 1.0 and Output("win", FakeBackend(), allowed=True).dim == 1.0
    r, out = rig.reg, rig.out
    p = r["output.dim"]
    assert p.kind is Kind.CONTINUOUS and (p.lo, p.hi) == (0.0, 1.0) and p.value == 1.0
    assert not p.persist and not p.modulatable and not p.alias
    assert p.group == "output" and part_of(p) == "shared_meta"
    assert not [q for q in r if q.id.startswith("overlay.")]
    assert "output.dim" not in r.snapshot("output") and "output.dim" not in r.snapshot()
    p.set_norm(0.4)
    assert out.dim == pytest.approx(0.4)
    p.set_norm(0.0)
    assert out.dim == 0.0
    p.set(7.0)                                     # the setter holds the range
    assert out.dim == 1.0
    p.set(-3.0)
    assert out.dim == 0.0
    # the ground is its own thing: the dim never touches what the window clears to
    assert out.bg_alpha == 1.0
    out.apply()
    assert not any("dim" in str(c) for c in rig.b.calls)


def test_bg_and_alpha(rig):
    rig.reg["output.bg"].set_norm(0.5)
    rig.reg["output.alpha"].set_norm(0.25)
    rig.out.apply()
    assert rig.out.bg_alpha == 1.0  # off: opaque, opacity untouched
    assert ("opacity", 0.25) not in rig.b.calls
    rig.reg["output.overlay"].set(True)
    rig.out.apply()
    assert rig.out.bg_alpha == pytest.approx(0.5)
    assert ("opacity", 0.25) in rig.b.calls
    rig.b.calls.clear()
    rig.out.apply()
    assert rig.b.calls == []  # change-gated: a quiet frame sends nothing


def test_follow_window_is_the_first_choice_and_reads_back_as_itself(rig):
    p = rig.reg["output.monitor"]
    assert rig.out.monitor == -1 and p.text() == "follow window"
    rig.b.rect = (1800, 100, 1280, 820)         # the window sits on Studio
    rig.reg["output.overlay"].set(True)
    rig.out.apply()
    assert rig.b.rect == (1728, 0, 2560, 1440)  # so the overlay covers Studio
    p.set(1)                                    # Built-in, by name
    rig.out.apply()
    assert rig.out.monitor == 0 and rig.b.rect == (0, 0, 1728, 1117)
    p.set(0)                                    # back to following the window
    rig.out.apply()
    assert rig.out.monitor == -1 and p.text() == "follow window"
    assert rig.b.rect == (1728, 0, 2560, 1440)  # the saved rect is on Studio


@pytest.mark.parametrize("mode", ["fullscreen", "overlay"])
def test_fullscreen_is_a_borderless_cover_and_leaving_restores_the_window(rig, mode):
    # the fake has no set_fullscreen / set_window_monitor: a mode switch would raise
    assert rig.out.windowed_rect() == (100, 100, 1280, 820)  # a fresh window reads its own rect
    rig.reg[f"output.{mode}"].set(True)
    rig.out.apply()
    c = rig.b.calls
    assert ("DECORATED", False) in c and ("FLOATING", True) in c and ("spaces", True) in c
    assert rig.b.rect == (0, 0, 1728, 1117)
    assert rig.out.mode == mode
    if mode == "fullscreen":
        # opaque: no see-through, clicks stay with us
        assert ("MOUSE_PASSTHROUGH", True) not in c
        assert rig.out.bg_alpha == 1.0
        assert rig.out.error == ""
    else:
        assert rig.out.bg_alpha == 0.0
    rig.b.calls.clear()
    rig.reg[f"output.{mode}"].set(False)
    rig.out.apply()
    c = rig.b.calls
    assert ("spaces", False) in c and ("FLOATING", False) in c and ("DECORATED", True) in c
    assert rig.b.rect == (100, 100, 1280, 820)
    assert rig.out.mode == "window" and rig.out.bg_alpha == 1.0

    # windowed_rect: the plain window's rect, never the cover of a screen
    home = (100, 100, 1280, 820)
    assert rig.out.windowed_rect() == home
    rig.b.rect = home = (240, 180, 1000, 700)            # dragged and resized
    assert rig.out.windowed_rect() == home
    # the toggle flipped but not yet applied: the window is still a window
    rig.reg[f"output.{mode}"].set(True)
    assert rig.out.windowed_rect() == home
    rig.out.apply()
    assert rig.b.rect == (0, 0, 1728, 1117)              # it covers the screen
    assert rig.out.windowed_rect() == home               # and is remembered by its window
    rig.reg["output.monitor"].set(2)                     # another screen while on: the same
    rig.out.apply()
    assert rig.b.rect == (1728, 0, 2560, 1440) and rig.out.windowed_rect() == home
    rig.reg["output.monitor"].set(0)
    rig.reg[f"output.{mode}"].set(False)
    rig.out.apply()
    assert rig.b.rect == home and rig.out.windowed_rect() == home
    # read-only: no window-system call, no state moved
    rig.reg["output.fullscreen"].set(True)
    rig.out.apply()
    calls, applied, saved = list(rig.b.calls), dict(rig.out._applied), rig.out._saved_rect
    rig.out.windowed_rect()
    assert (rig.b.calls, rig.out._applied, rig.out._saved_rect) == (calls, applied, saved)
    # no backend: nothing to say; a window system that raises: the same
    assert Output(None, None).windowed_rect() is None and Output("win", None).windowed_rect() is None
    out = Output("win", FakeBackend())
    out.backend.window_rect = lambda win: 1 / 0
    assert out.windowed_rect() is None


def test_fullscreen_still_works_while_overlay_is_shut(gated):
    gated.reg["output.fullscreen"].set(True)
    gated.out.apply()
    assert gated.out.mode == "fullscreen" and gated.b.rect == (0, 0, 1728, 1117)
    assert gated.out.bg_alpha == 1.0


def test_no_monitors_means_nothing_to_cover(rig):
    rig.b.mons = []
    rig.reg["output.fullscreen"].set(True)
    rig.out.apply()
    assert rig.b.rect == (100, 100, 1280, 820) and rig.out.error == ""
    assert rig.reg["output.monitor"].names == ["follow window"]


def test_one_output_has_no_dim_of_its_own():
    from hyperspace.overlay import register_switches

    reg = _registry()
    assert register_switches(reg, _slots("")) == [
        "output.1.picture", "output.1.flip_x", "output.1.flip_y", "output.1.cut_through"]
    assert "output.1.dim" not in reg
    assert reg["output.1.picture"].label == "Picture"
    # unless a one-entry list gave it a launch dim: then it has its fader
    one = _slots("glass")
    one[0].switches.dim = 0.5
    reg = _registry()
    assert register_switches(reg, one)[-1] == "output.1.dim"
    assert reg["output.1.dim"].value == 0.5 and reg["output.1.dim"].label == "Dim"


def test_overlay_covers_floats_and_clears(rig):
    rig.reg["output.overlay"].set(True)
    rig.out.apply()
    c = rig.b.calls
    assert ("DECORATED", False) in c and ("FLOATING", True) in c and ("spaces", True) in c
    assert rig.b.rect == (0, 0, 1728, 1117)
    assert rig.out.mode == "overlay" and rig.out.bg_alpha == 0.0


def test_overlay_is_shut_by_default_and_every_road_respects_it():
    from hyperspace import apc40, routing

    assert Output(None, None).allowed is False

    gated = _make(False)
    r, out = gated.reg, gated.out
    assert not [b for b in routing.Bindings.factory().of("key")
                if b.target == "output.overlay"], "no key row on the overlay"
    master = next(d for d in apc40.DEFAULT_MAP if d["source"] == "note:0:80")
    assert master["target"] == "output.overlay"
    b = routing.Binding.from_json(master)
    hand_on(r).move(r[b.target], b.op, b.value)         # MASTER select
    r["output.overlay"].set(True)                             # the panel's toggle
    r.restore({"output.overlay": True})                       # a loadable patch naming it
    out.apply()
    assert out.overlay is False and out.mode == "window"
    assert r["output.overlay"].get() is False
    # the first apply settles the plain window: click-through off, opacity 1
    assert gated.b.calls == [("MOUSE_PASSTHROUGH", False), ("opacity", 1.0)]

    # the ground and opacity do nothing while shut
    gated = _make(False)
    gated.reg["output.bg"].set_norm(0.0)
    gated.reg["output.alpha"].set_norm(0.2)
    gated.out.overlay = True        # even a forced flag: mode reads the gate
    gated.out.apply()
    assert gated.out.bg_alpha == 1.0 and gated.out.mode == "window"
    assert [a for k, a in gated.b.calls if k == "opacity"] == [1.0]


def test_overlay_wins_and_mode_changes_go_through_the_plain_window(rig):
    rig.reg["output.fullscreen"].set(True)
    rig.out.apply()
    rig.b.calls.clear()
    rig.reg["output.overlay"].set(True)
    rig.out.apply()
    c = rig.b.calls
    # fullscreen left first (back to the saved rect), then the cover entered
    assert c.index(("rect", (100, 100, 1280, 820))) < c.index(("DECORATED", False))
    assert ("FLOATING", True) in c and ("spaces", True) in c
    assert rig.b.rect == (0, 0, 1728, 1117) and rig.out.bg_alpha == 0.0
    rig.b.calls.clear()
    # overlay off but fullscreen still on: the see-through cover goes, the opaque one returns
    rig.reg["output.overlay"].set(False)
    rig.out.apply()
    c = rig.b.calls
    assert c.index(("DECORATED", True)) < c.index(("DECORATED", False))
    assert rig.out.mode == "fullscreen" and rig.b.rect == (0, 0, 1728, 1117)
    assert rig.out.bg_alpha == 1.0
    rig.b.calls.clear()
    rig.reg["output.fullscreen"].set(False)
    rig.out.apply()
    assert rig.b.rect == (100, 100, 1280, 820)  # the original rect survived the trip


def test_passthrough_defaults_on_but_only_applies_in_overlay(rig):
    assert rig.out.passthrough is True
    rig.reg["output.fullscreen"].set(True)
    rig.out.apply()
    assert ("MOUSE_PASSTHROUGH", True) not in rig.b.calls
    rig.reg["output.overlay"].set(True)
    rig.out.apply()
    assert ("MOUSE_PASSTHROUGH", True) in rig.b.calls
    rig.b.calls.clear()
    rig.reg["output.overlay"].set(False)
    rig.out.apply()
    assert ("MOUSE_PASSTHROUGH", False) in rig.b.calls


def test_the_cover_follows_its_monitor():
    # a monitor chosen while the cover is on
    rig = _make(True)
    rig.reg["output.fullscreen"].set(True)
    rig.out.apply()
    rig.reg["output.monitor"].set(2)
    rig.out.apply()
    assert ("rect", (1728, 0, 2560, 1440)) in rig.b.calls
    assert rig.b.rect == (1728, 0, 2560, 1440)
    rig.b.calls.clear()
    # leaving puts the window back where it was, whichever screen it covered
    rig.reg["output.fullscreen"].set(False)
    rig.out.apply()
    assert rig.b.rect == (100, 100, 1280, 820)
    rig.reg["output.overlay"].set(True)
    rig.out.apply()
    assert rig.b.rect == (1728, 0, 2560, 1440)
    rig.reg["output.monitor"].set(1)
    rig.out.apply()
    assert rig.b.rect == (0, 0, 1728, 1117)

    # a monitor chosen beforehand is the target
    rig = _make(True)
    rig.reg["output.monitor"].set(2)
    rig.out.apply()
    assert not any(k in ("rect", "fullscreen") for k, _ in rig.b.calls)  # a plain window stays put
    rig.reg["output.overlay"].set(True)
    rig.out.apply()
    assert rig.b.rect == (1728, 0, 2560, 1440)

    # the cover follows its screen to a new resolution
    rig = _make(True)
    rig.reg["output.monitor"].set(2)
    rig.reg["output.fullscreen"].set(True)
    rig.out.apply()
    assert rig.b.rect == (1728, 0, 2560, 1440)
    rig.b.calls.clear()
    rig.out.apply()
    assert rig.b.calls == []                      # a quiet frame moves nothing
    rig.b.mons[1] = ("Studio", (1728, 0, 1920, 1080))   # set to 1080p under the cover
    rig.out.apply()
    assert rig.b.calls == [("rect", (1728, 0, 1920, 1080))]
    rig.b.calls.clear()
    rig.out.apply()
    assert rig.b.calls == []


def test_the_flips_come_from_the_config_never_a_loadable(tmp_path):
    from hyperspace import config
    from hyperspace.app import _slots

    p = tmp_path / "config.toml"
    p.write_text('[[output.screens]]\nflip_y = true\n[[output.screens]]\nflip_x = "yes"\n')
    cfg = config.read_toml(p)
    a, b = _slots(cfg)
    assert (a.switches.flip_x, a.switches.flip_y) == (False, True)
    assert (b.switches.flip_x, b.switches.flip_y) == (False, False)      # not a switch: off
    assert any("flip_x" in n for n in cfg["notes"])
    p.write_text("[output]\nflip_x = true\n")                            # the one-output form
    (one,) = _slots(config.read_toml(p))
    assert (one.switches.flip_x, one.switches.flip_y) == (True, False)
    p.write_text('[output]\nflip_y = 1\n')
    cfg = config.read_toml(p)
    assert _slots(cfg)[0].switches.flip_y is False and any("flip_y" in n for n in cfg["notes"])


def test_the_output_switches_are_environment_settings(rig):
    from hyperspace import undo
    from hyperspace.overlay import register_switches
    from hyperspace.params import part_of

    r = rig.reg
    for pid in ("output.monitor", "output.fullscreen", "output.overlay", "output.passthrough"):
        assert not r[pid].persist, pid
        assert not r[pid].modulatable, pid
    # ground and opacity are still saved, and no lane may drive them
    for pid in ("output.bg", "output.alpha"):
        assert r[pid].persist and not r[pid].modulatable, pid
    saved = r.snapshot("output")
    assert set(saved) == {"output.bg", "output.alpha"}

    reg = _registry()
    slots = _slots("glass", "projector", "wall", missing=(2,))
    ids = register_switches(reg, slots)
    assert ids == ["output.1.picture", "output.1.flip_x",
                   "output.1.flip_y", "output.1.cut_through", "output.1.dim",
                   "output.2.picture", "output.2.flip_x",
                   "output.2.flip_y", "output.2.cut_through", "output.2.dim",
                   "output.3.picture", "output.3.flip_x",
                   "output.3.flip_y", "output.3.cut_through", "output.3.dim"]
    # a window has no hands switch: the hands are a patch's own nodes
    assert not [p.id for p in reg if p.id.startswith("output.") and p.id.endswith(".hands")]
    for pid in ids:
        p = reg[pid]
        assert p.group == "output" and part_of(p) == "shared_meta"
        assert not p.persist and not p.modulatable and not p.alias and not undo.watched(p)
    assert not any(pid in reg.snapshot() for pid in ids)
    assert not any(pid in reg.snapshot(part="shared_meta") for pid in ids)
    assert reg["output.1.picture"].kind is Kind.TOGGLE and reg["output.1.dim"].kind is Kind.CONTINUOUS
    assert reg["output.1.picture"].label == "Glass picture"
    assert reg["output.3.flip_x"].label.startswith("Wall ")
    # they write the Switches the app hands the renderer
    sw = slots[2].switches
    reg["output.3.picture"].set(False)
    reg["output.3.dim"].set(0.25)
    assert (sw.picture, sw.dim) == (False, 0.25)
    assert not hasattr(sw, "hands")
    reg["output.3.dim"].set(4.0)
    assert sw.dim == 1.0 and reg["output.3.dim"].text() == "100%"
    reg["output.3.dim"].set(0.0)
    assert sw.dim == 0.0 and reg["output.3.dim"].text() == "black"
    # the launch values are the slot's (the config's) as the params find them
    from hyperspace.outputs import Slot, Switches

    seeded = Slot(1, win="w", switches=Switches(picture=False, dim=0.4))
    reg2 = _registry()
    register_switches(reg2, [seeded, *_slots("x", "y")[1:]])
    assert reg2["output.1.picture"].value is False and reg2["output.1.dim"].value == 0.4
