"""The saved looks draw their golden frames, and nothing that is off moves a byte.

The goldens (`tests/golden/frames/frames.json`, written by
`tools/golden_frames.py --record`) are every fixture loadable patch in each
of the eight output states, hands present: a SHA-256 of the full-resolution
RGBA frame each. They are compared exactly, and only on the renderer they
were recorded on; anywhere else, or while none are recorded, the test skips
with a note naming why.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from support.faces_view import faces_view

from hyperspace.render import Renderer, render_offscreen
from hyperspace.view import SHAPE, ShapeState

from ._1 import VIEW, rgba

moderngl = pytest.importorskip("moderngl")

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "tests" / "golden" / "frames" / "frames.json"  # DEBT: golden-manifest-old-states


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


def _job_ids() -> list[str]:
    """Every job's id, from the manifest (collection reads no GL and imports
    no tool); none while no goldens are recorded."""
    doc = _manifest()
    seen: dict[str, None] = {}
    for e in (doc or {}).get("goldens", []):
        seen.setdefault(f"{e['preset']}|{e['hands']}")
    return list(seen) or ["unrecorded"]


@pytest.fixture(scope="module")
def tool_ctx():
    """The tool's one context (kept for the process: a released context
    would leave none current for the tests after it)."""
    import gc

    try:
        c = _tool().context()
    except Exception as e:  # noqa: BLE001 — any GL failure means skip
        pytest.skip(f"no standalone GL context available: {e}")
    yield c
    c.__enter__()
    gc.collect()


def _on_the_gate(ctx) -> dict:
    """The recorded goldens, on the renderer they were recorded on: skips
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
    return doc


@pytest.mark.slow
@pytest.mark.parametrize("job_id", _job_ids())
def test_every_fixture_patch_draws_its_golden_frame_byte_for_byte(tool_ctx, job_id, tmp_path):
    """A frame drawn twice through `render_offscreen` is the same picture,
    on any renderer. Then each fixture in each state, one job per test, on
    the goldens' renderer: every full-resolution frame's SHA-256 is its
    golden's, and the job drew exactly its golden entries."""
    exact = tool_ctx
    exact.__enter__()
    s = faces_view(mode=1, nodes={SHAPE: ShapeState.at(form=3, ang=list(VIEW["ang"]), faces=True)})
    once = render_offscreen(s, 320, 200, ctx=exact)
    assert once.max() > 0
    assert np.array_equal(once, render_offscreen(s, 320, 200, ctx=exact))
    doc = _on_the_gate(exact)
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



def _direct(ctx, r, s, fbo, w, h, t):
    """The scene pass alone into `fbo`."""
    fbo.use()
    ctx.viewport = (0, 0, w, h)
    r.draw_shape(s, w, h, t_now=t)


def _via_post(ctx, r, s, fbo, w, h, t):
    fbo.use()
    ctx.viewport = (0, 0, w, h)
    r.draw(s, w, h, t_now=t)


@pytest.mark.slow
@pytest.mark.parametrize("samples", [0, 4], ids=["plain", "msaa"])
@pytest.mark.parametrize("bg_alpha", [1.0, 0.0], ids=["opaque", "overlay"])
def test_the_post_pass_off_draws_the_plain_scene_byte_for_byte(ctx, samples, bg_alpha):
    w, h = 640, 400
    if samples and ctx.info["GL_MAX_SAMPLES"] < samples:
        pytest.skip("no MSAA")
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), samples=samples)])
    r = Renderer(ctx)
    r.bg_alpha = bg_alpha
    for shape, faces, pattern, t in ((3, False, 0, 0.0), (10, True, 2, 1.7), (14, True, 5, 0.4)):
        s = faces_view(mode=pattern, nodes={SHAPE: ShapeState.at(form=shape,
                                                                   ang=list(VIEW["ang"]),
                                                                   yaw=VIEW["yaw"],
                                                                   pitch=VIEW["pitch"],
                                                                   faces=faces)})
        _direct(ctx, r, s, fbo, w, h, t)
        want = rgba(ctx, fbo, w, h, samples)
        _via_post(ctx, r, s, fbo, w, h, t)
        got = rgba(ctx, fbo, w, h, samples)
        assert ctx.error == "GL_NO_ERROR"
        assert want.max() > 0
        assert np.array_equal(got, want), (
            f"shape {shape}: {np.abs(got.astype(int) - want.astype(int)).max()} max diff"
        )
    # nothing keeps a history: no delay's pair was made
    assert not getattr(r, "_delays", None)
    fbo.release()

    # render_offscreen is the parity harness: its output is the scene pass
    s = faces_view(mode=1, nodes={SHAPE: ShapeState.at(form=3, ang=list(VIEW["ang"]), faces=True)})
    w, h = 600, 400
    plain = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h))])
    plain.use()
    ctx.viewport = (0, 0, w, h)
    Renderer(ctx).draw_shape(s, w, h, t_now=0.0)
    want = np.frombuffer(plain.read(components=3), dtype=np.uint8).reshape(h, w, 3)[::-1]
    plain.release()
    assert np.array_equal(render_offscreen(s, w, h, ctx=ctx), want)
