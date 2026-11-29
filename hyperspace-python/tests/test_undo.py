"""Plan 15 WP1 — undo down to single edits (hyperspace/undo.py).

Every rig is built the way app.main builds it — Library, registry, the
hands' settings, the clock and the LFOs, an Output, attach, the Router
over the home's bindings.json, `LoadedPatch`, a `Learn`, a `MidiIO` over
injected ports, the startup loadable patch, and then the `Undo` — on a tmp_path
home, never ~/Hyperspace. `frames` is the app's frame order without the
windows: the clock, the MIDI poll, the macros' follow-up, `undo.tick`,
the feeds, `router.modulate`, `reg.apply`, `view.integrate`.
"""

import ast
import json
import math
from pathlib import Path
from types import SimpleNamespace

import mido
import numpy as np
import pytest
from conftest import opened_last

from hyperspace import hands, lfo, routing, tempo, undo
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.deck import Deck, Mix, meta_stack, register_xfade
from hyperspace.library import LOADABLE, Library
from hyperspace.midi import MidiIO
from hyperspace.overlay import Output
from hyperspace.params import Param
from hyperspace.routing import Binding, Bindings, bindings_path

PKG = Path(__file__).resolve().parents[1] / "hyperspace"
DT = 1 / 60
SETTLE = math.ceil(undo.SETTLE_S / DT) + 3      # frames that end a step for sure


class FakeIn:
    def __init__(self):
        self.queue = []

    def iter_pending(self):
        q, self.queue = self.queue, []
        return iter(q)


class FakeOut:
    def __init__(self):
        self.sent = []

    def send(self, msg):
        self.sent.append(msg)


def boot(home, show: str | None = None, *, fx=None, ghost=None, sources=None):
    """app.main's construction order, headless, over `home` (opening `show`
    last when one is named). The deck is `Deck.build`'s, the one order `app.main` runs too (plan 44
    D1); the rig around it is stand-ins: no GL (no renderer), a
    namespace for the audio engine, a bare `Output`, the panel's params
    without imgui, and one `MidiIO` over fake ports. `sources`: shared
    sources (routing_sources.Sources) for the deck's router to read, as a
    second deck's would (plan 44 D2); None, its own."""
    if show:
        opened_last(home, show)
    chain = Analyzer(Analyser())
    control = Control(chain)
    audio = SimpleNamespace(chain=chain, on=True)
    lib = Library(home, period=0.0)
    # the meta controller's own wiring, before the deck (as app.main): the band hooks
    lib.on_layout("band", control.apply_layout)
    lib.extra("band", lambda: {"layout": chain.layout()})
    lib.on_load("band", control.scene_loaded)
    control.library = lib
    r = SimpleNamespace(t=100.0)
    inp, out = FakeIn(), FakeOut()

    def hands_setup(reg):
        r.settings = hands.HandSettings.from_config({})
        hands.register(reg, r.settings)
        return r.settings

    def outputs_setup(reg):
        r.output = Output(None, None)
        r.output.register(reg)
        r.mix = Mix()
        register_xfade(reg, r.mix)
        return r.output

    def load_table(reg):
        # the desk's shared meta params before attach, as app.main has them (plan
        # 18 WP2): declared late, desk.slew would read as an unsaved show
        table = Bindings.load(bindings_path(home), legacy_midi=None)
        routing.register_desk(reg, table)
        return table

    def panel_setup(reg, view, **handles):
        # the panel's own params, declared as ui.Panel declares them (no imgui)
        from hyperspace.ui import Panel
        Panel._register_panel_params(SimpleNamespace(reg=reg, open=True, cheatsheet=True,
                                                     desk=True, page=1))

    def devices_setup(reg, router, learn, **made):
        r.midi = MidiIO(reg, router.table, inp=inp, out=out, learner=learn)
        return r.midi

    deck = Deck.build(library=lib, control=control, audio=audio, table=load_table,
                      fx=fx, ghost=ghost,
                      # shared sources bring their one clock (plan 44 §2)
                      clock=(sources.clock if sources is not None and sources.clock
                             is not None else tempo.Clock(now=lambda: r.t)),
                      lfos=lfo.LFOs(seed=1),
                      hands=hands_setup, outputs=outputs_setup, panel=panel_setup,
                      devices=devices_setup, sources=sources)
    # the meta controller's stack (plan 44 D5b), as `MetaController` builds it
    meta_undo = meta_stack(deck)
    undo.install_meta(meta_undo)
    r.__dict__.update(lib=lib, reg=deck.reg, view=deck.view, control=control, chain=chain,
                      audio=audio, router=deck.router, table=deck.table, loaded_patch=deck.loaded_patch,
                      clock=deck.clock, lfos=deck.lfos, learn=deck.learn, inp=inp,
                      out=out, undo=deck.undo, envs=deck.envs, seq=deck.seq, home=Path(home),
                      deck=deck, meta_undo=meta_undo)
    return r


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path / "home")


def frames(r, n: int = 1, *, hand=None, lanes: bool = False) -> None:
    """`n` frames in app.frame's order. `hand(t)` is the hand lanes' vector
    for the frame (None: no tracker feeds)."""
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.midi.poll()
        r.router.follow_macros()
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        if hand is not None:
            r.router.feed("hand", hand(r.t))
        r.router.modulate(r.chain if lanes else None)
        r.reg.apply()
        r.view.integrate(DT)


def settle(r) -> None:
    frames(r, SETTLE)


def labels(r) -> list[str]:
    return [s.label for s in r.undo.stack]


def look(r) -> tuple:
    """The loaded patch's whole state, as a save would write it."""
    t = r.table
    return (r.reg.snapshot(part="patch"), [b.to_json() for b in t.routes()],
            [b.to_json() for b in t.desk()], json.dumps(t.macros_doc(), sort_keys=True))


def cc(control, value, channel=0):
    return mido.Message("control_change", channel=channel, control=control, value=value)


# ---------------------------------------------------------------- the leaf

def test_undo_imports_nothing_from_the_package():
    """undo.py is a leaf (the rule lfo.py and tempo.py keep): the registry
    and the table arrive as arguments, so any module may import it and no
    boundary test moves. It never calls `Param.modulate` or `feed`."""
    tree = ast.parse((PKG / "undo.py").read_text())
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            assert not n.level, f"undo.py imports from the package: {'.' * n.level}{n.module}"
            assert not (n.module or "").startswith("hyperspace"), n.module
        elif isinstance(n, ast.Import):
            assert not any(a.name.startswith("hyperspace") for a in n.names)
        elif isinstance(n, ast.Attribute):
            assert n.attr not in ("modulate", "feed", "_mod", "_base"), n.attr
    assert undo.SETTLE_S == 0.4 and undo.LIMIT == 100
    # with nothing installed the module functions are no-ops
    undo.install(None)
    undo.push("x")
    undo.undo()
    undo.redo()


# ---------------------------------------------------------------- gestures

def test_a_slider_drag_is_one_step_and_undo_sets_only_that_param(rig, monkeypatch):
    """Many base writes inside the settle time are one step, named from
    the difference; the restore calls `Param.set` on that one param."""
    p = rig.reg["view.bright"]
    was = p.base
    for k in range(20):                                # a drag: a write a frame
        p.set(was + 0.02 * (k + 1))
        frames(rig)
    assert len(rig.undo.stack) == 1                    # open already: Ctrl+Z works at once
    settle(rig)
    assert labels(rig) == [f"{p.label} {p.fmt(was)} → {p.fmt(p.base)}"]
    now = p.base
    written: list[str] = []
    real = Param.set
    with monkeypatch.context() as m:
        m.setattr(Param, "set", lambda self, v: (written.append(self.id), real(self, v))[1])
        assert rig.undo.undo() is True
    assert written == ["view.bright"] and p.base == was
    assert rig.undo.status == f"undid {p.label} {p.fmt(was)} → {p.fmt(now)}"
    assert rig.undo.stack == [] and len(rig.undo.redos) == 1
    # a toggle and a typed value are one step each, too
    frames(rig, undo.ABSORB_FRAMES + 1)                # the restore's own frames
    rig.reg["view.points"].toggle()
    settle(rig)
    rig.reg["view.speed"].set(0.77)
    settle(rig)
    assert len(rig.undo.stack) == 2 and labels(rig)[0].startswith(rig.reg["view.points"].label)


def test_a_pause_longer_than_the_settle_time_makes_a_second_step(rig):
    """`SETTLE_S` is the boundary: a pause under it is the same gesture,
    one over it ends the step (fork 17)."""
    p = rig.reg["view.bright"]
    was = p.base
    short = math.floor(undo.SETTLE_S / DT) - 3
    p.set(was + 0.1)
    frames(rig, short)                                 # held still, under the settle time
    p.set(was + 0.2)
    frames(rig)
    assert len(rig.undo.stack) == 1
    frames(rig, SETTLE)                                # …and now over it
    p.set(was + 0.3)
    settle(rig)
    assert len(rig.undo.stack) == 2
    rig.undo.undo()
    assert p.base == pytest.approx(was + 0.2)
    rig.undo.undo()
    assert p.base == was


def test_a_knob_turn_on_the_desk_is_one_step(rig):
    """CC messages through `MidiIO` over injected ports: a sweep of a
    patch-layer knob is one step, and undo puts the value back."""
    row = next(b for b in rig.table.active()
               if b.kind == "cc" and b.op == "abs" and b.feedback == "ring"
               and b.layer == "preset" and undo.watched(rig.reg[b.target]))
    p = rig.reg[row.target]
    was = p.base
    start = round(p.norm * 127)
    sweep = list(range(start, 128))[:24] if start < 100 else list(range(start, 0, -1))[:24]
    for v in sweep:
        rig.inp.queue.append(cc(row.number, v, row.channel or 0))
        frames(rig)
    assert p.base != was
    settle(rig)
    assert len(rig.undo.stack) == 1 and labels(rig)[0].startswith(p.label)
    rig.undo.undo()
    assert p.base == pytest.approx(was)


def test_a_performer_moving_makes_no_step(rig):
    """A hand on `view.speed` — a param whose base moves in its last bits
    when a performer takes it (plan 15 §1 row 2) — entering, moving for
    120 frames and leaving: the stack stays empty. So does an LFO."""
    rig.table.set_routes([Binding("hand:0", "view.speed", "position", 1.0),
                          Binding("lfo:0", "view.bright", "push", 0.4)])
    rig.undo.clear()
    speed = rig.reg["view.speed"]
    speed.set(0.3)
    rig.undo.clear()
    base = speed.base
    seen = []

    def hand(t):
        v = np.full(22, np.nan)
        v[0] = 0.5 + 0.5 * math.sin(t * 5.0)
        return v

    frames(rig, 10)                                    # no hand yet
    for _ in range(120):                               # in the box, moving
        frames(rig, hand=hand)
        seen.append(rig.view.speed)
    frames(rig, 40)                                    # gone: the base shows again
    assert max(seen) - min(seen) > 0.5                 # it really performed
    assert speed.base == pytest.approx(base, rel=1e-9)
    assert rig.undo.stack == [] and rig.undo.redos == []
    # …while a setter under the hand is a step, like any other
    for _ in range(5):
        frames(rig, hand=hand)
    speed.set_norm(0.8)
    for _ in range(SETTLE):
        frames(rig, hand=hand)
    assert len(rig.undo.stack) == 1 and labels(rig)[0].startswith(speed.label)


def test_integrated_state_and_the_clock_are_not_watched(rig):
    """`rot.phase.*` advancing, a tap burst, the panel's page and the
    output's fullscreen switch: none is a step."""
    reg = rig.reg
    for pid in ("rot.phase.XY", "tempo.bpm", "tempo.nudge", "ui.page", "ui.panel",
                "output.fullscreen", "output.monitor", "band.select", "band.sel.thr",
                "preset.select", "desk.shift", "audio.mic", "edit.undo"):
        assert pid in reg and not undo.watched(reg[pid]), pid
    for pid in ("view.bright", "scene.select", "master.gain", "hands.smooth", "ghost.on",
                "output.bg", "camera.yaw", "band.0.thr", "macro.1", "lfo.1.rate"):
        assert undo.watched(reg[pid]), pid
    reg["rot.rate.XY"].set(0.5)
    reg["view.rotate"].set(True)
    settle(rig)
    rig.undo.clear()
    ang, bpm = list(rig.view.ang), reg["tempo.bpm"].base
    for _ in range(5):                                 # a burst at 100 BPM
        reg["tempo.tap"].fire()
        frames(rig, 36)
    reg["ui.page"].set(3)
    reg["output.fullscreen"].set(True)
    reg["band.select"].set(2)
    settle(rig)
    assert rig.view.ang != ang and reg["tempo.bpm"].base != bpm
    assert rig.undo.stack == []


def test_meta_params_are_covered(rig):
    """The hands' feel and the master faders undo like the look does, on the
    meta controller's stack (plan 44 D5b)."""
    reg = rig.reg
    smooth, gain = reg["hands.smooth"], reg["master.gain"]
    was = (smooth.base, gain.base)
    smooth.step(3)
    settle(rig)
    gain.step(-2)
    settle(rig)
    assert len(rig.meta_undo.stack) == 2 and (smooth.base, gain.base) != was
    assert rig.undo.stack == []
    rig.meta_undo.undo()
    rig.meta_undo.undo()
    assert (smooth.base, gain.base) == was


def test_undo_of_a_slider_does_not_rerun_a_load(rig):
    """Undoing one slider is one `Param.set`: `desk_serial`, the layer
    that is up, a caught fader and an LFO's running phase are as they
    were (D7: the faders keep their catch)."""
    table, reg = rig.table, rig.reg
    fader = next(b for b in table.active()
                 if b.kind == "cc" and b.op == "abs" and b.feedback != "ring" and b.pickup)
    rig.inp.queue.append(cc(fader.number, round(reg[fader.target].norm * 127),
                            fader.channel or 0))
    frames(rig)
    assert fader.caught
    table.set_layer("global")
    settle(rig)
    rig.undo.clear()
    reg["view.bright"].step(5)
    settle(rig)
    osc = rig.lfos.lfos[0]
    before = (table.desk_serial, table.layer, table.layer_serial, fader.caught, osc.acc,
              osc.x, [id(b) for b in table.bindings])
    assert rig.undo.undo()
    assert (table.desk_serial, table.layer, table.layer_serial, fader.caught, osc.acc,
            osc.x, [id(b) for b in table.bindings]) == before
    x = osc.x
    frames(rig, 3)
    assert fader.caught and osc.x != x                 # still caught; the LFO ran on


# ---------------------------------------------------------------- actions


def test_save_after_undoing_a_load_writes_the_earlier_loadable(rig):
    """The marks (fork 2): after undoing a load, Save writes the earlier
    look to the earlier loadable patch's file — never over the later one."""
    reg, lib, loaded_patch = rig.reg, rig.lib, rig.loaded_patch
    a = loaded_patch.save_as("AAA")
    reg["view.shape"].step(2)
    b = loaded_patch.save_as("BBB")
    settle(rig)
    rig.undo.clear()
    lib.load(LOADABLE, "AAA")
    settle(rig)
    lib.load(LOADABLE, "BBB")
    settle(rig)
    b_text = b.read_text()
    assert rig.undo.undo()                             # back on AAA
    assert lib.current(LOADABLE) == "AAA" and not lib.is_dirty(LOADABLE)
    reg["view.bright"].step(4)
    assert lib.overwrite(LOADABLE) == a
    assert json.loads(a.read_text())["name"] == "AAA"
    assert json.loads(a.read_text())["values"]["view.bright"] == reg["view.bright"].base
    assert b.read_text() == b_text


def test_a_push_and_its_changes_are_one_step(rig):
    """`undo.push`, then changes over the next frames: one entry, under the
    caller's label; a second push in the same frame is the same action;
    an edit not yet ticked is its own step, before the action."""
    reg = rig.reg
    bright, speed = reg["view.bright"], reg["view.speed"]
    was = (bright.base, speed.base)
    bright.step(2)                                     # an edit no tick has seen
    mid = bright.base
    undo.push("the action")
    undo.push("the same action, from the inside")
    bright.step(3)
    frames(rig, 2)
    speed.step(4)                                      # a follow-up, two frames on
    settle(rig)
    assert labels(rig)[1] == "the action" and len(rig.undo.stack) == 2
    assert labels(rig)[0].startswith(bright.label)
    rig.undo.undo()
    assert (bright.base, speed.base) == (mid, was[1])
    rig.undo.undo()
    assert (bright.base, speed.base) == was
    # a second action in a later frame closes the first and opens its own
    undo.push("one")
    bright.step(1)
    frames(rig)
    undo.push("two")
    speed.step(1)
    settle(rig)
    assert labels(rig) == ["one", "two"]


def test_redo_and_a_new_edit_clears_it(rig):
    reg = rig.reg
    p = reg["view.bright"]
    a = p.base
    p.step(4)
    settle(rig)
    b = p.base
    assert rig.undo.undo() and p.base == a
    assert rig.undo.redo() and p.base == b and rig.undo.status.startswith("redid ")
    assert rig.undo.undo() and p.base == a
    assert rig.undo.undo() is False                    # nothing left
    frames(rig, 5)                                     # the restore's frames are no gesture
    assert len(rig.undo.redos) == 1 and rig.undo.stack == []
    reg["view.speed"].step(2)                          # a new edit: the redo is gone
    settle(rig)
    assert rig.undo.redos == [] and rig.undo.redo() is False
    assert p.base == a
    # the triggers the keys fire reach the installed instance
    reg["edit.undo"].fire()
    assert rig.undo.status.startswith("undid ") and rig.undo.stack == []
    reg["edit.redo"].fire()
    assert rig.undo.status.startswith("redid ") and len(rig.undo.stack) == 1


def test_a_count_taken_to_zero_is_undone(rig):
    """Plan 16 WP5: the instance count reaches 0 (nothing drawn) from the
    slider's left end; Ctrl+Z — the `edit.undo` trigger — brings it back."""
    p = rig.reg["view.instances"]
    settle(rig)
    was = rig.view.instances
    assert was >= 1 and labels(rig) == []
    p.set_norm(0.0)
    settle(rig)
    assert rig.view.instances == 0
    assert labels(rig) == [f"{p.label} {p.fmt(was)} → 0 · nothing drawn"]
    rig.reg["edit.undo"].fire()
    frames(rig, 5)
    assert rig.view.instances == was and rig.undo.stack == []
    rig.reg["edit.redo"].fire()
    frames(rig, 5)
    assert rig.view.instances == 0


def test_alike_is_exact_but_for_float_round_off():
    """`undo.alike`: nested dicts, tuples and lists, floats within
    REL_TOL / ABS_TOL, everything else exactly."""
    a = ({"view.speed": 0.3, "x": [1, "a", (2.0, True)]}, '[{"t": 0.3}]')
    b = ({"view.speed": 0.29999999999859905, "x": [1, "a", (2.0, True)]}, '[{"t": 0.3}]')
    assert undo.alike(a, b) and a != b
    assert not undo.alike(a, ({**b[0], "view.speed": 0.3001}, b[1]))
    assert not undo.alike(a, (b[0], '[{"t": 0.29999999999859905}]'))   # text is exact
    assert not undo.alike(a, ({**b[0], "y": 0}, b[1]))                  # a key more
    assert not undo.alike({"x": [1, 2]}, {"x": [1, 2, 3]})
    assert not undo.alike({"x": [1, 2]}, {"x": (1, 2)}) and not undo.alike(0.0, 1e-9)
    assert undo.alike(float("nan"), float("nan")) and undo.alike(None, None)
    # a whole number written in a file is a number like any other (review of PR #92)
    assert undo.alike({"camera.zoom": 1}, {"camera.zoom": 0.9999999999999998})
    assert not undo.alike({"camera.zoom": 1}, {"camera.zoom": 0.999999})
    assert not undo.alike(True, 0.9999999999999998) and not undo.alike(10**400, 1e308)


def test_a_scene_pick_undoes_with_its_strips(rig):
    """`scene.select`'s setter lands a whole scene; the watcher makes it
    one step, and the restore's second pass puts the strips back — edited
    ones included."""
    reg, lib = rig.reg, rig.lib
    meta = rig.meta_undo                               # (plan 44 D5b: the analyzer's)
    reg["band.1.thr"].step(6)                          # a strip off its scene
    settle(rig)
    band = reg.snapshot("band")
    scene, cur = reg["scene.select"].base, lib.current("band")
    reg["scene.select"].set(4)
    settle(rig)
    assert len(meta.stack) == 2 and reg.snapshot("band") != band
    assert lib.current("band") != cur
    assert meta.undo()
    assert reg["scene.select"].base == scene and reg.snapshot("band") == band
    assert lib.current("band") == cur and lib.is_dirty("band")
    assert meta.redo() and reg["scene.select"].base == 4
    assert reg.snapshot("band") != band and not lib.is_dirty("band")


def test_the_macros_do_not_re_land_after_an_undo(rig):
    """`Router.sync_macros`: a restore puts the macro's base and its
    subscriber's base back itself; `follow_macros` must not then write
    the subscriber over the value restored."""
    reg, table = rig.reg, rig.table
    table.set_macros({"macro.1": {"subs": [{"base": "view.bright", "from": 0.0, "to": 1.0}]}},
                     reg)
    settle(rig)
    bright, knob = reg["view.bright"], reg["macro.1"]
    bright.set_norm(0.9)                               # off where the macro put it
    settle(rig)
    rig.undo.clear()
    was = (knob.base, bright.base)
    knob.set_norm(0.25)                                # the knob: its subscriber follows
    settle(rig)
    assert bright.norm == pytest.approx(0.25) and len(rig.undo.stack) == 1
    assert rig.undo.undo()
    assert (knob.base, bright.base) == was
    frames(rig, 10)
    assert (knob.base, bright.base) == was and rig.undo.stack == []
    # a subscriber edited on the page, undone: the macros come back too
    table.macros["macro.1"].subs[0].hi = 0.5
    table.macros_serial += 1
    settle(rig)
    assert labels(rig) and table.macros["macro.1"].subs[0].hi == 0.5
    rig.undo.undo()
    frames(rig, 5)
    assert table.macros["macro.1"].subs[0].hi == 1.0 and (knob.base, bright.base) == was


# ---------------------------------------------------------------- the band layout

def three_bands(home) -> None:
    """A user band preset on another layout: three bands, its own strips."""
    doc = {"schema": "hyperspace.preset/1", "group": "band", "name": "THREE",
           "layout": {"bands": [{"f": 80.0, "q": 1.0, "curve": "rect", "name": "LO"},
                                {"f": 900.0, "q": 1.2, "curve": "rect", "name": "MD"},
                                {"f": 7000.0, "q": 0.8, "curve": "rect", "name": "HI"}]},
           "values": {"band.0.thr": 0.3, "band.2.post": 0.5}}
    (home / "patches" / "band").mkdir(parents=True, exist_ok=True)
    (home / "patches" / "band" / "three.json").write_text(json.dumps(doc))


def test_a_band_preset_load_with_a_layout_undoes_whole(rig):
    """`Marks.before`: a load that brings its own layout is one step, and
    undoing it puts the layout back first, then the strips, then the name."""
    reg, lib, chain, meta = rig.reg, rig.lib, rig.chain, rig.meta_undo
    curve = chain.layout()["bands"][0]["curve"]
    three_bands(rig.home)
    doc = json.loads((rig.home / "patches" / "band" / "three.json").read_text())
    for row in doc["layout"]["bands"]:
        row["curve"] = curve
    (rig.home / "patches" / "band" / "three.json").write_text(json.dumps(doc))
    lib.poll(now=1e9)
    reg["band.4.thr"].step(5)
    settle(rig)
    layout, band, cur = chain.layout(), reg.snapshot("band"), lib.current("band")
    assert chain.n == 6
    lib.load("band", "THREE")
    settle(rig)
    assert chain.n == 3 and "band.4.thr" not in reg and meta.stack[-1].label == "analyzer: THREE"
    assert meta.undo() and meta.status == "undid analyzer: THREE"
    assert chain.n == 6 and chain.layout() == layout and reg.snapshot("band") == band
    assert lib.current("band") == cur
    assert meta.redo()
    assert chain.n == 3 and lib.current("band") == "THREE" and not lib.is_dirty("band")
    assert meta.undo() and meta.undo()                 # …and the strip edit before it
    assert chain.n == 6 and reg.snapshot("band") != band and meta.stack == []
    assert rig.undo.stack == []                        # no deck's


def test_strips_are_put_back_only_onto_the_layout_they_were_made_on(rig):
    """The tag (fork 4): after a band is added, an older strip edit is
    left and the rest of that step lands, with a note; with the band
    removed again, it lands. (Plan 44 D5b: the meta controller's stack.)"""
    reg, control, meta = rig.reg, rig.control, rig.meta_undo
    thr, gain = reg["band.0.thr"], reg["master.gain"]
    was = (thr.base, gain.base)

    def edit():
        thr.step(5)
        gain.step(5)                                   # the same frame: one gesture
        settle(rig)
        assert len(meta.stack) == 1
        return thr.base

    edited = edit()
    i = control.add_band()
    frames(rig, 3)
    assert meta.undo()
    assert gain.base == was[1]                         # the rest of the step landed
    assert reg["band.0.thr"].base == edited            # the strip was left
    assert "the analyzer's bands have changed: their strips were left" in meta.status
    control.remove_band(i)
    frames(rig, 3)
    # the same again, the band removed before the undo: the layout is the
    # one the step was made on, so the strip lands too
    reg["band.0.thr"].set(was[0])
    settle(rig)
    meta.clear()
    thr = reg["band.0.thr"]
    edit()
    i = control.add_band()
    frames(rig, 3)
    control.remove_band(i)
    frames(rig, 3)
    assert meta.undo() and "bands" not in meta.status
    assert (reg["band.0.thr"].base, gain.base) == was


def test_a_band_add_remove_or_move_makes_no_step(rig):
    """Tick step 1: the watched ids or the tag changed — not a step (the
    band strip's own 8-second reset undo is untouched beside it)."""
    control, chain, meta = rig.control, rig.chain, rig.meta_undo
    i = control.add_band()
    settle(rig)
    assert chain.n == 7 and meta.stack == [] and rig.undo.stack == []
    control.move_band(0, 3)
    settle(rig)
    assert meta.stack == [] and rig.undo.stack == []
    control.remove_band(i)
    settle(rig)
    assert chain.n == 6 and meta.stack == [] and rig.undo.stack == []
    assert meta.undo() is False
    # …and an edit after it is a step again, on the meta controller's stack
    rig.reg["band.2.thr"].step(3)
    settle(rig)
    assert len(meta.stack) == 1 and rig.undo.stack == []


# ---------------------------------------------------------------- review of PR #82

def test_undoing_a_scene_pick_names_the_band_preset_it_was_on(rig):
    """A scene pick is a watcher step (control.py pushes nothing), and
    putting `scene.select` back adopts that scene: `Marks.mend` then puts
    the strip's own name back, so Save cannot write a user loadable patch's look
    under a factory scene's name. A slider undone after a save-as stays
    on the new name (fork 2)."""
    reg, lib, meta = rig.reg, rig.lib, rig.meta_undo
    reg["band.1.thr"].step(4)
    lib.save_as("band", "Mine")                        # scene 0's strips, edited, as Mine
    settle(rig)
    meta.clear()
    band = reg.snapshot("band")
    reg["scene.select"].set(3)
    settle(rig)
    assert lib.current("band") != "Mine" and len(meta.stack) == 1
    assert meta.undo()
    assert lib.current("band") == "Mine" and not lib.is_dirty("band")
    assert reg.snapshot("band") == band and reg["scene.select"].base == 0
    assert meta.redo() and lib.current("band") != "Mine"
    assert meta.undo() and lib.current("band") == "Mine"
    # a slider, then a save-as, then undo: the value goes back, the name stays
    frames(rig, 3)
    reg["view.bright"].step(3)
    settle(rig)
    rig.loaded_patch.save_as("LATER")
    settle(rig)
    assert rig.undo.undo() and lib.current(LOADABLE) == "LATER"


def test_a_row_that_undo_brings_back_picks_up_afresh(rig):
    """A desk row removed and restored is a new row: its runtime state (a
    fader's catch, its last reading) starts over, while the rows that
    never left keep theirs."""
    table = rig.table
    table.set_desk([*table.desk(), Binding("cc:5:99", "view.bright", "abs", pickup=True)],
                   load=False)
    settle(rig)
    rig.undo.clear()
    row = next(b for b in table.desk() if b.source == "cc:5:99")
    other = table.desk()[0]
    row.caught, row.last_hw, other.caught = True, 0.9, True
    undo.push("unmap")
    table.remove(row)
    settle(rig)
    assert rig.undo.undo()
    back = next(b for b in table.desk() if b.source == "cc:5:99")
    assert back is not row and (back.caught, back.last_hw, back.last_out) == (False, None, None)
    assert next(b for b in table.desk() if b.source == other.source).caught


# ---------------------------------------------------------------- an idle app


# ------------------------------------------- plan 18 WP2: knob smoothing

def _smoothed(rig, seconds=routing.SLEW_MAX_S):
    """Knob smoothing on, the adapter on the rig's clock, the stack empty;
    returns a patch-layer ring knob's row and its param."""
    rig.midi.clock = lambda: rig.t
    rig.reg["desk.slew"].set(seconds)
    settle(rig)
    rig.undo.clear()
    row = next(b for b in rig.table.active()
               if b.kind == "cc" and b.op == "abs" and b.feedback == "ring"
               and b.layer == "preset" and undo.watched(rig.reg[b.target])
               and not rig.reg[b.target].integer)
    return row, rig.reg[row.target]


def test_a_smoothed_knob_turn_is_one_step(rig):
    """At the longest glide (250 ms) with the tick running: a sweep, then a
    slow turn (a CC every 50 ms, each glide still in flight when the next
    message comes), are one step each — the glide's own writes after the
    hand stops never close the step early or open a second one — labelled
    with the landed value; undo puts back the value before the turn."""
    row, p = _smoothed(rig)
    assert undo.watched(rig.reg["desk.slew"])       # the setting itself is a step of its own
    for every in (1, 3):
        was, was_text = p.base, p.text()
        start = round(p.norm * 127)
        sweep = (list(range(start + 1, 128))[:24] if start < 100
                 else list(range(start - 1, 0, -1))[:24])
        for v in sweep:
            rig.inp.queue.append(cc(row.number, v, row.channel or 0))
            frames(rig, every)
        assert p.id in rig.midi._slews and labels(rig) == [""]     # still arriving, still open
        frames(rig, math.ceil(routing.SLEW_MAX_S / DT) + 1)
        assert p.id not in rig.midi._slews
        landed = p.base
        p.set_norm(sweep[-1] / 127)
        assert p.base == landed                     # where smoothing-off rests
        settle(rig)
        assert labels(rig) == [f"{p.label} {was_text} → {p.text()}"]
        rig.undo.undo()
        assert p.base == pytest.approx(was)
        frames(rig, 30)                             # and nothing glides on afterwards
        assert p.base == pytest.approx(was)
        settle(rig)
        rig.undo.clear()


def test_undo_during_a_glide_holds(rig):
    """⌘Z while a value is still arriving: the earlier value is put back,
    the glide sees a write that is not its own and stops, and the value
    holds through the next polls. A redo returns to where the glide had
    got to, not to where the knob was heading."""
    row, p = _smoothed(rig)
    was = p.base
    far = 0 if p.norm > 0.5 else 127
    rig.inp.queue.append(cc(row.number, far, row.channel or 0))
    frames(rig, 5)
    mid = p.base
    assert p.id in rig.midi._slews and mid != was
    assert rig.undo.undo()
    assert p.base == pytest.approx(was)
    frames(rig, 40)
    assert p.base == pytest.approx(was) and not rig.midi._slews
    assert rig.undo.redo()
    frames(rig, 40)
    assert p.base == pytest.approx(mid) and not rig.midi._slews
    assert p.norm != pytest.approx(far / 127, abs=0.05)


def test_the_slew_can_never_outlast_the_settle_time(rig):
    """Plan 15: one knob turn is one undo step. The glide writes for up to
    `desk.slew` after the hand stops, so its maximum stays under the
    settle time by more than a slow (100 ms) frame, and the param cannot
    be set past it."""
    assert routing.SLEW_MAX_S <= undo.SETTLE_S - 0.1
    assert 0.0 < routing.SLEW_DEFAULT_S <= routing.SLEW_MAX_S
    slew = rig.reg["desk.slew"]
    assert (slew.lo, slew.hi) == (0.0, routing.SLEW_MAX_S)
    slew.set(undo.SETTLE_S * 2)
    assert rig.table.slew == routing.SLEW_MAX_S


