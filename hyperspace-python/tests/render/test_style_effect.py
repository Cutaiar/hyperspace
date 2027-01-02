"""The Style effect: both pictures go to its worker with no GL call that waits,
its answer is shown over the picture it was drawn from, and the knobs its shader
has act at once. The worker is a process: what it draws comes back upright, and
an error or a death is said and costs the frame nothing."""

from __future__ import annotations

import time
from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.graph_faces import _faces, _fbo, _px
from support.style_effect import Fake, missing, swap

from hyperspace import app, fx, gpu, pairhook, stylehook
from hyperspace import graph as G
from hyperspace.deck import Fade, styles
from hyperspace.fx import FxState
from hyperspace.stylework import StyleWorker

RED, BLUE = {"hue": 0.0}, {"hue": 2 / 3}
SIZE = (64, 48)


def _section(styles=1, aux=True):
    nodes = [{"kind": "effect", "file": "colour"}, {"kind": "effect", "file": "colour", "instance": 2}]
    wires = []
    image = "colour.1.slot.1"
    for n in range(1, styles + 1):
        nodes.append({"kind": "effect", "file": "style", **({"instance": n} if n > 1 else {})})
        wires.append({"from": image, "to": f"style.{n}.slot.1.image"})
        if aux:
            wires.append({"from": "colour.2.slot.1", "to": f"style.{n}.slot.1.aux"})
        image = f"style.{n}.slot.1"
    return {"frame": "wired", "nodes": nodes, "wires": [*wires, {"from": image, "to": "output.1.image"}]}


def _rig(ctx, source, **section):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    spec = G.read_graph(_section(**section), effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    r.fx.style_source = source
    r.fx.state.set_node_counts({"colour": 2, "style": section.get("styles", 1)})
    values = r.fx.state.values
    for name, hue in (("colour.1", RED), ("colour.2", BLUE)):
        values[name].update({"on": True, "saturation": 1.0, "value": 1.0, **hue})
    for n in range(1, section.get("styles", 1) + 1):
        values[f"style.{n}"].update({"on": True, "reach": 1.0})
    return r


def _draw(ctx, r, i, size=SIZE):
    from hyperspace.outputs import OutputDraw, Switches

    v = OutputDraw(Switches(), size, target=_fbo(ctx, *size))
    r.draw_outputs(_faces(), *size, 1.0, [v], t_now=1.0 + i / 60)
    assert ctx.error == "GL_NO_ERROR"
    ctx.finish()
    gpu.tick_frame()
    return _px(v.target)[size[1] // 2, size[0] // 2].astype(int)


def _until(ctx, r, done, frames=12):
    for i in range(frames):
        got = _draw(ctx, r, i)
        if done(got):
            return got
    raise AssertionError(f"never: {got}, {r.fx.said}")


def is_red(p):
    return p[0] > 250 and p[1] < 5 and p[2] < 5


def is_green(p):
    return p[1] > 250 and p[0] < 5 and p[2] < 5


@pytest.mark.slow
def test_the_worker_gets_both_pictures_and_its_answer_is_shown(ctx):
    fake = Fake()
    r = _rig(ctx, fake)
    r.fx.state.values["style.1"].update({"marks": 1.5, "medium": 0.25, "fine": 1.5, "steady": 0.7,
                                         "freeze": 1, "quality": 2})
    assert is_red(_draw(ctx, r, 0)) and not fake.jobs        # read, not waited for: the picture passes
    _until(ctx, r, is_green)
    base, patch, job = fake.jobs[0]
    assert base.shape == (SIZE[1], SIZE[0], 4) and patch.shape == (SIZE[0], SIZE[0], 4)
    assert (base[..., 0] > 250).all() and (base[..., 2] < 5).all()
    assert (patch[..., 2] > 250).all() and (patch[..., 0] < 5).all()
    assert {k: job[k] for k in ("marks", "medium", "fine", "steady", "freeze", "quality")} == {
        "marks": 1.5, "medium": 0.25, "fine": 1.5, "steady": 0.7, "freeze": True, "quality": "high"}
    assert r.fx.said["style.1"] == "64×48 · fake"


@pytest.mark.slow
def test_nothing_is_read_while_the_worker_is_busy(ctx):
    fake = Fake(free=False)
    r = _rig(ctx, fake)
    for i in range(4):
        _draw(ctx, r, i)
    assert fake.jobs == [] and r.fx.style.read.packs == 0
    fake.free = True
    _until(ctx, r, is_green)


@pytest.mark.slow
def test_colour_light_and_reach_act_with_no_new_picture(ctx):
    fake = Fake(rgba=(255, 255, 255, 0))                # white, on a picture of no detail
    r = _rig(ctx, fake)
    v = r.fx.state.values["style.1"]
    _until(ctx, r, lambda p: p.min() > 250)
    fake.free = False
    jobs = len(fake.jobs)
    v.update(colour=0.0, light=0.0)
    assert is_red(_draw(ctx, r, 20))                    # the picture's own
    v.update(colour=1.0)
    grey = _draw(ctx, r, 21)
    assert np.ptp(grey[:3]) < 4 and 70 < grey[0] < 82          # its light, the patch's (no) colour
    v.update(light=1.0, reach=0.5)
    assert is_red(_draw(ctx, r, 22))                    # nothing there to redraw
    assert len(fake.jobs) <= jobs + 1


@pytest.mark.slow
def test_the_answer_is_shown_over_the_picture_it_was_drawn_from(ctx):
    fake = Fake()
    r = _rig(ctx, fake)
    v = r.fx.state.values["style.1"]
    v.update(colour=0.0, light=0.0)
    _until(ctx, r, lambda p: r.fx.style is not None and r.fx.style.shown > 0)
    fake.free = False
    for i in range(3):
        _draw(ctx, r, 20 + i)                           # whatever was on its way has landed
    r.fx.state.values["colour.1"]["hue"] = 1 / 3        # the picture is green now
    assert is_red(_draw(ctx, r, 30))
    v["on"] = False
    assert is_green(_draw(ctx, r, 31))


@pytest.mark.slow
def test_with_no_worker_or_no_patch_the_picture_passes_through_said(ctx):
    r = _rig(ctx, None)
    assert is_red(_draw(ctx, r, 0)) and r.fx.said["style.1"] == pairhook.NO_WORKER.format(file="style")
    fake = Fake()
    r = _rig(ctx, fake, aux=False)
    for i in range(4):
        assert is_red(_draw(ctx, r, i))
    assert r.fx.said["style.1"] == pairhook.NO_AUX and not fake.jobs


@pytest.mark.slow
def test_one_live_style_a_second_passes_through_said(ctx):
    fake = Fake()
    r = _rig(ctx, fake, styles=2)
    _until(ctx, r, is_green)
    assert r.fx.said["style.2"] == pairhook.ONE_LIVE.format(file="style", holder="style.1")
    r.fx.state.values["style.1"]["on"] = False
    _until(ctx, r, lambda p: "fake" in r.fx.said["style.2"])
    assert r.fx.style.node == "style.2"


@pytest.mark.slow
def test_one_with_no_patch_leaves_the_worker_to_the_next(ctx):
    fake = Fake()
    r = _rig(ctx, fake, styles=2)
    _until(ctx, r, is_green)
    spec = G.read_graph({**(s := _section(styles=2)), "wires": [w for w in s["wires"] if w["to"] != "style.1.slot.1.aux"]},
                        effects=set(FxState().specs))
    r.wiring = spec.wiring()
    _until(ctx, r, lambda p: "fake" in r.fx.said["style.2"])
    assert r.fx.said["style.1"] == pairhook.NO_AUX and r.fx.style.node == "style.2"


# ---- one pass, as a graph's node asks for it

GREY = (100, 100, 100)


@pytest.fixture
def passes(ctx):
    """`draw(slot, colour)`: the pass over a flat picture, and the middle of what it drew."""
    chain = fx.FxChain(ctx, FxState())
    chain.style_source = Fake()
    chain.state.nodes["style.1"].update({"on": True, "reach": 1.0})
    pictures = {c: ctx.texture(SIZE, 4, bytes((*c, 255)) * (SIZE[0] * SIZE[1])) for c in ((255, 0, 0), (0, 0, 255), GREY)}
    dst = ctx.framebuffer([ctx.texture(SIZE, 4)])
    at = [0.0]

    def draw(colour=(255, 0, 0), slot="style.1.slot.1", tick=True):
        at[0] += 1 / 60
        if tick:
            chain.tick()
        chain.run_one("style.1", pictures[colour], dst, at[0], opaque=1, aux=pictures[(0, 0, 255)], slot=slot)
        ctx.finish()
        gpu.tick_frame()
        return np.frombuffer(dst.read(components=3), np.uint8).reshape(SIZE[1], SIZE[0], 3)[20, 30].astype(int)

    draw.chain = chain
    return draw


def _passes_until(draw, done, **kw):
    for _ in range(12):
        if done(got := draw(**kw)):
            return got
    raise AssertionError(f"never: {got}")


@pytest.mark.slow
def test_part_way_down_its_mix_lays_over_the_picture_it_was_drawn_from(passes):
    passes.chain.state.nodes["style.1"]["mix"] = 0.5
    _passes_until(passes, lambda p: p[1] > 100)
    passes.chain.style_source.free = False
    for _ in range(3):
        passes()
    assert abs(passes(colour=(0, 0, 255)) - [128, 128, 0]).max() <= 2       # red's, though the picture is blue now


@pytest.mark.slow
def test_a_nodes_other_slot_shows_its_own_picture(passes):
    _passes_until(passes, lambda p: p[1] > 250)
    assert is_green(passes()) and list(passes((0, 0, 255), "style.1.slot.2", tick=False)) == [0, 0, 255]
    assert "fake" in passes.chain.said["style.1"]


@pytest.mark.slow
def test_a_picture_that_passes_through_is_not_blended_with_itself(passes):
    for blend in (1, 2, 3):
        passes.chain.state.nodes["style.1"]["blend"] = blend
        passes()
        assert list(passes(GREY, "style.1.slot.2", tick=False)) == list(GREY)
    passes.chain.style_source = None
    passes.chain.tick()
    assert list(passes(GREY, "style.1.slot.2")) == list(GREY)


@pytest.mark.slow
def test_a_hot_reload_takes_no_answer_from_before_it(passes):
    _passes_until(passes, lambda p: p[1] > 250)
    passes.chain.on_reload()
    passes.chain.style_source.free = False
    for _ in range(3):
        assert list(passes()) == [255, 0, 0]
    passes.chain.style_source.free = True
    _passes_until(passes, lambda p: p[1] > 250)


@pytest.mark.slow
def test_a_patch_load_starts_it_afresh(passes):
    _passes_until(passes, lambda p: p[1] > 250)
    was = passes.chain.style_source.jobs[-1][2]["since"]
    stylehook.forget(passes.chain)
    assert list(passes()) == [255, 0, 0]
    _passes_until(passes, lambda p: p[1] > 250)
    assert passes.chain.style_source.jobs[-1][2]["since"] > was       # the worker's: a new run of pictures


@pytest.mark.slow
def test_a_style_turned_off_lets_go_of_what_it_kept_on_the_gpu(ctx):
    r = _rig(ctx, Fake())
    _until(ctx, r, is_green)
    r.fx.state.values["style.1"]["on"] = False
    for i in range(3):
        _draw(ctx, r, 20 + i)
    assert r.fx.style.holder is None and not r.fx.style.bases and r.fx.style.result is None


def test_a_large_picture_is_handed_over_small():
    assert pairhook.work_size((1920, 1080)) == (1280, 720)
    assert pairhook.work_size((1080, 1920)) == (720, 1280)
    assert pairhook.work_size((640, 360)) == (640, 360)


def test_the_strip_is_knobs_in_sections_with_the_set_up_folded():
    spec = FxState().files["style"]
    rows = {s["title"]: s for s in fx.sections(spec)}
    assert list(rows) == ["Look", "Time", "Setup"] and rows["Setup"]["folded"]
    assert all(p.knob or p.choices for p in spec.params)


# ---- the worker's process

def _job(run=0, **knobs):
    return {"size": (8, 6), "side": 4, "since": run, "marks": 1.0, "medium": 1.0, "fine": 1.0,
            "steady": 0.5, "freeze": False, "quality": "normal", **knobs}


def _pixels():
    """A black picture, 8 × 6, and above it a patch, 4 × 4, of 200s."""
    a = np.zeros((10, 8, 4), np.uint8)
    a[6:, :4] = 200
    return a.tobytes()


def _wait(done, timeout=20.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if got := done():
            return got
        time.sleep(0.01)
    raise AssertionError("timed out")


@pytest.fixture
def worker(tmp_path):
    made = []

    def make(fn=swap):
        made.append(StyleWorker({"weights_dir": str(tmp_path)}, make=fn))
        return made[-1]

    yield make
    for w in made:
        w.close()


@pytest.mark.slow
def test_a_picture_comes_back_drawn_and_the_right_way_up(worker):
    w = worker()
    assert w.starts == 0 and w.ready() and w.latest() is None      # nothing runs until a picture
    w.submit(_pixels(), 7, _job())
    out, index = _wait(w.latest)
    assert index == 7 and out.shape == (6, 8, 4)
    assert (out[3:, 1:] == 200).all() and (out[:3] == 0).all()     # GL's rows run up: the top half is last
    assert w.words().endswith("ms a picture on the CPU") and w.starts == 1


@pytest.mark.slow
def test_an_error_is_said_and_the_next_picture_clears_it(worker, monkeypatch):
    monkeypatch.setattr("hyperspace.stylework.RETRY_S", 0.0)
    w = worker()
    w.submit(_pixels(), 1, _job(marks=2))
    _wait(lambda: w.error)
    assert w.words() == "ValueError: no such marks"
    w.submit(_pixels(), 2, _job())
    assert _wait(w.latest)[1] == 2
    assert not w.error and w.starts == 1


@pytest.mark.slow
def test_a_process_that_dies_is_said_and_started_again(worker, monkeypatch):
    monkeypatch.setattr("hyperspace.stylework.RETRY_S", 0.0)
    w = worker()
    w.submit(_pixels(), 1, _job(fine=0))
    _wait(lambda: w.error)
    assert "stopped" in w.words()
    w.submit(_pixels(), 2, _job())
    assert _wait(w.latest)[1] == 2 and w.starts == 2


@pytest.mark.slow
def test_a_missing_torch_is_said_with_what_to_run_and_waits_before_it_tries_again(worker):
    w = worker(missing)
    w.submit(_pixels(), 1, _job())
    _wait(lambda: w.error)
    assert w.words() == "torch is not installed: run `uv sync`, then launch with `uv run hyperspace`"
    assert not w.ready()


@pytest.mark.slow
def test_lent_to_another_deck_it_forgets_the_last_ones_pictures(worker):
    w = worker()
    w.submit(_pixels(), 1, _job())
    out, _ = _wait(w.latest)
    runs = out[-1, 0, 0]
    w.lend("reg b")
    assert w.latest() is None
    w.submit(_pixels(), 2, _job())
    out, _ = _wait(w.latest)
    assert out[-1, 0, 0] == runs + 1


def test_the_newest_picture_wins_and_a_closed_worker_takes_none(worker):
    w = worker()
    w._thread = NS(ident=1, join=lambda s: None)         # a thread that never wakes
    w.submit(b"", 1, _job())
    assert not w.ready()
    w.submit(b"", 2, _job())
    assert w._pending[1] == 2 and w.drops == 1
    w.close()
    w.submit(b"", 3, _job())
    assert w._pending is None and not w.ready()


def test_a_relative_weights_folder_is_in_the_library_home(monkeypatch, tmp_path):
    monkeypatch.setattr("hyperspace.library.home", lambda: tmp_path)
    for said, got in (("", "weights"), ("models", "models"), ("/elsewhere", "/elsewhere")):
        assert StyleWorker({"weights_dir": said}).cfg["weights_dir"] == str(tmp_path / got)


# ---- the app and the decks

def test_the_worker_is_made_with_the_app_unless_it_is_off(monkeypatch, tmp_path):
    assert app._open_style({}) is None and app._open_style({"style": {"enabled": False}}) is None
    w = app._open_style({"style": {"enabled": True, "weights_dir": str(tmp_path)}})
    assert isinstance(w, StyleWorker) and w.starts == 0
    w.close()


def test_a_fade_lends_the_style_worker_and_leaves_the_dreams_alone():
    def deck(name, files):
        effects = [NS(name=f"{f}.1", file=f) for f in files]
        wires = [G.Wire("scene", f"{f}.1.slot.1.aux") for f in files]
        return NS(reg=f"reg {name}", graph=NS(spec=NS(effects=effects, wires=wires)),
                  renderer=NS(fx=NS(dream_source=None, style_source=None,
                                    state=NS(values={f"{f}.1": {"on": True, "mix": 1.0} for f in files}))))

    class Worker:
        def __init__(self):
            self.lent = []

        def lend(self, reg):
            self.lent.append(reg)

    a, b = deck("a", ["dream"]), deck("b", ["style"])
    dream, style, mix = Worker(), Worker(), NS(xfade=0.0)
    a.renderer.fx.dream_source, a.renderer.fx.style_source = dream, style
    fade = Fade(a, b, mix, None, dream=dream, style=style)
    assert styles(b) and not styles(a)
    fade.lend()
    mix.xfade = 0.5
    b.renderer.fx.state.values["style.1"]["mix"] = 0.0      # it would sit idle there
    fade.lend()
    b.renderer.fx.state.values["style.1"]["mix"] = 1.0
    wires, b.graph.spec.wires = b.graph.spec.wires, []      # nor has it a patch
    fade.lend()
    assert style.lent == []
    b.graph.spec.wires = wires
    fade.lend()
    assert style.lent == ["reg b"] and dream.lent == []
    assert b.renderer.fx.style_source is style and a.renderer.fx.style_source is None
    assert a.renderer.fx.dream_source is dream
    mix.xfade = 0.0
    fade.lend()
    assert style.lent == ["reg b", "reg a"] and a.renderer.fx.style_source is style
