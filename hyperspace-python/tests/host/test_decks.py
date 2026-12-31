"""The two decks: `Deck.build`, the deck beside the first, every holder's pointer,
copy on air to off air, the dream worker's lend and the media between decks."""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pytest
from built import meta, patch, put, put_meta
from support.analyzer import engine, feed
from support.app_boundary import ORDER, Stub, _host
from support.faces_view import copies_of
from support.loadable import have_instances
from support.media_channels import EIGHT
from support.media_mixer import rig as media_rig
from support.media_mixer import track
from support.meta_controller import DESK, _pointed
from support.undo import DT, boot

from hyperspace import app, graphview, lfo, loadable, tempo, undo
from hyperspace.bands import CEIL
from hyperspace.control import Control
from hyperspace.deck import KEYS, MIDDLE, MOUSE, Deck, MetaController
from hyperspace.fx import FxState
from hyperspace.geometry import SHAPES
from hyperspace.graph import EMPTY
from hyperspace.library import LOADABLE, Library
from hyperspace.listening import Tag
from hyperspace.media.channels import Channels, MediaSources
from hyperspace.media.frame import MediaFrame
from hyperspace.params import is_channel_id, is_node_param, part_of
from hyperspace.pointer import Pointer
from hyperspace.routing import Binding, Bindings, Sources
from hyperspace.routing_sources import DECK_SCHEMES
from hyperspace.view import pattern_of, shape_of

from ._8 import chased, fade_of, fading, frame, one_pass, pair


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    mix = r.mix
    meta = MetaController(r.deck, two, mix=mix)
    yield SimpleNamespace(r=r, meta=meta, one=r.deck, two=two, mix=mix, chain=r.chain)
    undo.install(None)


@pytest.fixture()
def pointed(tmp_path):
    yield _pointed(boot(tmp_path / "home"))
    undo.install(None)


# the shape a fresh look is built with: the tesseract's place in `SHAPES`
TESSERACT = next(i for i, sh in enumerate(SHAPES) if sh.name == "Tesseract")


def _mods(r) -> np.ndarray:
    """The ``mod`` vector a router's last pass left in its own lanes."""
    return np.array(r.router.feeds["mod"], dtype=float)


# ---- Deck.build

def test_deck_build_wires_the_routers_envelopes_and_sequencer(tmp_path):
    r = boot(tmp_path / "home")
    deck, seq = r.deck, r.deck.seq
    seq.run = True
    seq.lanes[0].steps = [1.0] * len(seq.lanes[0].steps)
    pulsed, rose, played = False, False, False
    for _ in range(120):
        r.t += DT
        r.clock.tick(r.t)
        feed(r.router, r.chain)
        r.router.modulate(DT, r.t)
        r.reg.apply()
        pulsed = pulsed or r.router.feeds["seq"][0] > 0.0
        rose = rose or r.router.feeds["env"][0] > 0.0
        played = played or seq.playhead is not None
    assert played and pulsed
    assert rose
    assert r.router.sequencer is seq and r.router.banks["env"] is deck.envs
    assert r.router.banks["lfo"] is deck.lfos


@pytest.mark.parametrize("case", ["clock", "fx"])
def test_deck_build_refuses_a_foreign_clock_or_stand_in_states_with_a_renderer(tmp_path, case):
    if case == "clock":
        called = []
        with pytest.raises(ValueError, match="own clock"):
            Deck.build(library=None, control=None, audio=None,
                       table=lambda reg: called.append("table"),
                       hands=lambda reg: called.append("hands"),
                       sources=Sources(clock=tempo.Clock()), clock=tempo.Clock())
        assert called == []
        return
    kw = {"fx": FxState()}
    lib = Library(tmp_path / "home", period=0.0)
    audio, _ = engine()
    renderer = SimpleNamespace(fx=SimpleNamespace(state=FxState()))
    with pytest.raises(ValueError, match="fx given with a renderer"):
        Deck.build(library=lib, control=Control(audio), audio=audio,
                   table=lambda reg: Bindings(), renderer=renderer, **kw)


def test_a_launch_with_no_startup_patch_comes_up_on_the_default_patch(tmp_path):
    """Nothing landed is a black frame, so a show that names no startup patch
    lands the default patch: the tesseract turning, wired to All outputs."""
    r = boot(tmp_path / "home")
    lp = r.loaded_patch
    assert lp.current == loadable.DEFAULT_PATCH and lp.unsaved
    assert lp.graph.wiring != EMPTY
    assert [(w.src, w.dst) for w in lp.graph.wiring.wires] == list(graphview.SCENE_CHAIN)
    assert shape_of(r.view).form == TESSERACT and shape_of(r.view).playing and shape_of(r.view).speed > 0.0
    assert any(shape_of(r.view).planes)                      # it turns on its own, with nothing routed
    assert r.deck.undo.stack == []                 # the launch starts on an empty stack
    assert "unknown id" not in r.lib.warning       # the effects it holds none of are no news
    assert lp.layout == {}                         # no stored positions: GRAPH opens tidy


def test_a_meta_controller_that_names_a_startup_patch_lands_that_one_instead(tmp_path):
    home = tmp_path / "home"
    put(home, patch("TRIP", values={"shape.1.bright": 0.5}))
    put_meta(home, meta([None] * 8, startup="TRIP"))
    r = boot(home)
    assert r.loaded_patch.current == "TRIP" and not r.loaded_patch.unsaved
    assert r.reg["shape.1.bright"].value == 0.5


def test_a_deck_beside_shares_the_meta_and_holds_its_own_look(tmp_path):
    a, b = pair(tmp_path)
    assert b.meta_reg is a.deck.meta_reg and b.sources is a.deck.sources
    assert b.clock is a.deck.clock and b.table.meta_table is a.table.meta_table
    assert b.reg is not a.reg and b.view is not a.view and b.router is not a.router
    assert b.lfos is not a.lfos and b.undo is not a.deck.undo and b.loaded_patch is not a.deck.loaded_patch
    assert b.reg["output.dim"] is a.reg["output.dim"]             # the room's, by reference
    assert b.reg["shape.1.bright"] is not a.reg["shape.1.bright"]       # the look's, its own
    assert a.deck.meta_reg.on_air_reg is a.reg                           # the first stays the lead


def test_a_deck_beside_installs_and_writes_nothing(tmp_path, monkeypatch):
    from hyperspace.library import Library as Lib

    calls: list[str] = []

    def hooked() -> list[str]:        # the loadable patches kind's own on_load is the deck's
        return [c for c in calls if not c.endswith(f":{LOADABLE}")]

    for name in ("on_layout", "extra", "on_load"):
        real = getattr(Lib, name)
        monkeypatch.setattr(Lib, name, lambda self, group, *hooks, _n=name, _r=real: (
            calls.append(f"{_n}:{group}"), _r(self, group, *hooks))[1])
    r = boot(tmp_path / "home")
    once = hooked()
    assert not any(c.endswith(":band") for c in once), "a band preset is the control's"
    assert r.control.library is r.lib
    hooks = (dict(r.lib._layout_hooks), dict(r.lib._extra_hooks))
    startups: list = []
    real_startup = type(r.lib.meta_state).load_startup
    monkeypatch.setattr(type(r.lib.meta_state), "load_startup",
                        lambda self: (startups.append(1), real_startup(self))[1])
    loaded = r.lib.current(LOADABLE)
    # a second deck leaves the process's one-of-a-kind steps alone
    second = Deck.build(library=r.lib, control=r.control, audio=r.audio,
                        table=lambda reg: Bindings(),
                        attach=False, startup=False, install=False, on_air=False)
    assert r.lib.reg is r.reg and undo.installed() is r.undo      # the first deck's still
    assert startups == [] and r.loaded_patch.current == loaded         # nothing re-landed
    assert second.loaded_patch.current is None and r.lib.loaded_patch is r.loaded_patch
    assert hooked() == once                                               # still once
    assert (r.lib._layout_hooks, r.lib._extra_hooks) == hooks
    assert second.reg is not r.reg and r.control.library is r.lib

    b = Deck.beside(r.deck)
    home = tmp_path / "home"

    def files():
        return {p: p.read_bytes() for p in home.rglob("*") if p.is_file()}

    before = files()
    for k in range(30):
        one_pass((r.router, r.reg), (b.router, b.reg), chain=r.chain, t=100.0 + k * DT)
        b.view.integrate(DT)
    assert files() == before


def test_only_a_warm_deck_opens_the_shape_store_in_this_macs_home(tmp_path, monkeypatch):
    homes: list = []
    monkeypatch.setattr("hyperspace.shapestore.start", homes.append)
    r = boot(tmp_path / "home")
    beside = {"attach": False, "startup": False, "install": False, "on_air": False}
    Deck.build(library=r.lib, control=r.control, audio=r.audio, table=lambda reg: Bindings(),
               **beside)
    assert homes == []
    Deck.build(library=r.lib, control=r.control, audio=r.audio, table=lambda reg: Bindings(),
               warm=True, **beside)
    assert homes == [r.lib.machine]


@pytest.mark.slow
def test_each_deck_has_its_own_lanes_over_one_sources(tmp_path):
    rigs = {k: boot(tmp_path / k) for k in ("solo_a", "solo_b", "a")}
    shared = rigs["a"].router.sources
    rigs["b"] = boot(tmp_path / "b", sources=shared)

    def wire(r, many: bool) -> None:
        t, reg = r.table, r.reg
        if many:
            t.add_modifier("smooth", ["lane@analyzer:0"], reg, release=0.4)     # mod.1, with memory
            t.add_modifier("scale", ["mod:1"], reg, mul=0.5)           # mod.2
            t.add_modifier("delay", ["mod:2"], reg)                    # mod.3, a frame late
        else:
            t.add_modifier("scale", ["lane@analyzer:1"], reg, mul=2.0)          # mod.1

    for k, r in rigs.items():
        wire(r, k.endswith("a"))
    chain = rigs["a"].chain
    for k in range(40):
        chain.out = CEIL * np.array([0.1 + 0.02 * (k % 9), 0.3 - 0.01 * (k % 7)]
                                    + [0.0] * (len(chain.out) - 2))
        for name in ("solo_a", "solo_b", "a", "b"):
            r = rigs[name]
            feed(r.router, chain)
            r.router.modulate(DT, 100.0 + k * DT)
            r.reg.apply()
            solo = rigs["solo_" + name[-1]] if name in ("a", "b") else None
            if solo is not None:                 # straight after its own pass
                np.testing.assert_array_equal(_mods(r), _mods(solo), err_msg=f"{name} {k}")
                assert "mod" not in r.router.sources.feeds
    own_a, own_b = (rigs[k].router.lanes.feeds["mod"] for k in ("a", "b"))
    assert len(own_a) == 4 and len(own_b) == 2          # each router's vector, its size
    assert not np.isnan(own_a[3])                       # the delay ran on a's own lane

    # two decks' LFOs and modifiers publish into their own layers, whichever ran last
    a, b = pair(tmp_path / "beside")
    a.table.add_modifier("scale", ["lane@analyzer:0"], a.reg, mul=0.5)
    a.table.add_modifier("scale", ["lane@analyzer:1"], a.reg, mul=0.5)
    b.table.add_modifier("scale", ["lane@analyzer:2"], b.reg, mul=2.0)
    for deck in (a.deck, b):
        deck.lfos.set([1])
    a.chain.out = CEIL * np.linspace(0.1, 0.9, len(a.chain.out))
    b.reg["lfo.1.rate"].set(0.5 * a.reg["lfo.1.rate"].value + 0.3)
    one_pass((a.router, a.reg), (b.router, b.reg), chain=a.chain)
    for scheme in DECK_SCHEMES:
        assert scheme not in a.deck.sources.feeds
        assert scheme not in a.deck.sources.labels
    assert len(a.router.feeds["mod"]) == 3 and len(b.router.feeds["mod"]) == 2
    assert a.router.labels["mod"] != b.router.labels["mod"]
    assert a.router.feeds["lfo"] is not b.router.feeds["lfo"]
    assert "mod" in a.router.schemes() and "mod" in b.router.schemes()


def test_the_experiments_are_on_both_decks_over_one_state(pointed):
    """The panel hook runs on the first deck only: what it registers that is no
    shared meta group must reach the second, or a pad there loses it."""
    from hyperspace import poi, totem

    one, two = pointed.one, pointed.two
    state, swing = totem.TotemState(), poi.PoiState()
    totem.register(one.reg, state)
    poi.register(one.reg, swing, {})
    app._share_experiments(one.reg, two.reg, poi_cfg={})
    assert totem.state_of(two.reg) is state and poi.state_of(two.reg) is swing
    # (a media channel's and a graph node's params are its deck's patch's)
    assert {p.id for p in one.reg if not is_channel_id(p.id) and not is_node_param(p.id)} - {p.id for p in two.reg} == set()
    two.reg["totem.on"].set(True)
    assert state.on is True


# ---- every holder's pointer

def test_there_are_two_decks_every_pointer_starts_on_the_first_and_a_foreign_deck_is_refused(pointed):
    meta, one, two = pointed.meta, pointed.one, pointed.two
    assert meta.decks == (one, two)
    assert meta.on_air is one and meta.off_air is two and meta.panel is one
    assert meta.pointer("anything").deck is one
    assert all(p.deck is one for p in meta.pointers.values())
    with pytest.raises(ValueError, match="not one of its two"):
        meta.point("pad", SimpleNamespace())
    with pytest.raises(ValueError, match="not one of its two"):
        meta.point_panel(SimpleNamespace())
    assert meta.pointer("anything").deck is one and meta.panel is one


def test_each_holder_moves_on_its_own_and_undo_puts_it_back(pointed):
    meta, one, two = pointed.meta, pointed.one, pointed.two
    meta.point("pad", two)
    assert meta.pointer("pad").deck is two
    assert meta.pointer("pad2").deck is one and meta.pointer(DESK).deck is one
    assert meta.pointer(KEYS).deck is one and meta.pointer(MOUSE).deck is one
    assert meta.panel is one and meta.on_air is one and undo.installed() is one.undo
    assert meta.pointer("pad") is meta.pointer("pad")        # one per name: it outlasts a cable
    meta.point("pad", one)
    meta.point_panel(two)
    assert meta.panel is two and undo.installed() is two.undo
    assert all(p.deck is one for p in meta.pointers.values()) and meta.on_air is one
    told = []
    meta.on_panel.append(told.append)
    meta.point_panel(one)
    assert told == [one] and undo.installed() is one.undo


def test_the_keys_run_on_their_own_deck():
    """The frame's order is unchanged; the key rows are on the keys' deck,
    the pass stays on air."""
    log: list[str] = []
    h = _host(log)
    h.keys_pointer = Pointer(SimpleNamespace(router=Stub("keyed", log), reg=Stub("kreg", log)))
    assert app.frame(h, now=1.0, dt=1 / 60) is True
    want = ["keyed.keys" if s == "router.keys" else s for s in ORDER]
    assert log == want


# ---- copy on air to off air

def test_a_copy_carries_the_running_state_as_separate_objects(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    shape_of(one.view).ang = [100.5, -7.25, 3.0, 0.25, 9.0, 0.5]
    from hyperspace import framewords
    from hyperspace import graph as G

    spec = G.read_graph(framewords.FACTORY_SECTION)     # the faces pattern among its nodes
    one.loaded_patch.graph.land(spec, spec.to_json())
    have_instances(one)                                  # and an instancing node
    copies_of(one.view).phase, pattern_of(one.view).media_phase = 1.25, 2.5
    one.reg["pad.dial.left"].set(1)
    one.table.add(Binding("axis:LX", "shape.1.bright", "push", 0.5))
    assert meta.copy_on_air() == []
    assert shape_of(two.view).ang == shape_of(one.view).ang and shape_of(two.view).ang is not shape_of(one.view).ang
    assert copies_of(two.view).phase == 1.25 and pattern_of(two.view).media_phase == 2.5
    assert pattern_of(two.view) is not pattern_of(one.view)
    assert two.reg["pad.dial.left"].text() == "blend"
    assert two.reg["pad.dial.left"] is not one.reg["pad.dial.left"]
    look = one.reg.snapshot(part="patch")
    rows = [b.to_json() for b in one.table.routes()]
    two.reg["shape.1.bright"].set(0.1)
    two.table.remove(two.table.routes()[0])
    two.lfos.add()
    assert one.reg.snapshot(part="patch") == look
    assert [b.to_json() for b in one.table.routes()] == rows
    assert one.loaded_patch.current == two.loaded_patch.current


@pytest.mark.parametrize("other_row", [False, True])
def test_a_copy_after_a_chase_keeps_the_ledger_and_does_not_jump(rig, other_row):
    two = rig.two
    if other_row:                 # the deck copied onto had another row there
        two.table.add(Binding("axis:RX", "shape.1.bright", "push", 0.5))
        for _ in range(2):
            frame(rig)
    p = chased(rig)
    rig.meta.copy_on_air()
    q = two.reg[p.id]
    assert q._trim == p._trim and q.base == p.base
    for k in range(30):
        frame(rig)
        assert q.value == p.value, k


def test_a_copy_listens_to_the_band_the_deck_on_air_does_though_a_match_now_differs(rig):
    chain = rig.r.audio.controls().chain
    rig.one.table.set_tags([Tag("shape.1.bright", "audio:bass", depth=0.2)])
    (was,) = rig.one.table.heard()
    chain.set_band(1, f=5000.0)
    chain.set_band(0, f=90.0)
    assert rig.meta.copy_on_air() == []
    assert [d.table.heard()[0].source for d in (rig.one, rig.two)] == [was.source] * 2
    rig.two.table.rematch()
    assert rig.one.table.heard()[0].source == was.source != rig.two.table.heard()[0].source


def test_a_copy_leaves_the_shared_mirror(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    mirror = one.reg["hands.mirror"]
    assert two.reg["hands.mirror"] is mirror and part_of(mirror) == "shared_meta"
    mirror.set(1)
    was = mirror.base
    doc = one.loaded_patch.document("x")
    assert "hands.mirror" not in doc["values"]
    meta.copy_on_air()
    assert mirror.base == was


def test_a_copy_onto_an_empty_deck_leaves_no_undo_step(rig):
    meta, two = rig.meta, rig.two
    assert two.loaded_patch.current is None and not two.undo.stack
    meta.copy_on_air()
    for _ in range(90):
        frame(rig)
    assert two.loaded_patch.current == rig.one.loaded_patch.current
    assert not two.undo.stack and two.undo._open is None
    assert not two.undo.undo()
    assert two.loaded_patch.current == rig.one.loaded_patch.current


# ---- the dream worker's lend

def test_the_dream_worker_is_lent_once_across_a_fade_and_returned_once():
    f = fading()
    for x in np.linspace(0.0, 1.0, 101):
        f.mix.xfade = float(x)
        if x >= 0.5 + MIDDLE:
            f.pointer.deck = f.b
        f.fade.lend()
    assert f.dream.lent == ["reg b"]              # at LEND_AT, and never again
    assert f.fade.lent_to is f.b and f.fade.rest is f.b
    assert f.b.renderer.fx.dream_source is f.dream and f.a.renderer.fx.dream_source is None
    for x in np.linspace(1.0, 0.0, 101):          # and back the same way
        f.mix.xfade = float(x)
        if x <= 0.5 - MIDDLE:
            f.pointer.deck = f.a
        f.fade.lend()
    assert f.dream.lent == ["reg b", "reg a"]

    f = fading()                                  # a fade back short of the far end
    for x in [*np.linspace(0.0, 0.7, 50), *np.linspace(0.7, 0.0, 50)]:
        f.mix.xfade = float(x)
        if x >= 0.5 + MIDDLE:
            f.pointer.deck = f.b
        elif x <= 0.5 - MIDDLE:
            f.pointer.deck = f.a
        f.fade.lend()
    assert f.dream.lent == ["reg b", "reg a"]


@pytest.mark.parametrize("case", ["no dream coming in", "no node", "off", "fader at the bottom"])
def test_no_lend_without_a_dream_or_below_the_threshold(case):
    if case == "no dream coming in":
        f = fading(dreams=(True, False))
        for x in np.linspace(0.0, 0.98, 50):
            f.mix.xfade = float(x)
            if x >= 0.5 + MIDDLE:
                f.pointer.deck = f.b
            f.fade.lend()
        assert f.dream.lent == []
        return
    lent = []
    worker = SimpleNamespace(lend=lent.append)
    if case == "fader at the bottom":
        fade = fade_of([], 0.0, dream=worker)
        for k in (0.02, 0.0, 0.04, 0.0, 0.01):
            fade.mix.xfade = k
            fade.lend()
    else:
        fade = fade_of([], 1.0, dream=worker, dreams=case != "no node")
        fade.off_air.renderer.fx.state.values["dream.1"]["on"] = case != "off"
        fade.on_air.renderer.fx.dream_source = worker
        fade.lend()
    assert lent == [] and fade.on_air.renderer.fx.dream_source is worker


def test_the_lent_worker_dreams_from_a_clean_buffer():
    """`DreamWorker.lend` (dream.py): the knobs come with each picture (the
    effect's `dream.1.*`), the dream restarts on the new deck's frame, and
    nothing of the last deck's is published as the new deck's."""
    dream = pytest.importorskip("hyperspace.dream")
    pytest.importorskip("torch")
    from hyperspace.dreamhook import params_of

    held = params_of({"k": 0.5})
    w = dream.DreamWorker({"device": "cpu"}, step_fn=lambda rgb, gate, p: rgb, start=False)
    shape = (4, 4, 4)
    w.submit(np.full(shape, 255, dtype=np.uint8), 1, held)
    job = w._pending
    assert job.params["k"] == 0.5
    w._pending = None
    w._process(job)
    assert w.latest() is not None
    assert float(w.D.mean()) > 0.9
    w.submit(np.full(shape, 255, dtype=np.uint8), 2, held)
    stale = w._pending
    w.lend("reg b")
    assert w._pending is None and w.latest() is None
    w._process(stale)
    assert w.latest() is None                    # the last deck's frame publishes nothing
    # …nor one lent out from under it mid-step: the check is at the publish
    w.submit(np.full(shape, 255, dtype=np.uint8), 3, held)
    running, w._pending = w._pending, None
    step = w.step_fn

    def lent_mid_step(rgb, gate, p):
        w.lend("reg b")
        return step(rgb, gate, p)

    w.step_fn = lent_mid_step
    w._process(running)
    w.step_fn = step
    assert w.latest() is None
    w.submit(np.zeros(shape, dtype=np.uint8), 1, held)
    job = w._pending
    w._pending = None
    w._process(job)
    assert float(w.D.mean()) == 0.0              # afresh from the borrower's frame
    assert w.latest() is not None


# ---- media between the decks

class _Feed:
    timed = False
    kind = "syphon"
    status = "ok"
    duration = 0.0
    audio = None

    def __init__(self):
        self.polls = 0

    def open(self):
        pass

    def close(self):
        pass

    def gl_poll(self):
        self.polls += 1
        if self.polls > 1:
            return None         # as a Syphon feed asked twice: no new frame
        return MediaFrame(np.zeros((2, 2, 4), dtype=np.uint8), 0.0, self.polls)


def test_media_starts_the_frame_polls_the_deck_not_heard_first_and_plays_only_on_air():
    log: list[tuple[str, bool]] = []
    src = SimpleNamespace(begin_frame=lambda: None)

    def chans(name):
        return SimpleNamespace(sources=src, drop_sources=lambda: None,
                               poll=lambda dt, now, heard: log.append((name, heard)))

    a, b = chans("a"), chans("b")
    io = app.MediaIO(SimpleNamespace(stop=lambda: None), a)
    io.off_air.append(b)
    io.poll(DT, 1.0)
    assert log == [("b", False), ("a", True)]     # nothing asks: the first; the silent one first
    log.clear()
    io.heard = lambda: b
    io.poll(DT, 1.0)
    assert log == [("a", False), ("b", True)]

    events: list[str] = []
    state = SimpleNamespace(sources=SimpleNamespace(begin_frame=lambda: events.append("begin")),
                            poll=lambda dt, now, heard: events.append(f"on air {heard}"),
                            close=lambda: None)
    other = SimpleNamespace(poll=lambda dt, now, heard: events.append(f"off air {heard}"),
                            drop_sources=lambda: events.append("drop"))
    io = app.MediaIO(SimpleNamespace(stop=lambda: None), state)
    io.off_air.append(other)
    io.poll(DT, 1.0)
    assert events == ["begin", "off air False", "on air True"]


def test_each_channel_is_read_once_a_frame_for_both_decks():
    feed = _Feed()
    src = MediaSources(opener=lambda sid, resolver: feed)
    one, two = Channels(sources=src, letters=EIGHT), Channels(sources=src, letters=EIGHT)
    for c in (one, two):
        c.channels["a"].source = feed
    src.begin_frame()
    got = one.frame("a")
    assert got is not None and two.frame("a") is got and one.frame("a") is got
    assert feed.polls == 1
    src.begin_frame()                   # the next frame asks again
    one.frame("a")
    assert feed.polls == 2


def test_a_deck_off_air_feeds_the_mixer_nothing_and_lets_its_soundtrack_go():
    fed = []
    src = MediaSources()
    src.mixer = SimpleNamespace(feed=lambda voices, asked: fed.append(asked), close=lambda b: True)
    src._mixer = lambda: src.mixer
    Channels(sources=src, letters=EIGHT).poll(DT, 1.0, heard=False)
    assert fed == []
    Channels(sources=src, letters=EIGHT).poll(DT, 1.0)
    assert fed == [False]

    # the deck left does not decode on, and turning play-audio off on the other
    # deck cannot strand it silent on return
    m, _, _ = media_rig("shared:a.mp4")
    ch = m.channels["a"]
    ch.play_audio = True
    m.poll(DT, 0.0)
    t = track(m, "a")
    assert (t.enables, t.disables) == (1, 0) and ch.heard is t
    m.poll(DT, 0.1, heard=False)
    assert ch.heard is None and m.drain(2.0)
    assert (t.enables, t.disables) == (1, 1)
    m.poll(DT, 0.2, heard=False)
    assert m.drain(2.0) and (t.enables, t.disables) == (1, 1)    # once
    m.poll(DT, 0.3)
    assert ch.heard is t and (t.enables, t.disables) == (2, 1)


# ---- undo and the fractal dive

def test_undoing_a_camera_step_inside_a_fractal_takes_its_framing_back(tmp_path):
    r = boot(tmp_path / "home")
    settle = math.ceil(undo.SETTLE_S / DT) + 3
    dive = shape_of(r.view).dive

    def frames(n=settle):
        for _ in range(n):
            r.t += DT
            r.clock.tick(r.t)
            r.undo.tick(r.t)
            feed(r.router, r.chain)
            r.router.modulate(DT, r.t)
            r.reg.apply()

    def framed(*xs):
        dive.frame = np.array(xs, dtype=np.float64)

    frames()
    framed(0.1, 0.2, 0.0, 0.0)
    frames()
    pan = r.reg["shape.1.position.x"]
    was = pan.base

    # a pan made inside the fractal moves the framing; its undo takes both back
    pan.set(0.4)
    framed(0.5, 0.6, 0.0, 0.0)
    frames()
    assert r.undo.undo()
    assert pan.base == was
    np.testing.assert_array_equal(dive.frame, [0.1, 0.2, 0.0, 0.0])

    # an edit that is not the camera's leaves the framing where the performer put it
    framed(0.7, 0.8, 0.0, 0.0)
    frames()
    bright = r.reg["shape.1.bright"]
    bright_was = bright.base
    bright.set(0.3)
    frames()
    framed(0.9, 0.1, 0.0, 0.0)
    assert r.undo.undo()
    assert bright.base == bright_was
    np.testing.assert_array_equal(dive.frame, [0.9, 0.1, 0.0, 0.0])

    # within one life the dive's own motion since the step is kept on the undone
    # camera; across a load or another shape (the dive starts over) the camera
    # goes back exactly as it was
    for starts_over in (False, True):
        framed(0.1, 0.2, 0.0, 0.0)
        pan.set(-0.3)
        frames()
        kept = pan.base
        pan.set(0.8)
        frames()
        dive.path.append(3)                     # the dive moved on a cell
        pan.follow(pan.value + 0.1)             # and wrote the camera another way
        frames()
        if starts_over:
            lives = dive.lives
            dive.reset()
            assert dive.lives == lives + 1
            frames()
        assert r.undo.undo()
        if starts_over:
            assert pan.base == kept
            np.testing.assert_array_equal(dive.frame, [0.1, 0.2, 0.0, 0.0])
            assert dive.seen is None
        else:
            assert pan.base == pytest.approx(kept + 0.1, abs=1e-9)
