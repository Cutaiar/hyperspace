"""WP6b — the dream worker: the `dreamhook.Source` contract, the hand-off,
the guards, the copy paths, the config gate, and the real pipeline.

Plan 90 H3: the dream is the effect file `dream` (`shaders/fx/dream.glsl`,
its Python half `dreamhook.py`); the worker reads no registry — the knobs
come with each picture (`submit`'s ``params``, `dreamhook.params_of`) — and
its pictures are RGBA, premultiplied, the alpha the gradient's gate.

The worker itself needs torch — a main dependency since decision 23 (a),
so a plain ``uv sync`` has it; those tests still skip without it. The fast
ones inject a step function in place of the net, so they need no weights
and no GPU; the end-to-end one loads VGG16 conv3_3 for real and is marked
slow.
"""

from __future__ import annotations

import sys
import time

import numpy as np
import pytest

from hyperspace import config, dreamhook
from hyperspace.dreamhook import params_of
from hyperspace.view import RESIZE_SIDES, ResizeState, ViewState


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


# ---------------------------------------------------------------- the rule

def test_core_does_not_import_the_worker():
    """BLUEPRINT §3.6: dream.py depends on the core, never the reverse — and
    with [dream] off torch is never touched."""
    import importlib

    sys.modules.pop("hyperspace.dream", None)
    for m in ("hyperspace.params", "hyperspace.control", "hyperspace.analyzer",
              "hyperspace.routing", "hyperspace.render", "hyperspace.lookback",
              "hyperspace.config", "hyperspace.hotreload", "hyperspace.dreamhook",
              "hyperspace.fx"):
        importlib.import_module(m)
    assert "hyperspace.dream" not in sys.modules
    # no module under hyperspace/ imports torch at the top except dream.py
    # (plan 39 T4: segment.py's torch backend imports it inside its own
    # functions, in the worker's first job — never at its module's top)
    import ast
    from pathlib import Path

    for f in (Path(__file__).parents[1] / "hyperspace").glob("*.py"):
        if f.name == "dream.py":
            continue
        if f.name == "segment.py":
            top = [a.name for n in ast.parse(f.read_text()).body
                   if isinstance(n, ast.Import | ast.ImportFrom)
                   for a in n.names] + [n.module or "" for n in ast.parse(f.read_text()).body
                                        if isinstance(n, ast.ImportFrom)]
            assert not [m for m in top if m.split(".")[0] in ("torch", "torchvision",
                                                               "Vision", "Quartz")], top
            continue
        assert "import torch" not in f.read_text(), f.name


def test_dream_is_on_by_default(tmp_path):
    """Decision 23 (a), 2026-09-29: torch is part of the app and the worker
    opens unless config.toml says `[dream] enabled = false`."""
    cfg = config.load(tmp_path / "config.toml")
    assert cfg["dream"] == {"enabled": True, "device": "auto", "precision": "fp32",
                            "weights_dir": ""}
    (tmp_path / "config.toml").write_text('[dream]\nenabled = false\nprecision = "fp16"\n')
    cfg = config.load(tmp_path / "config.toml")
    assert cfg["dream"]["enabled"] is False and cfg["dream"]["precision"] == "fp16"
    assert cfg["dream"]["device"] == "auto"


def test_open_dream_off_imports_nothing():
    from hyperspace import app

    sys.modules.pop("hyperspace.dream", None)
    assert app._open_dream({"dream": {"enabled": False}}) == (None, "")
    assert app._open_dream({}) == (None, "")
    assert "hyperspace.dream" not in sys.modules


def test_hotreload_order():
    """dream.py imports dreamhook (its layers, `params_of`): reloaded after
    it, and before the renderer that draws the effect."""
    from hyperspace.hotreload import MODULES

    assert MODULES.index("dreamhook") < MODULES.index("dream")
    assert MODULES.index("dream") < MODULES.index("render")


def test_guard_step():
    pytest.importorskip("torch")
    from hyperspace.dream import STABLE_RATIO, guard_step

    assert guard_step(0.03, 2, 0.08) == (0.03, False)
    step, clamped = guard_step(0.06, 3, 0.03)                  # a lane pushed it
    assert clamped and step == pytest.approx(STABLE_RATIO * 0.03 / 3)
    assert guard_step(0.01, 1, 0.3) == (0.01, False)
    step, clamped = guard_step(0.06, 3, 0.03, ratio=0.5)       # an ungated picture
    assert clamped and step == pytest.approx(0.5 * 0.03 / 3)
    # at Hold 1 nothing is held, so nothing runs away: never clamped
    assert guard_step(5.0, 10, 1.0) == (5.0, False)
    assert guard_step(5.0, 10, 1.5) == (5.0, False)


def test_the_ceiling_is_the_ungated_rule_only_where_the_gate_covers_everything():
    pytest.importorskip("torch")
    from hyperspace.dream import STABLE_RATIO, UNGATED_RATIO, ceiling

    assert UNGATED_RATIO == 0.5 and STABLE_RATIO == 1.5
    assert ceiling(1.0) == 0.5 and ceiling(0.999) == 0.5
    assert ceiling(0.99) == 1.5 and ceiling(0.0) == 1.5


# ---------------------------------------------------------------- the worker, faked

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


def test_source_conformance(dream_mod):
    w = make_worker(dream_mod, identity)
    try:
        assert isinstance(w, dreamhook.Source)
        assert w.path in ("alias", "staging")
    finally:
        w.close()


def test_ready_says_whether_a_job_is_waiting(dream_mod):
    w = make_worker(dream_mod, identity, start=False)
    try:
        assert w.ready()
        w.submit(blob(16, 24), 1)
        assert not w.ready()
        w.lend()
        assert w.ready() and w._pending is None
    finally:
        w.close()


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


def test_hold_blends_the_newest_picture_in_rgba(dream_mod):
    """Hold (`k`) below 1 keeps the last dream: rgb and coverage alike fade
    at k (the old mask's linger is Hold's, plan 90 Q17)."""
    w = make_worker(dream_mod, identity, start=False)
    try:
        h, wd = 32, 48
        held = params_of({"k": 0.5})
        for i, frame in enumerate((blob(h, wd, 200), np.zeros((h, wd, 4), np.uint8)), 1):
            w.submit(frame, i, held)
            job, w._pending = w._pending, None
            w._process(job)
        pixels, idx = w.latest()
        cy, cx = h // 2, wd // 2
        assert idx == 2
        assert abs(int(pixels[cy, cx, 0]) - 100) <= 1
        assert abs(int(pixels[cy, cx, 3]) - 128) <= 1
        # at Hold 1 each picture is dreamed anew
        w.submit(np.zeros((h, wd, 4), np.uint8), 3, params_of({"k": 1.0}))
        job, w._pending = w._pending, None
        w._process(job)
        assert w.latest()[0].max() == 0
    finally:
        w.close()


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


def test_stability_clamp_shows(dream_mod):
    seen = {}

    def spy(rgb, gate, params):
        seen.update(params)
        return rgb

    w = make_worker(dream_mod, spy)
    try:
        h, wd = 32, 48
        pushed = params_of({"step": 0.06, "steps": 3, "k": 0.03})
        w.submit(blob(h, wd), 1, pushed)
        assert w.drain(5.0)
        # the gate leaves the ground out: the gated ceiling
        assert w.clamped and seen["step"] == pytest.approx(dream_mod.STABLE_RATIO * 0.03 / 3)
        assert "step clamped" in w.status()
        # a live change lands on the next submit — the knobs come with each picture
        w.submit(blob(h, wd), 2, {**pushed, "step": 0.01})
        assert w.drain(5.0)
        assert not w.clamped and seen["step"] == pytest.approx(0.01)
        assert "clamped" not in w.status()
        # a gate that covers everything is the unmasked rule
        lit = np.full((h, wd, 4), 255, np.uint8)
        w.lend()                                 # start afresh: nothing held
        w.submit(lit, 3, pushed)
        assert w.drain(5.0)
        assert w.clamped and seen["step"] == pytest.approx(dream_mod.UNGATED_RATIO * 0.03 / 3)
        # at Hold 1 nothing clamps
        w.submit(lit, 4, {**pushed, "k": 1.0})
        assert w.drain(5.0)
        assert not w.clamped and seen["step"] == pytest.approx(0.06)
    finally:
        w.close()


def test_nan_resets_the_buffer(dream_mod):
    torch = pytest.importorskip("torch")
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
    finally:
        w.close()


def test_fallback_copy_path(dream_mod):
    w = make_worker(dream_mod, identity, alias=False)
    try:
        assert w.path == "staging" and not w.alias
        h, wd = 32, 48
        buf = w.buffer((h, wd, 4))
        assert isinstance(buf, np.ndarray) and buf.shape == (h, wd, 4)
        np.copyto(buf, blob(h, wd))
        w.submit(buf, 1)
        pixels, idx = wait_for(w.latest)
        assert idx == 1 and pixels[h // 2, wd // 2, 0] > 150 and pixels[:4, :4].max() == 0
        # three slots rotate: the array handed out is never the one waiting
        a = w.buffer((h, wd, 4))
        w.submit(a, 2)
        b = w.buffer((h, wd, 4))
        assert b is not a
    finally:
        w.close()


def test_alias_copy_path_is_the_tensor(dream_mod):
    torch = pytest.importorskip("torch")
    if not torch.backends.mps.is_available() or not hasattr(torch.mps, "_host_alias_storage"):
        pytest.skip("no MPS host alias here")
    w = make_worker(dream_mod, identity)
    try:
        assert w.path == "alias"
        buf = w.buffer((16, 24, 4))
        buf[...] = 9
        slot = w._slots[w._writing]
        assert slot.dev is not None and bool((slot.dev.cpu() == 9).all())
    finally:
        w.close()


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


def test_missing_net_means_no_dream(dream_mod, tmp_path, monkeypatch):
    """No weights and no way to get them: the status says so, nothing is
    published, and the worker stays alive."""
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


# ---------------------------------------------------------------- every layer

def test_every_layer_has_a_trunk(dream_mod):
    from hyperspace.dreamhook import LAYER_INFO, LAYERS

    assert set(dream_mod.TRUNKS) == set(LAYERS)
    for name, (arch, _) in dream_mod.TRUNKS.items():
        assert {"vgg16": "VGG16", "googlenet": "GoogLeNet"}[arch] == LAYER_INFO[name][0]


def test_cuts_end_on_the_named_layer(dream_mod):
    """Against torchvision's own layer lists, no weights read: a VGG cut
    ends on the ReLU right after its conv — the conv1_1 … conv5_3 order
    of .features — and a GoogLeNet cut ends on the child it names."""
    from torch import nn

    stack = dream_mod.net_stack("vgg16", None)
    convs = [k for k, (_, m) in enumerate(stack) if isinstance(m, nn.Conv2d)]
    names = [f"conv{b}_{i}" for b, n in ((1, 2), (2, 2), (3, 3), (4, 3), (5, 3))
             for i in range(1, n + 1)]
    assert len(convs) == 13
    for name, conv in zip(names, convs):
        arch, cut = dream_mod.TRUNKS[name]
        assert arch == "vgg16" and cut == conv + 2, name
        seq = dream_mod.cut_stack(arch, stack, cut)
        assert isinstance(seq[-1], nn.ReLU) and seq[-2] is stack[conv][1]
    g = dream_mod.net_stack("googlenet", None)
    assert [n for n, _ in g][-1] == "inception5b"
    for name, (arch, cut) in dream_mod.TRUNKS.items():
        if arch == "googlenet":
            seq = dream_mod.cut_stack(arch, g, cut)
            assert seq[-1] is dict(g)[name]
            assert not any(n.startswith(("aux", "fc")) for n, _ in g)


def test_every_layer_dreams_at_the_smallest_size(dream_mod):
    """Every trunk gives a finite, non-zero step at a small picture (128 px
    short side at the third octave's 2.25 scale, the jitter shrunk with it),
    random weights on the CPU."""
    import torch

    from hyperspace.dreamhook import LAYERS

    h = max(16, round(128 / dream_mod.OCTAVE_SCALE ** 2))
    w = round(h * 1280 / 820)
    stacks = {arch: dream_mod.net_stack(arch, None) for arch in ("vgg16", "googlenet")}
    for s in stacks.values():
        for _, m in s:
            m.eval()
            for p in m.parameters():
                p.requires_grad_(False)
    torch.manual_seed(0)
    D = torch.rand(1, 3, h, w)
    for name in LAYERS:
        arch, cut = dream_mod.TRUNKS[name]
        net = dream_mod.cut_stack(arch, stacks[arch], cut)
        out = dream_mod.dream_step(D, net, 0.03, 4, None)
        assert torch.isfinite(out).all() and (out - D).abs().mean() > 0, name


def test_a_layer_change_reads_no_weights_twice(dream_mod, monkeypatch, tmp_path):
    """The worker keeps each net's stack once read: moving between layers
    of one net cuts the same modules, and only the other net's first
    layer reads its file."""
    import torch

    reads: list[str] = []

    def load(arch, wd, device, dtype):
        reads.append(arch)
        return dream_mod.net_stack(arch, None)
    monkeypatch.setattr(dream_mod, "load_stack", load)
    stacks: dict = {}
    for name in ("conv3_3", "conv1_1", "conv5_3", "inception4c", "conv2", "conv4_3"):
        dream_mod.build_trunk(name, tmp_path, torch.device("cpu"), torch.float32, stacks)
    assert reads == ["vgg16", "googlenet"]
    a = dream_mod.build_trunk("conv1_1", tmp_path, None, None, stacks)
    b = dream_mod.build_trunk("conv5_3", tmp_path, None, None, stacks)
    assert a[0] is b[0]                    # the same conv1_1, not a copy
    w = dream_mod.DreamWorker({"enabled": True, "weights_dir": str(tmp_path),
                               "device": "cpu"}, start=False)
    for name in ("conv3_3", "conv5_3", "conv2_2"):
        assert w._ensure_net(name) and w.layer == name
    assert reads == ["vgg16", "googlenet", "vgg16"] and list(w.stacks) == ["vgg16"]


# ---------------------------------------------------------------- the real thing

@pytest.mark.slow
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
    from hyperspace import graph as G
    from hyperspace.fx import FxState
    from hyperspace.render import Renderer

    W, H = 1280, 820

    alone = G.read_graph({"frame": "wired",
                          "nodes": [{"kind": "resize"}, {"kind": "effect", "file": "dream"}],
                          "wires": [{"from": "shape", "to": "scene.geometry"},
                                    {"from": "scene", "to": "resize.image"},
                                    {"from": "resize", "to": "dream.image"},
                                    {"from": "dream", "to": "output.all.image"}]},
                         effects=set(FxState().specs))
    assert not alone.notes, alone.notes

    def rig():
        fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((W, H))])
        r = Renderer(ctx)
        r.wiring = alone.wiring()
        r.fx.state.values["dream"]["on"] = True
        s = ViewState(shape=10, faces=True, pattern=2, bright=1.3, speed=3.0)
        s.ang = [0.3, 0.7, 1.1, 0.5, 0.9, 1.3]
        s.yaw, s.pitch = 0.4, 0.25
        s.resize["resize"] = ResizeState(size=RESIZE_SIDES.index(512))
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
