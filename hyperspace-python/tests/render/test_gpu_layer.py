"""The GPU layer: fences asked without waiting, a read taken only once its pack
is finished, an upload by way of a buffer, the frame's budget by stage, and
deferred work run only in what is left of a frame."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace import glguard, gpu
from hyperspace.gpu import defer, fence

moderngl = pytest.importorskip("moderngl")


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def step(self, ms: float) -> None:
        self.t += ms / 1000.0


def test_a_fence_is_not_done_before_the_gpu_passes_it_and_done_after(ctx):
    if gpu.bind() is None:
        pytest.skip(f"no fence binding here: {fence.why}")
    fbo = ctx.simple_framebuffer((256, 256))
    fbo.use()
    fbo.clear(1.0, 0.0, 0.0, 1.0)
    f = gpu.Fence()
    assert not f.counted
    first = f.done()
    ctx.finish()
    assert f.done() and f.done()
    assert first in (True, False)       # whether the GPU was already past it is the driver's


def test_a_fence_with_no_binding_counts_frames(monkeypatch):
    monkeypatch.setattr(fence, "_bound", [None])
    f = gpu.Fence()
    assert f.counted
    for _ in range(gpu.FALLBACK_FRAMES - 1):
        gpu.tick_frame()
        assert not f.done()
    gpu.tick_frame()
    assert f.done()


def test_a_late_read_is_none_until_its_pack_is_finished_then_its_bytes_once(ctx):
    fbo = ctx.simple_framebuffer((4, 4), components=4)
    fbo.use()
    fbo.clear(0.0, 1.0, 0.0, 1.0)
    late = gpu.LateRead(ctx, 4 * 4 * 4)
    assert late.take() is None and not late.pending
    late.pack_framebuffer(fbo, components=4)
    assert late.pending
    ctx.finish()
    for _ in range(gpu.FALLBACK_FRAMES):        # a counted fence, where there is no binding
        gpu.tick_frame()
    got = late.take()
    assert got is not None and np.frombuffer(got, np.uint8)[1] == 255
    assert late.take() is None and late.reads == 1
    late.release()


def test_a_late_read_holds_back_at_least_its_frames(ctx):
    fbo = ctx.simple_framebuffer((2, 2), components=4)
    late = gpu.LateRead(ctx, 16, at_least=3)
    late.pack_framebuffer(fbo, components=4)
    ctx.finish()
    gpu.tick_frame()
    gpu.tick_frame()
    assert late.take() is None and late.not_yet == 1
    for _ in range(gpu.FALLBACK_FRAMES):
        gpu.tick_frame()
    assert late.take() is not None
    late.release()


def test_the_layers_finished_read_is_not_the_guards_and_a_waiting_read_is_its_callers(ctx):
    fbo = ctx.simple_framebuffer((2, 2), components=4)
    late = gpu.LateRead(ctx, 16)
    late.pack_framebuffer(fbo, components=4)
    ctx.finish()
    for _ in range(gpu.FALLBACK_FRAMES):
        gpu.tick_frame()
    with glguard.watching() as g:
        assert late.take() is not None
        late.pack_framebuffer(fbo, components=4)
        late.read_waiting()
    here = f"{__name__}:test_the_layers_finished_read_is_not_the_guards_and_a_waiting_read_is_its_callers"
    assert g.sites() == {("buffer_read", here): 1}
    late.release()


def test_an_upload_goes_through_its_buffer_and_makes_no_waiting_call(ctx):
    tex = ctx.texture((8, 4), 4)
    px = np.arange(8 * 4 * 4, dtype=np.uint8).reshape(4, 8, 4)
    with glguard.watching() as g:
        buf = gpu.upload(ctx, tex, px)
        same = gpu.upload(ctx, tex, px, buf)
    assert g.sites() == {} and same is buf
    assert np.array_equal(np.frombuffer(tex.read(), np.uint8).reshape(4, 8, 4), px)
    other = gpu.upload(ctx, ctx.texture((2, 2), 4), bytes(16), buf)
    assert other is not buf and other.size == 16


def test_stages_keep_each_stages_ms_and_log_a_frame_over_budget():
    c = Clock()
    st = gpu.Stages(clock=c, budgets={"render": 5.0, "panel": 4.0})
    st.begin()
    c.step(3.0)
    st.mark("render")
    c.step(1.0)
    st.mark("panel")
    assert st.left_ms() == pytest.approx(gpu.FRAME_MS - 4.0)
    row = st.end()
    assert row.stages == pytest.approx({"render": 3.0, "panel": 1.0}) and row.over == ()
    assert not st.hitches
    st.begin()
    c.step(6.0)
    st.mark("render")
    st.end()
    assert st.hitches[-1].over == ("render",)
    st.begin()
    c.step(30.0)
    st.end()
    assert len(st.hitches) == 2
    got = st.read()
    assert got["frames"] == 3 and got["stages"]["render"]["max_ms"] == 6.0
    assert got["stages"]["render"]["budget_ms"] == 5.0 and got["pressure"] > 0.0


def test_a_mark_outside_a_frame_is_ignored_and_pressure_follows_the_frames():
    c = Clock()
    st = gpu.Stages(clock=c)
    st.mark("render")
    assert st.end() is None and st.used_ms() == 0.0
    for _ in range(50):
        st.begin()
        c.step(gpu.FRAME_MS * 2)
        st.mark("render")
        c.step(gpu.FRAME_MS)
        st.mark("swap")
        st.end()
    assert st.pressure == pytest.approx(2.0, rel=0.01)       # the swap's wait is no work


def test_deferred_work_runs_highest_first_while_it_fits_and_waits_otherwise():
    c = Clock()
    d = gpu.Deferred(clock=c)
    ran: list[str] = []

    def job(name: str, ms: float):
        def f():
            ran.append(name)
            c.step(ms)
        return f

    d.add(job("timer", 1.0), gpu.TIMER, key="t")
    d.add(job("thumb", 2.0), gpu.THUMBNAIL, key="th")
    d.add(job("read", 1.0), gpu.READBACK, key="r")
    assert d.run(left_ms=10.0) == 3 and ran == ["read", "thumb", "timer"]
    ran.clear()
    d.add(job("thumb", 2.0), gpu.THUMBNAIL, key="th")
    d.add(job("timer", 1.0), gpu.TIMER, key="t")
    assert d.run(left_ms=1.5) == 1 and ran == ["timer"]       # the thumbnail's 2 ms does not fit
    assert len(d) == 1 and d.put_off == 1


def test_a_job_of_the_same_key_replaces_the_waiting_one_and_a_starved_job_runs():
    d = gpu.Deferred()
    ran: list[int] = []
    d.add(lambda: ran.append(1), gpu.PREVIEW, key="p")
    d.add(lambda: ran.append(2), gpu.PREVIEW, key="p")
    assert len(d) == 1
    for _ in range(defer.STARVE - 1):
        d.run(left_ms=-1.0)
    assert ran == []
    d.run(left_ms=-1.0)
    assert ran == [2]


def test_a_raising_job_is_counted_and_the_rest_run():
    d = gpu.Deferred()
    ran: list[str] = []
    d.add(lambda: 1 / 0, gpu.READBACK)
    d.add(lambda: ran.append("ok"), gpu.TIMER)
    assert d.run(left_ms=100.0) == 2 and d.errors == 1 and ran == ["ok"]


def test_a_frame_runs_its_deferred_work_before_its_end_and_is_counted():
    c = Clock()
    g = gpu.Gpu(stages=gpu.Stages(clock=c), deferred=gpu.Deferred(clock=c))
    ran: list[int] = []
    g.defer(lambda: (ran.append(1), c.step(1.0)), gpu.PREVIEW)
    before = gpu.frame()
    g.begin_frame()
    c.step(4.0)
    g.mark("render")
    assert g.run_deferred() == 1 and ran == [1]
    c.step(10.0)
    g.mark("swap")
    row = g.end_frame()
    assert gpu.frame() == before + 1
    assert row.stages == pytest.approx({"render": 4.0, "deferred": 1.0, "swap": 10.0})
    assert g.stages.pressure == pytest.approx(gpu.budget.PRESSURE_TAU * 5.0 / gpu.FRAME_MS)


def test_a_panel_slows_only_once_the_engine_is_pressed_and_at_most_slowest():
    assert gpu.slowdown(0.0) == gpu.slowdown(gpu.budget.SHED_AT) == 1.0
    mid = (gpu.budget.SHED_AT + gpu.budget.FULL_AT) / 2
    assert 1.0 < gpu.slowdown(mid) < gpu.budget.SLOWEST
    assert gpu.slowdown(5.0) == gpu.budget.SLOWEST and gpu.slowdown(float("nan")) == 1.0



def test_the_layers_stages_are_a_probe_part():
    from hyperspace.surface import seen

    g = gpu.Gpu()
    got = seen._stages(g)
    assert got["frames"] == 0 and got["hitch_rows"] == [] and got["deferred"]["waiting"] == 0
    assert seen._stages(None) is None


def test_the_engines_pressure_is_a_feed_and_its_stages_a_probe_part():
    from types import SimpleNamespace

    from hyperspace.surface import seen, streams

    g = gpu.Gpu()
    surface = SimpleNamespace(gpu=g)
    assert streams.is_stream(streams.PRESSURE) and streams.known(surface, None, streams.PRESSURE)
    assert not streams.known(SimpleNamespace(), None, streams.PRESSURE)
    g.stages.pressure = 0.4567
    key, said = streams.read(surface, None, streams.PRESSURE)
    assert said == {"pressure": 0.46, "hitches": 0}
    assert streams.read(surface, None, streams.PRESSURE, unless=key)[0] == key
    got = seen._stages(g)
    assert got["frames"] == 0 and got["hitch_rows"] == [] and got["deferred"]["waiting"] == 0
    assert seen._stages(None) is None
