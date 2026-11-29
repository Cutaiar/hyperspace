"""Golden frames and GPU timing per pass.

The goldens (`tests/golden/frames/frames.json`, written by
`tools/golden_frames.py --record`) are every fixture loadable patch
(`FIXTURE_LOADABLES`) in each of the eight output states, hands present:
a SHA-256 of the full-resolution RGBA frame each. The render test draws them
again and compares every hash exactly; it runs only on the renderer they
were recorded on (`GL_RENDERER`) and skips anywhere else, or while no
manifest is recorded, with a note naming why.

The timing half: `render.PassTimer` keeps a rolling median in ms per node of
the render graph in `Renderer.stats["gpu_ms"]`, shown on the SYSTEM page
(`Panel.gpu_lines`), off with a note on a context with no timer queries, and
timing never changes a pixel.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tests" / "golden" / "frames" / "frames.json"


def _tool():
    """tools/golden_frames.py as a module (registered, for its dataclass)."""
    import sys

    if "golden_frames" in sys.modules:
        return sys.modules["golden_frames"]
    spec = importlib.util.spec_from_file_location("golden_frames",
                                                  ROOT / "tools" / "golden_frames.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["golden_frames"] = mod
    spec.loader.exec_module(mod)
    return mod


def _manifest() -> dict | None:
    """The recorded goldens, or None while none are recorded."""
    return json.loads(MANIFEST.read_text()) if MANIFEST.is_file() else None


def test_the_gpu_lines_on_the_system_page():
    """One line per node, its median in ms, under a heading; the note
    alone with no timer queries; nothing before a frame was timed."""
    from hyperspace.ui import Panel

    def lines(stats):
        return Panel.gpu_lines(SimpleNamespace(renderer=SimpleNamespace(stats=stats)))

    got = lines({"gpu_ms": {"scene": 1.234, "output.1": 0.2}, "gpu_note": ""})
    assert got[0].startswith("gpu per node")
    assert [ln.split() for ln in got[1:]] == [["scene", "1.23"], ["output.1", "0.20"]]
    assert lines({"gpu_ms": {}, "gpu_note": "no GPU timer queries on this context (Error)"}) \
        == ["gpu: no GPU timer queries on this context (Error)"]
    assert lines({}) == [] and Panel.gpu_lines(SimpleNamespace(renderer=None)) == []
    # plan 35 T4: the ends that ran, where the pipelines were
    got = lines({"gpu_ms": {"scene": 1.0}, "gpu_note": "", "ends": ["shown(acid)", "shown(copy)"]})
    assert got[-1] == "ends: shown(acid) · shown(copy)"


# ---------------------------------------------------------------- GL

moderngl = pytest.importorskip("moderngl")


@pytest.fixture(scope="module")
def ctx():
    """The tool's one context (kept for the process: a released context
    would leave none current for the tests after it)."""
    import gc

    try:
        c = _tool().context()
    except Exception as e:  # noqa: BLE001 — any GL failure means skip
        pytest.skip(f"no standalone GL context available: {e}")
    yield c
    # its objects (gc_mode auto) are freed now, while it is still the
    # current context — never later, on some other module's
    c.__enter__()
    gc.collect()


@pytest.fixture(autouse=True)
def _current(request):
    """The tool's context current again before each test that draws on it:
    a test on this worker since may have made and released its own
    (tests/conftest.py's `ctx`), which leaves none current."""
    if "ctx" in request.fixturenames:
        request.getfixturevalue("ctx").__enter__()


@pytest.fixture
def exact(ctx):
    """The context, on the renderer the goldens were recorded on: skips
    (never passes) on another, or while no goldens are recorded."""
    doc = _manifest()
    if doc is None:
        pytest.skip("no golden frames recorded: record them on the gate Mac with "
                    "tools/golden_frames.py --record")
    tool = _tool()
    here, version = tool.renderer_name(ctx), tool.gl_version(ctx)
    if here != doc["renderer"]:
        pytest.skip(f"the golden frames expect GL_RENDERER {doc['renderer']!r} (GL_VERSION "
                    f"{doc['gl_version']!r}); this context is {here!r} (GL_VERSION "
                    f"{version!r}); re-record there with tools/golden_frames.py --record")
    return ctx


def _job_ids() -> list[str]:
    """Every job's id, from the manifest (collection reads no GL and imports
    no tool); none while no goldens are recorded."""
    doc = _manifest()
    seen: dict[str, None] = {}
    for e in (doc or {}).get("goldens", []):
        seen.setdefault(f"{e['preset']}|{e['hands']}")
    return list(seen) or ["unrecorded"]


def test_every_golden_belongs_to_one_of_the_tools_jobs():
    """Every entry belongs to exactly one job the tool draws, and every job
    has entries, so the jobs' tests together check every golden."""
    doc = _manifest()
    if doc is None:
        pytest.skip("no golden frames recorded")
    tool = _tool()
    ids = [j.id for j in tool.jobs()]
    assert len(set(ids)) == len(ids) and set(ids) == set(_job_ids())


@pytest.mark.parametrize("job_id", _job_ids())
def test_every_golden_frame_is_drawn_byte_for_byte(exact, job_id, tmp_path):
    """Each fixture in each state, one job per test: every full-resolution
    frame's SHA-256 is its golden's, and the job drew exactly its golden
    entries. Only a frame that moved keeps its pixels, for a contact sheet
    (golden PNG | now | difference) named in the failure."""
    doc = _manifest()
    tool = _tool()
    job = next(j for j in tool.jobs() if j.id == job_id)
    want = {f"{e['preset']}|{e['hands']}|{e['state']}": e for e in doc["goldens"]
            if f"{e['preset']}|{e['hands']}" == job_id}
    shots, said = tool.run_job(job, keep=tool.moved_only(doc))
    assert [s.key for s in shots if s.key not in want] == [], "frames with no golden"
    assert sorted(s.key for s in shots) == sorted(want), "goldens not drawn"
    moved = tool.diff(shots, doc)
    if moved:
        sheet = tool.contact_sheet(moved, tmp_path / f"golden-diff-{job.slug}.png")
        here, version = tool.renderer_name(exact), tool.gl_version(exact)
        pytest.fail(f"{len(moved)} frames moved, recorded on {doc['renderer']!r} (GL_VERSION "
                    f"{doc['gl_version']!r}), drawn on {here!r} (GL_VERSION {version!r}): "
                    + ", ".join(s.key for s, _ in moved) + f" — contact sheet: {sheet}")
    assert said == doc["fixtures"][job.slug][job.hands], job_id


def _frames(ctx, r, f, n):
    import numpy as np
    from test_outputs import H, W, scene_view

    s = scene_view()
    for k in range(n):
        s.ang = [a + 0.05 for a in s.ang]
        f.use()
        ctx.viewport = (0, 0, W, H)
        r.draw(s, W, H, t_now=2.0 + k / 60)
    return np.frombuffer(f.read(components=4), dtype=np.uint8)


def _rig(ctx, timer_ctx=None):
    """A renderer with an effect on, the echoes on (a delay and a Trail) and the hands on
    (test_outputs' rig), and a framebuffer."""
    from test_outputs import fbo, rig

    from hyperspace.render import PassTimer

    r = rig(ctx, effects=("warp",), echoes=True)
    if timer_ctx is not None:
        r.timer = PassTimer(timer_ctx)
    return r, fbo(ctx)


def test_each_node_has_a_rolling_median_in_ms(ctx):
    """A1: one median per node of the frame's graph, in the graph's order
    (`Graph.timed`); a node that did not run counts 0."""
    from hyperspace.render import PassTimer

    r, f = _rig(ctx)
    if not r.timer.on:
        pytest.skip(f"this context has no timer queries: {r.timer.note}")
    _frames(ctx, r, f, PassTimer.LAG)
    assert r.stats["gpu_ms"] == {}                 # nothing read back yet
    _frames(ctx, r, f, 6)
    ms = r.stats["gpu_ms"]
    # (plan 90 H2: the echoes are a delay read by a Trail — its write after
    # the ends, the trail an effect with a line of its own)
    assert r._graph.timed == ["scene", "hands.layer", "composite", "shown(warp)",
                              "delay(write)", "output.1"]
    # plan 30 D0 (decision 5): the effect that ran has its own line, before its end
    assert list(ms) == ["scene", "hands.layer", "trail", "composite", "warp", "shown(warp)",
                        "delay(write)", "output.1"]
    assert all(v >= 0.0 for v in ms.values())
    assert sum(ms.values()) > 0.0       # (a driver may report a tiny pass as 0)
    assert r.stats["gpu_note"] == ""
    assert all(len(w) == 6 for w in r.timer._ms.values())     # read LAG frames late
    # the old counts are still there
    assert r.stats["chain_runs"] == 1 and r.stats["layer"]
    # the window rolls
    _frames(ctx, r, f, PassTimer.WINDOW + 5)
    assert all(len(w) == PassTimer.WINDOW for w in r.timer._ms.values())


def test_no_timer_queries_means_a_note_and_the_same_pixels(ctx):
    """A context whose `query(time=True)` raises: the timer is off, the
    SYSTEM line says why, and the frame is byte for byte the timed one."""
    from hyperspace.ui import Panel

    class NoTimers:
        def query(self, **kw):
            raise moderngl.Error("GL_TIME_ELAPSED is not supported")

    timed, f1 = _rig(ctx)
    plain, f2 = _rig(ctx, timer_ctx=NoTimers())
    assert not plain.timer.on and "no GPU timer queries" in plain.timer.note
    a = _frames(ctx, timed, f1, 8)
    b = _frames(ctx, plain, f2, 8)
    assert (a == b).all()
    assert plain.stats["gpu_ms"] == {} and plain.stats["gpu_note"] == plain.timer.note
    assert Panel.gpu_lines(SimpleNamespace(renderer=plain)) == [f"gpu: {plain.timer.note}"]


def test_a_query_that_fails_mid_run_turns_timing_off_not_the_frame(ctx):
    r, f = _rig(ctx)
    if not r.timer.on:
        pytest.skip(f"this context has no timer queries: {r.timer.note}")
    want = _frames(ctx, *_rig(ctx), 3)

    class Broken:
        elapsed = 0

        def __enter__(self):
            raise moderngl.Error("begin failed")

        def __exit__(self, *a):
            pass

    r.timer._free = [Broken() for _ in range(64)]
    got = _frames(ctx, r, f, 3)
    assert not r.timer.on and "begin failed" in r.timer.note
    assert (got == want).all()
