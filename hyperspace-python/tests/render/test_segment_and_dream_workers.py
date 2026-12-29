"""The segment and dream workers never block the frame: submit copies and
returns, the latest wins, an error is said and never raised, a missing
library is a worker that makes nothing and says why, and close joins within
its timeout. The dream effect reads back only when its worker is ready."""

from __future__ import annotations

import sys
import threading
import time

import numpy as np
import pytest
from support.dream_effect import Fake
from support.faces_view import faces_view
from support.graph_faces import _faces, _fbo, _px

from hyperspace import config, dreamhook, segment
from hyperspace import graph as G
from hyperspace.dreamhook import params_of
from hyperspace.fx import FxState
from hyperspace.view import RESIZE_SIDES, SHAPE, ResizeState, ShapeState, orientation_of

# ---------------------------------------------------------------- the dream worker's helpers


def blob(h, w, level=200):
    """A frame with one bright block on a clear ground, rows bottom-up like
    GL, premultiplied: the alpha (the gate) is the block's coverage."""
    f = np.zeros((h, w, 4), np.uint8)
    f[h // 3: 2 * h // 3, w // 3: 2 * w // 3, :3] = level
    f[h // 3: 2 * h // 3, w // 3: 2 * w // 3, 3] = 255
    return f


def wait_for(fn, timeout=10.0):
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.002)
    raise AssertionError("timed out")


@pytest.fixture
def dream_mod():
    pytest.importorskip("torch")
    from hyperspace import dream

    return dream


def make_worker(dream_mod, step_fn=None, **kw):
    cfg = {"enabled": True, "device": kw.pop("device", "auto")}
    return dream_mod.DreamWorker(cfg, step_fn=step_fn, **kw)


def identity(rgb, gate, params):
    return rgb


# ---------------------------------------------------------------- the dream effect's helpers


def wired(*pairs, nodes=("colour", "dream"), others=()):
    return {"frame": "wired",
            "nodes": [{"kind": "effect", "file": n} for n in nodes] + list(others),
            "wires": [{"from": a, "to": b} for a, b in pairs]}


DREAM = wired(("colour.1.slot.1", "dream.1.slot.1.image"), ("dream.1.slot.1", "output.1.image"))


def _rig(ctx, section=DREAM, source=None, values=None):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    spec = G.read_graph(section, effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    r.fx.dream_source = source
    r.fx.state.values["colour.1"].update({"on": True, "hue": 0.0, "saturation": 1.0,
                                       "value": 1.0})
    r.fx.state.values["dream.1"]["on"] = True
    for name, v in (values or {}).items():
        r.fx.state.values[name if "." in name else f"{name}.1"].update(v)
    return r


def _draw(ctx, r, t, size=(32, 24)):
    from hyperspace.outputs import OutputDraw, Switches

    v = OutputDraw(Switches(), size, target=_fbo(ctx, *size))
    r.draw_outputs(_faces(), *size, 1.0, [v], t_now=t)
    assert ctx.error == "GL_NO_ERROR"
    return _px(v.target)[size[1] // 2, size[0] // 2]


# ---------------------------------------------------------------- the segment worker's helpers


class Gate(segment.Backend):
    """A backend that holds each run until let go, and counts its calls."""

    name = "gate"

    def __init__(self, fail_on: set[int] | None = None):
        self.go = threading.Event()
        self.started = threading.Event()
        self.seen: list[int] = []
        self.opened = self.closed = 0
        self.fail_on = fail_on or set()

    def open(self) -> None:
        self.opened += 1

    def run(self, frame, quality="fast"):
        self.started.set()
        assert self.go.wait(5.0)
        v = int(frame[0, 0, 0])
        self.seen.append(v)
        if v in self.fail_on:
            raise RuntimeError(f"bad frame {v}")
        h, w = frame.shape[:2]
        return np.full((h // 2, w // 2), v, np.uint8)

    def close(self) -> None:
        self.closed += 1


def _frame(v: int, w: int = 8, h: int = 6) -> np.ndarray:
    return np.full((h, w, 4), v, np.uint8)


def _synthetic(w: int = 640, h: int = 360) -> np.ndarray:
    """A synthetic frame — a light figure-ish block on a dark ground — never a camera's."""
    f = np.full((h, w, 4), 30, np.uint8)
    f[..., 3] = 255
    f[h // 6: h, w // 3: 2 * w // 3, :3] = 200
    return f


# ---------------------------------------------------------------- the dream worker


@pytest.mark.slow
def test_a_dream_that_fails_says_why_and_the_frame_goes_on(dream_mod, tmp_path, monkeypatch):
    torch = pytest.importorskip("torch")
    # No weights and no way to get them: the status says so, nothing is
    # published, and the worker stays alive.
    cfg = {"enabled": True, "weights_dir": str(tmp_path)}
    monkeypatch.setattr(dream_mod, "load_state",
                        lambda arch, wd: (_ for _ in ()).throw(OSError("offline")))
    w = dream_mod.DreamWorker(cfg)
    try:
        layer0 = params_of({"layer": 0})
        w.submit(blob(32, 48), 1, layer0)
        assert w.drain(10.0)
        assert w.latest() is None and w.net is None
        assert "no conv2_2" in w.status() and "offline" in w.error
        # not retried every frame; a layer change is
        w.submit(blob(32, 48), 2, layer0)
        assert w.drain(5.0) and w.stats()["alive"]
    finally:
        w.close()

    # a NaN answer resets the buffer once; later pictures are finite
    calls = []

    def poison(rgb, gate, params):
        calls.append(1)
        if len(calls) == 2:
            return rgb * float("nan")
        return rgb

    w = make_worker(dream_mod, poison)
    try:
        h, wd = 32, 48
        for i in range(1, 4):
            w.submit(blob(h, wd), i)
            assert w.drain(5.0)
        assert w.nan_resets == 1 and w.calls == 2
        assert bool(torch.isfinite(w.D).all())
        pixels, idx = w.latest()
        assert idx == 3 and np.isfinite(pixels).all()
        assert "1 nan reset" in w.status()
        # its rate is the jobs it finished in the last second; none since, none a second
        assert w.stats()["hz"] == 3.0
        w._times = type(w._times)(((t - 2 * dream_mod.HISTORY, ms) for t, ms in w._times),
                                  maxlen=w._times.maxlen)
        assert w.stats()["hz"] == 0.0
    finally:
        w.close()


@pytest.mark.slow
def test_an_off_dream_submits_nothing_and_passes_through(ctx):
    fake = Fake()
    r = _rig(ctx, source=fake, values={"dream": {"on": False}})
    got = _draw(ctx, r, 1.0)
    _draw(ctx, r, 1.1)
    assert fake.jobs == [] and got[0] == 255 and got[1] < 3


# ---------------------------------------------------------------- the segment worker


def test_a_worker_that_cannot_run_makes_nothing_and_says_why(monkeypatch):
    # a backend that will not open is said, with no matte
    class Broken(segment.Backend):
        name = "broken"

        def open(self):
            raise ImportError("no such framework")

    w = segment.SegmentWorker(Broken())
    try:
        w.submit(_frame(1), 1)
        assert w.drain()
        assert w.said() == "broken would not open: ImportError: no such framework"
        assert w.latest() is None
    finally:
        w.close()

    # a reason string is a worker that makes nothing and says why
    w = segment.SegmentWorker("Vision is not installed")
    assert not w.alive and not w.wants()
    w.submit(_frame(1), 1)
    assert w.latest() is None and w.said() == "Vision is not installed"
    w.close()

    # a missing library is said in words
    monkeypatch.setattr(segment, "_have", lambda m: False)
    assert segment.pick_backend({"backend": "vision"}) == segment.VISION_MISSING
    assert segment.pick_backend({"backend": "torch"}) == segment.TORCH_MISSING
    assert segment.pick_backend({}) == segment.TORCH_MISSING      # auto, nothing there
    assert "one of" in segment.pick_backend({"backend": "coreml"})
    monkeypatch.setattr(segment, "_have", lambda m: True)
    assert isinstance(segment.pick_backend({"backend": "torch"}), segment.TorchBackend)
    assert isinstance(segment.pick_backend({"backend": "vision"}), segment.VisionBackend)
    auto = segment.pick_backend({"backend": "auto"})
    assert isinstance(auto, segment.VisionBackend if sys.platform == "darwin"
                      else segment.TorchBackend)
    # (found, not loaded: picking imports nothing)
    w = segment.make_worker({"backend": "vision"}, "segment.2")
    assert w.name == "segment.2" and w.backend_name == "Vision"
    w.close()


def test_an_error_is_said_and_the_next_result_clears_it():
    b = Gate(fail_on={2})
    b.go.set()
    w = segment.SegmentWorker(b)
    try:
        w.submit(_frame(2), 1)
        assert w.drain()
        assert w.errors == 1 and "bad frame 2" in w.error
        assert w.said() == "gate: RuntimeError: bad frame 2"
        assert w.alive                         # the worker outlives a bad frame
        w.submit(_frame(4), 2)
        assert w.drain()
        assert w.error == "" and w.latest()[1] == 2
    finally:
        w.close()


def test_latest_wins_and_drops_are_counted():
    b = Gate()
    w = segment.SegmentWorker(b, name="t")
    try:
        assert w.latest() is None and w.said() == "waiting for gate fast"
        w.submit(_frame(1), 1)
        assert b.started.wait(2.0)           # 1 is running …
        w.submit(_frame(2), 2)                # … 2 waits …
        assert not w.wants()
        w.submit(_frame(3), 3)                # … and is dropped for 3
        assert w.drops == 1
        b.go.set()
        assert w.drain()
        assert b.seen == [1, 3]
        mask, index, size = w.latest()
        assert index == 3 and size == (4, 3) and mask.shape == (3, 4) and (mask == 3).all()
        assert w.results == 2 and b.opened == 1
        assert w.said().startswith("4×3 · gate fast · a frame or two late · ")
    finally:
        w.close()


def test_stop_never_waits_and_the_backend_closes_on_its_thread():
    """`stop` (the frame thread's, for a removed node) returns at once even
    mid-run; the thread ends after that run and closes the backend itself;
    `close(timeout)` waits at most its timeout."""
    b = Gate()
    w = segment.SegmentWorker(b)
    w.submit(_frame(1), 1)
    assert b.started.wait(2.0)
    t0 = time.perf_counter()
    w.stop()
    w.close(0.0)
    assert time.perf_counter() - t0 < 0.05 and w.alive and b.closed == 0
    b.go.set()
    w.close(2.0)
    assert not w.alive and b.closed == 1


def test_submit_copies_the_frame_and_never_waits():
    b = Gate()
    w = segment.SegmentWorker(b)
    try:
        f = _frame(5)
        t0 = time.perf_counter()
        w.submit(f, 1)
        f[...] = 9                             # the caller's array is its own again
        assert time.perf_counter() - t0 < 0.05
        b.go.set()
        assert w.drain()
        assert b.seen == [5]
        # (a rows-reversed view — the readback's — is copied as it reads)
        w.submit(_frame(7)[::-1], 2)
        assert w.drain() and b.seen[-1] == 7
    finally:
        w.close()


@pytest.mark.slow
def test_the_thread_sleeps_until_a_submit_and_close_joins_within_a_second():
    b = Gate()
    b.go.set()
    w = segment.SegmentWorker(b, name="sleepy")
    assert w._thread.name == "segment-sleepy"
    time.sleep(0.05)
    assert b.opened == 0 and b.seen == []     # nothing submitted: nothing opened or run
    t0 = time.perf_counter()
    w.close()
    assert time.perf_counter() - t0 < segment.CLOSE_S
    assert not w.alive
    w.submit(_frame(1), 1)                     # closed: a submit is ignored
    assert w.latest() is None
    # … and one closed mid-run is joined within the second too
    b2 = Gate()
    w2 = segment.SegmentWorker(b2)
    w2.submit(_frame(1), 1)
    assert b2.started.wait(2.0)
    t0 = time.perf_counter()
    w2.close()
    assert time.perf_counter() - t0 < segment.CLOSE_S + 0.1
    b2.go.set()


@pytest.mark.slow
@pytest.mark.live
def test_torch_runs_once_on_a_synthetic_frame():
    b = segment.pick_backend({"backend": "torch"})
    assert isinstance(b, segment.TorchBackend), b
    w = segment.SegmentWorker(b)
    try:
        w.submit(_synthetic(), 1)
        # (well under the 120 s per-test timeout, which starts after the live
        # lock's wait: a slow MPS fails here by name, not as a killed worker)
        assert w.drain(60.0), "torch gave no matte within 60 s"
        assert w.error == "", w.error
        mask, index, size = w.latest()
        assert index == 1 and size == (427, 240) and mask.shape == (240, 427)
        assert mask.dtype == np.uint8 and 0 <= int(mask.min()) <= int(mask.max()) <= 255
        # a second worker shares the one model
        b2 = segment.TorchBackend()
        b2.open()
        assert b2.net is b.net
    finally:
        w.close()


@pytest.mark.slow
@pytest.mark.live
@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision is macOS only")
def test_vision_frees_each_jobs_memory():
    """Three hundred Vision jobs on the worker's thread leave the process's
    memory where it was (without the pool a job leaks ~1 MB;
    the slack allowed here is a tenth of that)."""
    import resource

    b = segment.pick_backend({"backend": "vision"})
    assert isinstance(b, segment.VisionBackend), b
    w = segment.SegmentWorker(b)
    frame = _synthetic()
    try:
        w.submit(frame, 0)
        assert w.drain(30.0) and w.error == "", w.error        # (the model loaded)
        for i in range(1, 21):                                  # the backend warm
            w.submit(frame, i)
            assert w.drain(30.0)
        before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        for i in range(21, 321):
            w.submit(frame, i)
            assert w.drain(30.0)
        grew = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before) / 1e6
        assert w.error == "", w.error
        assert w.results >= 321 and w.answered == 320
        assert grew < 30.0, f"300 jobs grew the process by {grew:.0f} MB"
    finally:
        w.close()


@pytest.mark.slow
@pytest.mark.live
@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision is macOS only")
def test_vision_runs_once_on_a_synthetic_frame():
    b = segment.pick_backend({"backend": "vision"})
    assert isinstance(b, segment.VisionBackend), b
    w = segment.SegmentWorker(b)
    try:
        w.submit(_synthetic(), 1)
        assert w.drain(30.0)
        assert w.error == "", w.error
        mask, index, size = w.latest()
        # fast is 256×192 from Vision, resampled to the frame's 16:9
        assert index == 1 and size == (256, 144) and mask.shape == (144, 256)
        assert mask.dtype == np.uint8 and 0 <= int(mask.min()) <= int(mask.max()) <= 255
        assert w.said().startswith("256×144 · Vision fast")
    finally:
        w.close()


# ---------------------------------------------------------------- the dream effect and its worker


def test_a_deck_dreams_when_its_graph_holds_a_dream_on():
    """`deck.dreams` (the lend and the app's banner): any wire end, `output.all`
    included, is read without a fault."""
    from types import SimpleNamespace as NS

    from hyperspace.deck import dreams

    spec = G.read_graph(wired(("colour.1.slot.1", "dream.1.slot.1.image"), ("dream.1.slot.1", "output.all.image")),
                        effects=set(FxState().specs))
    values = {"dream.1": {"on": True}}
    deck = NS(graph=NS(spec=spec), renderer=NS(fx=NS(state=NS(values=values))))
    assert dreams(deck)
    values["dream.1"]["on"] = False
    assert not dreams(deck)


@pytest.mark.slow
def test_after_a_resize_it_dreams_at_the_resized_size(ctx):
    section = wired(("colour.1.slot.1", "resize.1.image"), ("resize.1", "dream.1.slot.1.image"),
                    ("dream.1.slot.1", "output.1.image"), others=[{"kind": "resize"}])
    fake = Fake()
    r = _rig(ctx, section, source=fake)

    _draw(ctx, r, 1.0, size=(64, 40))
    w = fake.jobs[0][0][1]
    assert w in RESIZE_SIDES and w != 64          # the resize's own size, not the frame's


@pytest.mark.slow
@pytest.mark.live
def test_end_to_end_offscreen(dream_mod, tmp_path):
    """Renderer + the dream effect + DreamWorker on a rotating 24-cell at the
    effect's defaults (`scene → resize → dream → output.all.image`, no
    look-back anywhere): the dream shows and the worker keeps up. The dream
    works at its input's size, so a resize in front sets it — 512 on the
    long side, as a saved dream is opened with (a job's time goes with its
    pixels: about 185 ms at the frame's own 1280 × 820 on an M3 Max)."""
    torch = pytest.importorskip("torch")
    moderngl = pytest.importorskip("moderngl")
    if not torch.backends.mps.is_available():
        pytest.skip("the real net needs the GPU")
    if dream_mod.find_weights("vgg16", tmp_path) is None:
        pytest.skip("VGG16 weights are not on this machine")
    try:
        ctx = moderngl.create_context(standalone=True)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"no standalone GL context available: {e}")
    from hyperspace.render import Renderer

    W, H = 1280, 820

    alone = G.read_graph({"frame": "wired",
                          "nodes": [{"kind": "resize"}, {"kind": "effect", "file": "dream"}],
                          "wires": [{"from": "shape.1", "to": "scene.geometry"},
                                    {"from": "scene", "to": "resize.1.image"},
                                    {"from": "resize.1", "to": "dream.1.slot.1.image"},
                                    {"from": "dream.1.slot.1", "to": "output.all.image"}]},
                         effects=set(FxState().specs))
    assert not alone.notes, alone.notes

    def rig():
        fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((W, H))])
        r = Renderer(ctx)
        r.wiring = alone.wiring()
        r.fx.state.values["dream.1"]["on"] = True
        s = faces_view(mode=2, nodes={SHAPE: ShapeState(form=10, faces=True, bright=1.3,
                                                          speed=3.0)})
        s.ang = [0.3, 0.7, 1.1, 0.5, 0.9, 1.3]
        s.orientation = orientation_of(0.4, 0.25)
        s.nodes["resize.1"] = ResizeState(size=RESIZE_SIDES.index(512))
        return fbo, r, s

    def run(fbo, r, s, worker, frames=90):
        for k in range(frames):
            s.integrate(1 / 60)
            fbo.use()
            ctx.viewport = (0, 0, W, H)
            r.draw(s, W, H, t_now=k / 60)
            if worker is not None:          # paced: every frame gets dreamed
                assert worker.drain(10.0)
        ctx.finish()
        return np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(H, W, 4).copy()

    fbo, r, s = rig()
    w = dream_mod.DreamWorker({"enabled": True, "weights_dir": str(tmp_path)})
    try:
        r.fx.dream_source = w
        with_dream = run(fbo, r, s, w)
        st = w.stats()
        print(f"\ndream: {w.status()}")
        assert w.error == "" and w.layer == "conv3_3" and w.nan_resets == 0
        assert w.calls >= 85
        assert st["ms"] < 60.0
    finally:
        w.close()
        fbo.release()
    fbo, r, s = rig()                       # no worker: the picture passes through
    undreamed = run(fbo, r, s, None)
    fbo.release()
    a, b = with_dream[..., :3].astype(int), undreamed[..., :3].astype(int)
    diff = np.abs(a - b)
    assert diff.mean() > 1.0, f"the dream must contribute ({diff.mean():.2f})"


@pytest.mark.slow
def test_its_knobs_go_with_each_submit(ctx):
    fake = Fake()
    r = _rig(ctx, source=fake, values={"dream": {"k": 0.1, "layer": 16, "steps": 3}})
    _draw(ctx, r, 1.0)
    assert fake.jobs[-1][2] == {"k": 0.1, "layer": "conv1", "steps": 3, "step": 0.03,
                                "jitter": 8, "octaves": 0}


@pytest.mark.slow
def test_latest_wins_under_a_slow_worker(dream_mod):
    def slow(rgb, gate, params):
        time.sleep(0.05)
        return rgb

    w = make_worker(dream_mod, slow)
    try:
        h, wd = 32, 48
        t0 = time.perf_counter()
        for i in range(1, 13):
            buf = w.buffer((h, wd, 4))
            np.copyto(buf, blob(h, wd))
            w.submit(buf, i)
            time.sleep(0.004)
        assert time.perf_counter() - t0 < 0.3, "submits never wait"
        assert w.drain(5.0)
        _, idx = w.latest()
        assert idx == 12, "the newest frame is the one answered"
        assert w.drops >= 6 and w.calls <= 5
        assert w.stats()["behind"] == 0
        assert f"{w.drops} dropped" in w.status()
    finally:
        w.close()


@pytest.mark.slow
def test_one_live_dream_a_second_passes_through_said(ctx):
    section = wired(("colour.1.slot.1", "dream.1.slot.1.image"), ("dream.1.slot.1", "dream.2.slot.1.image"),
                    ("dream.2.slot.1", "output.1.image"),
                    nodes=("colour",),
                    others=[{"kind": "effect", "file": "dream"},
                            {"kind": "effect", "file": "dream", "instance": 2}])
    fake = Fake()
    r = _rig(ctx, section, source=fake)
    r.fx.state.set_node_counts({"dream": 2})
    r.fx.state.values["dream.2"]["on"] = True
    _draw(ctx, r, 1.1)
    _draw(ctx, r, 1.2)
    holders = {r.fx.said.get("dream", ""), r.fx.said.get("dream.2", "")}
    assert any("one live dream" in s for s in holders)
    assert len({j[1] for j in fake.jobs}) == len(fake.jobs) == 2   # one a frame, one dream


@pytest.mark.slow
def test_resize_rebuilds(dream_mod):
    w = make_worker(dream_mod, identity)
    try:
        w.submit(blob(32, 48), 1)
        assert w.drain(5.0) and w.D.shape[-2:] == (32, 48)
        w.submit(blob(64, 96), 2)
        assert w.drain(5.0) and w.D.shape[-2:] == (64, 96)
        pixels, idx = w.latest()
        assert idx == 2 and pixels.shape == (64, 96, 4)
    finally:
        w.close()


@pytest.mark.slow
def test_round_trip_is_rgba_as_it_came_in(dream_mod):
    w = make_worker(dream_mod, identity)
    try:
        h, wd = 128, 200
        buf = w.buffer((h, wd, 4))
        assert buf.shape == (h, wd, 4) and buf.dtype == np.uint8 and buf.flags.writeable
        assert w.latest() is None
        np.copyto(buf, blob(h, wd))
        t0 = time.perf_counter()
        w.submit(buf, 7, params_of({}))
        assert time.perf_counter() - t0 < 0.005, "submit must not wait for the worker"
        got = wait_for(w.latest)
        pixels, idx = got
        assert idx == 7 and w.submitted == 7 and w.answered == 7
        assert pixels.shape == (h, wd, 4) and pixels.dtype == np.uint8
        # rgba as it came in: the clear ground stays clear, the block is lit
        # and keeps its coverage in alpha
        assert pixels[:8, :8].max() == 0 and pixels[-8:, -8:].max() == 0
        cy, cx = h // 2, wd // 2
        assert pixels[cy, cx, :3].min() > 150 and pixels[cy, cx, 3] == 255
        # a second submit answers with its own index; the first is not repeated
        buf = w.buffer((h, wd, 4))
        np.copyto(buf, blob(h, wd))
        w.submit(buf, 8)
        assert wait_for(lambda: w.latest() if w.latest()[1] == 8 else None)[1] == 8
        assert w.stats()["behind"] == 0 and w.error == ""
        # a foreign array (not one of the worker's buffers) is copied in
        w.submit(blob(h, wd, 90), 9)
        assert wait_for(lambda: w.latest() if w.latest()[1] == 9 else None)[1] == 9
        assert "0 behind" in w.status()
    finally:
        w.close()


@pytest.mark.slow
def test_source_conformance(dream_mod):
    w = make_worker(dream_mod, identity)
    try:
        assert isinstance(w, dreamhook.Source)
        assert w.path in ("alias", "staging")
    finally:
        w.close()


@pytest.mark.slow
def test_the_dream_effect_submits_only_when_the_worker_is_ready(ctx):
    # the effect, against a fake worker (no torch needed)
    fake = Fake(free=False)
    r = _rig(ctx, source=fake)
    for i in range(3):
        _draw(ctx, r, 1.0 + i / 60)
    assert fake.jobs == []
    fake.free = True
    _draw(ctx, r, 2.0)
    assert len(fake.jobs) == 1

    # the real worker's ready()
    pytest.importorskip("torch")
    from hyperspace import dream

    w = make_worker(dream, identity, start=False)
    try:
        assert w.ready()
        w.submit(blob(16, 24), 1)
        assert not w.ready()
        w.lend()
        assert w.ready() and w._pending is None
    finally:
        w.close()


def test_the_layer_list_is_the_old_one_in_its_stored_order():
    # (a save keeps the index: `LAYERS` is append only)
    assert dreamhook.LAYERS[:6] == ["conv2_2", "conv3_3", "conv4_3", "inception3b",
                                    "inception4c", "inception4e"]
    assert len(dreamhook.LAYERS) == 25 and set(dreamhook.LAYERS) == set(dreamhook.LAYER_INFO)


@pytest.mark.slow
def test_the_worker_dreams_the_picture_and_its_answer_is_shown(ctx):
    fake = Fake()
    r = _rig(ctx, source=fake)
    first = _draw(ctx, r, 1.0)
    second = _draw(ctx, r, 1.0 + 1 / 60)
    assert first[0] == 255 and first[1] < 3                    # nothing landed yet: passes
    assert second[0] < 3 and second[1] == 255 and second[2] == 255    # red, inverted: cyan
    shape, _, params = fake.jobs[0]
    assert shape == (24, 32, 4)                                  # at its input's own size
    assert params["layer"] == "conv3_3" and params["k"] == 1.0
    assert "the dream worker's" in r.fx.said["dream.1"]


@pytest.mark.slow
def test_with_no_worker_the_picture_passes_through_said(ctx):
    r = _rig(ctx)
    got = _draw(ctx, r, 1.0)
    assert got[0] == 255 and got[1] < 3 and got[2] < 3          # red, untouched
    assert r.fx.said["dream.1"] == dreamhook.NO_WORKER


@pytest.mark.slow
def test_the_dream_is_on_by_default(tmp_path):
    cfg = config.read_toml(tmp_path / "config.toml")
    assert cfg["dream"]["enabled"] is True
    (tmp_path / "config.toml").write_text('[dream]\nenabled = false\n')
    cfg = config.read_toml(tmp_path / "config.toml")
    assert cfg["dream"]["enabled"] is False
