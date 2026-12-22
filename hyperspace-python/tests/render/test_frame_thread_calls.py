"""What GL calls that wait for the GPU the frame makes, and from where.

`glguard` records each call of its `KINDS` made on one thread. The unit tests
hold what it records and what it lets pass; the scenario draws every golden
fixture through the real renderer and holds every site of the package that
waits to `tools/glguard_allow.json`, each entry standing on a DEBT entry."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import threading
from pathlib import Path

import pytest

from hyperspace import glguard

moderngl = pytest.importorskip("moderngl")

ROOT = Path(__file__).resolve().parents[2]
ALLOW = ROOT / "tools" / "glguard_allow.json"
DEBT = ROOT / "docs" / "DEBT.md"
WARM = 5                 # frames drawn before the guard watches: first-frame allocations
FRAMES = 45              # frames watched: past the field range's period and lag
SIZE = (320, 200)


def _allowed() -> dict[str, str]:
    return json.loads(ALLOW.read_text())["sites"]


def _key(kind: str, site: str) -> str:
    return f"{kind} {site}"


def test_a_read_into_client_memory_is_recorded_with_its_site(ctx):
    fbo = ctx.simple_framebuffer((8, 8))
    with glguard.watching() as g:
        fbo.read()
        fbo.read_into(bytearray(8 * 8 * 3))
    assert g.sites() == {("readback", f"{__name__}:test_a_read_into_client_memory_is_recorded_with_its_site"): 2}


def test_a_read_into_a_buffer_and_an_upload_from_one_are_not_recorded(ctx):
    fbo = ctx.simple_framebuffer((8, 8))
    tex = ctx.texture((8, 8), 4)
    buf = ctx.buffer(reserve=8 * 8 * 4)
    with glguard.watching() as g:
        fbo.read_into(buf, components=4)
        tex.read_into(buf)
        tex.write(buf)
    assert g.sites() == {}


def test_an_upload_from_memory_a_buffer_read_a_finish_and_a_query_result_are_each_their_kind(ctx):
    tex = ctx.texture((8, 8), 4)
    buf = ctx.buffer(reserve=16)
    q = ctx.query(time=True)
    with q:
        pass
    with glguard.watching() as g:
        tex.write(bytes(8 * 8 * 4))
        buf.read()
        ctx.finish()
        _ = q.elapsed
    assert {k for k, _ in g.sites()} == {"upload", "buffer_read", "finish", "query"}


def test_another_threads_calls_pass_through_unrecorded(ctx):
    fbo = ctx.simple_framebuffer((4, 4))
    with glguard.watching(thread=threading.get_ident() + 1) as g:
        fbo.read()
    assert g.sites() == {}


def test_timed_calls_keep_their_durations_and_frame_hands_over_the_frames_calls(ctx):
    fbo = ctx.simple_framebuffer((4, 4))
    with glguard.watching(timed=True) as g:
        fbo.read()
        calls = g.frame()
        fbo.read()
    assert len(calls) == 1 and calls[0].kind == "readback" and calls[0].ms >= 0.0
    assert calls[0].chain[0] == calls[0].site
    (seen,) = g.seen.values()
    assert seen.count == 2 and len(seen.ms) == 2 and seen.max_ms >= 0.0
    assert len(g.frame()) == 1


def test_uninstall_puts_every_method_back_and_a_second_guard_is_refused():
    before = (moderngl.Framebuffer.read, moderngl.Texture.write, moderngl.Query.__dict__["elapsed"])
    g = glguard.install()
    try:
        assert moderngl.Framebuffer.read is not before[0]
        with pytest.raises(RuntimeError):
            glguard.install()
        assert glguard.current() is g
    finally:
        g.uninstall()
    assert (moderngl.Framebuffer.read, moderngl.Texture.write,
            moderngl.Query.__dict__["elapsed"]) == before
    assert glguard.current() is None


def test_of_package_keeps_only_the_packages_sites():
    sites = {("readback", "hyperspace.fx:FxChain.field_range"): 1,
             ("readback", "tests.render.x:test_y"): 3, ("query", "hyperspace_tools:z"): 1}
    assert glguard.of_package(sites) == {("readback", "hyperspace.fx:FxChain.field_range"): 1}


def test_every_allowed_site_stands_on_a_debt_entry():
    slugs = set(re.findall(r"^### (\S+)$", DEBT.read_text(), re.MULTILINE))
    allowed = _allowed()
    assert allowed, "the allowlist is read"
    for key, slug in allowed.items():
        kind, _, where = key.partition(" ")
        assert kind in glguard.KINDS and ":" in where, key
        assert slug in slugs, f"{key} names DEBT {slug!r}, which DEBT.md does not have"


def _golden():
    if "golden_frames" in sys.modules:
        return sys.modules["golden_frames"]
    spec = importlib.util.spec_from_file_location("golden_frames", ROOT / "tools" / "golden_frames.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["golden_frames"] = mod
    spec.loader.exec_module(mod)
    return mod


def _sites_of_fixture(gf, ctx, slug: str) -> dict[tuple[str, str], int]:
    """One golden fixture's waiting calls of the package over `FRAMES` frames,
    after `WARM`; its rig is closed and its GL objects freed before this returns."""
    with gf.shared_programs(ctx):
        rig = gf.Rig(slug, "present", ctx)
        try:
            section = gf.rig_section(rig, slug)
            spec = gf.read_graph(section, effects={n.partition(".")[0] for n in rig.fx.specs})
            rig.renderer.wiring = spec.wiring()
            targets = [gf._target(ctx, SIZE, 0) for _ in gf.STATES]
            views = gf.state_views(gf.STATES, SIZE, targets)
            for _ in range(WARM):
                rig.frame(views, SIZE, 1.0)
            with glguard.watching() as g:
                for _ in range(FRAMES):
                    rig.frame(views, SIZE, 1.0)
        finally:
            rig.close()
            gf._PARK.use()
    return glguard.of_package(g.sites())


@pytest.mark.slow
def test_every_fixture_patchs_frames_wait_only_where_the_allowlist_says():
    """Each golden fixture drawn through the real renderer, hands present, on
    two outputs: after `WARM` frames, `FRAMES` frames make no waiting call of
    the package's but the allowlist's, and every entry is one of them."""
    import gc

    gf = _golden()
    try:
        ctx = gf.context()
    except Exception as e:  # noqa: BLE001 — any GL failure means skip
        pytest.skip(f"no standalone GL context available: {e}")
    seen: dict[str, set[str]] = {}
    for slug in gf.FIXTURE_LOADABLES:
        for kind, where in _sites_of_fixture(gf, ctx, slug):
            seen.setdefault(_key(kind, where), set()).add(slug)
        gf.context()
        gc.collect()        # the rig's GL objects, freed now, on its own context (gc_mode auto)
    allowed = _allowed()
    new = {k: sorted(v) for k, v in seen.items() if k not in allowed}
    assert not new, ("GL calls that wait for the GPU, made by the frame and not in "
                     f"tools/glguard_allow.json (ARCHITECTURE §2, \"GL calls that wait\"): {new}")
    gone = sorted(k for k in allowed if k not in seen)
    assert not gone, f"allowed sites no fixture makes any more: take them out of the allowlist: {gone}"
