"""What sharing pictures with clients in other processes costs the render frame
(`media.shared`): output 1 drawn by the real `Renderer`, with 0, 1 and 2
clients holding output 1's picture and an atlas of 40 node thumbnails.

    uv run python -m tools.picture_spike.share_cost                       # a stand-in publisher
    uv run python -m tools.picture_spike.share_cost --publisher syphon    # on the Mac: Syphon servers
    uv run python -m tools.picture_spike.share_cost --kinds --publisher syphon   # each kind a panel asks for

Run from `hyperspace-python/`. Each case runs `--frames` frames after
`--warm`; each frame is timed as the wall ms between a `ctx.finish()` before
the draw and one after `Shared.frame` (so the GPU's work counts, as the
spike's finish run does), and `Shared.frame` alone on the CPU. The cases:

- **0 clients**: nothing asked; output 1 carries no extra publisher.
- **N clients, idle**: each holds output 1's picture and the atlas of 40
  thumbnails (a stand-in for the deck's thumbnails: 40 textures of 192×108),
  none of which is copied anew, so an atlas publish draws no cell.
- **N clients, active**: as idle, every thumbnail copied anew every frame,
  so every atlas publish (at most `NODES_HZ` a second) draws all 40 cells.
- **1 panel**: what a panel in its own process holds with every picture
  page open: output 1's picture and three atlases of 40 cells (the node
  thumbnails, the effect picker's tiles and the media folder's thumbnails,
  each a stand-in of 40 textures), every cell changed every frame.

With ``--kinds`` it measures instead what each picture a panel process asks
for costs the frame, one client holding one kind at a time against none:

- **swatch**: the pattern node's 17 swatches as an atlas, the real
  `Renderer` drawing one a frame (`want_swatches`), each copied into its
  cell when drawn again, the atlas published at most `NODES_HZ` a second.
- **wire**: the shape node's wireframe in a 512 square, the real
  `Renderer` drawing it each frame (`want_wire`), published each frame.
- **channel** and **backdrop**: a 1920×1080 picture published each frame
  (the channel's read and the backdrop's copy are the renderer's work the
  in-process panel pays as well; this is what the publish adds).
- **patch**: 40 loadable patches' thumbnails as an atlas, drawn once,
  published at most `NODES_HZ` a second.
- **pages**: 80 node thumbnails as two atlases of 40, every one copied anew
  every frame.

The frames run back to back, not paced: the atlas's rate follows a clock
that advances 1/60 s a frame. With ``--publisher syphon`` (macOS) the
publishers are `media.syphonclient.SyphonOut`, so the figures include Syphon's
copy; with the stand-in they are what this module and output 1's tap cost.
The numbers mean something only on the Mac the app runs on."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))

NODES = [f"node.{k}" for k in range(40)]


class StandIn:
    """A publisher that takes the picture and does nothing with it."""

    kind, status, fps, readback_ms = "stand-in", "sending", 0.0, 0.0

    def __init__(self, name, ctx):
        self.name = name

    def publish(self, tex, t):
        pass

    def fail(self, why):
        self.status = f"error: {why}"

    def close(self):
        pass


class Thumbs:
    """40 thumbnails, each copied anew when `touch` says so."""

    def __init__(self, ctx):
        self.tex = {n: ctx.texture((192, 108), 4) for n in NODES}
        for k, t in enumerate(self.tex.values()):
            t.write(bytes([k * 6 % 256, 80, 200, 255]) * (192 * 108))
        self.made = dict.fromkeys(NODES, 0.0)

    def touch(self, t):
        for n in NODES:
            self.made[n] = t

    def get(self, name):
        return self.tex.get(name)

    def shade(self, name):
        return 1.0

    def want(self, how):
        pass


def _ms(xs):
    xs = sorted(xs)
    if not xs:
        return {}
    return {"p50": round(statistics.median(xs), 3), "p99": round(xs[min(len(xs) - 1, int(len(xs) * 0.99))], 3),
            "mean": round(statistics.fmean(xs), 3)}


def run(a) -> dict:
    import moderngl
    from support.outputs import fbo, rig, scene_view

    from hyperspace.media import shared
    from hyperspace.outputs import Offscreen, OutputDraw, Switches

    ctx = moderngl.create_context(standalone=True)
    w, h = (int(v) for v in a.size.split("x"))
    if a.publisher == "syphon":
        from hyperspace.media.syphonclient import SyphonOut as make
    else:
        make = StandIn
    r = rig(ctx, effects=("warp.1",), dim=0.8)
    win = fbo(ctx, w, h)
    s = scene_view()
    thumbs = Thumbs(ctx)
    deck = SimpleNamespace(renderer=SimpleNamespace(thumbs=thumbs))
    cases = [(0, "idle"), (1, "idle"), (1, "active"), (2, "idle"), (2, "active"), (1, "panel")]
    atlases = [shared.atlas_key(k, 1) for k in shared.ATLASES]
    out = {"gl": ctx.info.get("GL_RENDERER"), "size": [w, h], "publisher": a.publisher,
           "frames": a.frames, "cases": []}
    for clients, state in cases:
        t = [0.0]
        sh = shared.Shared(make, clock=lambda t=t: t[0])
        whole, frame_cpu, atlas = [], [], []
        for n in range(a.warm + a.frames):
            t[0] += 1 / 60
            for c in range(clients):
                sh.ask_onair(f"client.{c}")
                for key in atlases if state == "panel" else atlases[:1]:
                    sh.ask_atlas(f"client.{c}", key, shared.NodeCells(deck),
                                 {n: (n, "picture") for n in NODES})
            if state in ("active", "panel"):
                thumbs.touch(t[0])
            before = sum(p.frames for k, p in sh.pics.items() if k != shared.ONAIR)
            ctx.finish()
            t0 = time.perf_counter()
            rider = sh.onair(ctx, Offscreen)
            views = [OutputDraw(Switches(), (w, h), target=win,
                                publish=[rider] if rider is not None else [],
                                tap=rider.tap if rider is not None else None)]
            r.draw_outputs(s, w, h, 1.0, views, t_now=t[0])
            c0 = time.thread_time()
            sh.frame(ctx)
            c1 = time.thread_time()
            ctx.finish()
            t1 = time.perf_counter()
            if n >= a.warm:
                whole.append((t1 - t0) * 1e3)
                frame_cpu.append((c1 - c0) * 1e3)
                if sum(p.frames for k, p in sh.pics.items() if k != shared.ONAIR) > before:
                    atlas.append((t1 - t0) * 1e3)
        published = {k: p.frames for k, p in sh.pics.items()}
        sh.close()
        out["cases"].append({"clients": clients, "state": state, "frame_ms": _ms(whole),
                             "shared_frame_cpu_ms": _ms(frame_cpu), "atlas_frames_ms": _ms(atlas),
                             "published": published})
        print(f"{clients} client(s), {state}: frame {_ms(whole)}, Shared.frame CPU {_ms(frame_cpu)}, "
              f"frames with an atlas publish {_ms(atlas)}; published {published}", flush=True)
    return out


class Still:
    """A whole picture's source (`media.shared`'s `Whole`): one texture, a new picture every frame."""

    def __init__(self, tex):
        self.tex = tex

    def want(self):
        pass

    def get(self):
        return self.tex, (0.0, 1.0), (1.0, 0.0)

    def mark(self):
        return None


class Fixed:
    """An atlas's source (`Cells`) of textures that never change once made."""

    def __init__(self, tex):
        self.tex = tex

    def want(self, how):
        pass

    def get(self, name):
        tex = self.tex.get(name)
        return None if tex is None else (tex, (0.0, 1.0), (1.0, 0.0))

    def mark(self, name):
        return 1

    def shade(self, name):
        return 1.0


def run_kinds(a) -> dict:
    """Each kind a panel process asks for, held by one client, against none
    (see the module)."""
    import moderngl
    from support.outputs import fbo, rig, scene_view

    from hyperspace.media import shared
    from hyperspace.outputs import OutputDraw, Switches
    from hyperspace.render import N_PATTERNS
    from hyperspace.surface import pictures
    from hyperspace.view import PATTERN, SHAPE

    ctx = moderngl.create_context(standalone=True)
    w, h = (int(v) for v in a.size.split("x"))
    if a.publisher == "syphon":
        from hyperspace.media.syphonclient import SyphonOut as make
    else:
        make = StandIn
    r = rig(ctx, effects=("warp.1",), dim=0.8)
    win = fbo(ctx, w, h)
    s = scene_view()
    big = ctx.texture((1920, 1080), 4)
    patches = {f"patch.{k}": ctx.texture((320, 180), 4) for k in range(40)}
    many = [f"node.{k}" for k in range(80)]
    thumbs = Thumbs(ctx)
    thumbs.tex = {n: ctx.texture((192, 108), 4) for n in many}
    thumbs.made = dict.fromkeys(many, 0.0)
    deck = SimpleNamespace(renderer=SimpleNamespace(thumbs=thumbs))

    def hold(sh, kind):
        c = "panel"
        if kind == "swatch":
            sh.ask_atlas(c, shared.atlas_key(shared.SWATCHES, 1), pictures._SwatchCells(r),
                         {f"{PATTERN}:{m}": (f"{PATTERN}:{m}", "") for m in range(N_PATTERNS)})
        elif kind == "wire":
            sh.ask_whole(c, shared.whole_key(shared.WIRE, 1), pictures._WirePicture(r, SHAPE, 512))
        elif kind in ("channel", "backdrop"):
            sh.ask_whole(c, shared.whole_key(kind, 1, "a" if kind == "channel" else ""), Still(big))
        elif kind == "patch":
            sh.ask_atlas(c, shared.atlas_key(shared.PATCHES, 1), Fixed(patches), {n: (n, "") for n in patches})
        elif kind == "pages":
            for p in range(2):
                names = many[p * shared.CELLS:(p + 1) * shared.CELLS]
                sh.ask_atlas(c, shared.atlas_key(shared.NODES, 1, p), shared.NodeCells(deck),
                             {n: (n, "picture") for n in names})

    out = {"gl": ctx.info.get("GL_RENDERER"), "size": [w, h], "publisher": a.publisher,
           "frames": a.frames, "kinds": []}
    for kind in ("none", "swatch", "wire", "channel", "backdrop", "patch", "pages", "none"):
        t = [0.0]
        sh = shared.Shared(make, clock=lambda t=t: t[0])
        whole, frame_cpu, share = [], [], []
        for n in range(a.warm + a.frames):
            t[0] += 1 / 60
            if kind != "none":
                hold(sh, kind)
            if kind == "pages":
                for name in many:
                    thumbs.made[name] = t[0]
            ctx.finish()
            t0 = time.perf_counter()
            views = [OutputDraw(Switches(), (w, h), target=win, publish=[], tap=None)]
            r.draw_outputs(s, w, h, 1.0, views, t_now=t[0])
            ctx.finish()
            tm = time.perf_counter()
            c0 = time.thread_time()
            sh.frame(ctx)
            c1 = time.thread_time()
            ctx.finish()
            t1 = time.perf_counter()
            if n >= a.warm:
                whole.append((t1 - t0) * 1e3)
                share.append((t1 - tm) * 1e3)
                frame_cpu.append((c1 - c0) * 1e3)
        published = {k: p.frames for k, p in sh.pics.items()}
        sh.close()
        out["kinds"].append({"kind": kind, "frame_ms": _ms(whole), "shared_frame_ms": _ms(share),
                             "shared_frame_cpu_ms": _ms(frame_cpu), "published": published})
        print(f"{kind}: frame {_ms(whole)}, Shared.frame with the GPU {_ms(share)}, "
              f"CPU {_ms(frame_cpu)}; published {published}", flush=True)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--frames", type=int, default=300)
    ap.add_argument("--warm", type=int, default=60)
    ap.add_argument("--size", default="1920x1080", help="output 1's size")
    ap.add_argument("--publisher", choices=("stand-in", "syphon"), default="stand-in")
    ap.add_argument("--kinds", action="store_true", help="each picture kind a panel process asks for")
    ap.add_argument("--json", type=Path, help="write the figures here")
    a = ap.parse_args(argv)
    doc = run_kinds(a) if a.kinds else run(a)
    if a.json is not None:
        a.json.write_text(json.dumps(doc, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
