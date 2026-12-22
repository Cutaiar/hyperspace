#!/usr/bin/env python3
"""The forces set's demo (spawnable/forces/): the turning scene moshed by its
own motion with a force added to that motion, drawn offscreen by the real
renderer through the patches' own wired graph (Flow, the force's field nodes,
Mosh and its Delay).

  uv run python tools/forces_demo.py --out <dir>            # forces-demo.mp4 + a sheet
  uv run python tools/forces_demo.py --out <dir> --only 2,5 --no-video

The tesseract wears a Test card, so straight lines show how far a force moves
them. Each segment starts clean (a new renderer: an empty Delay) and shows, in the
corner, the field the Mosh is dragged by, grey-promoted after a Scale ×40 so
a push of a hundredth of a frame height reads (red: x, green: y; mid-grey
none). The well is `force-well` spliced onto `mosh-melt`'s field wire, as a
drop on that cable would. Videos stay out of the repository.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import moderngl
import numpy as np
from catalog_demo import FPS, H, W, encoder, font
from PIL import Image, ImageDraw

from hyperspace import geometry
from hyperspace import graph as G
from hyperspace.fx import FxState
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.patterns import NAMES as PATTERN_NAMES
from hyperspace.render import Renderer
from hyperspace.view import PATTERN, SHAPE, PatternState, ShapeState, ViewState

ROOT = Path(__file__).resolve().parents[1] / "spawnable"
SHOW = "scale.40"      # the inset's own Scale, numbered clear of any a patch holds
REFRESH = 0.08        # Mosh Refresh in every segment, healed by fade: the source keeps coming back, so a fall streaks
CARD = 40             # the Test card on the shape's faces
GAIN = 40.0
IW, IH = W // 4, H // 4


def view() -> ViewState:
    """The turning tesseract, filling the frame (a Test card on its faces)."""
    shape = ShapeState.at(form=geometry.shape_index("Celestial tesseract"),
                          ang=[0.3, 0.2, 0.1, 0.0, 0.0, 0.0], pitch=0.18, faces=True,
                          lines=False, points=False, bright=2.2, speed=0.3, zoom=1.5)
    return ViewState(nodes={SHAPE: shape,
                            PATTERN: PatternState(mode=PATTERN_NAMES.index("plaid"))})


def doc(name: str) -> dict:
    return json.loads(next(ROOT.glob(f"*/{name}.json")).read_text())


def splice(host: dict, force: dict, into: str) -> dict:
    """`force` (a field in, a field out) dropped on the host's wire into
    `into`: the wire's source feeds the force's inlet, its outlet takes `into`."""
    cut = next(w for w in host["wires"] if w["to"] == into)
    inlet = next(p for p in force["ports"] if "to" in p)
    outlet = next(p for p in force["ports"] if "from" in p)
    wires = [w for w in host["wires"] if w is not cut]
    return {**host, "name": f"{host['name']} + {force['name']}",
            "nodes": [*host["nodes"], *force["nodes"]],
            "wires": [*wires, *force["wires"], {"from": cut["from"], "to": inlet["to"]},
                      {"from": outlet["from"], "to": into}],
            "values": {**host["values"], **force["values"]}}


@dataclass
class Segment:
    title: str
    sub: str
    patch: dict
    values: dict
    each: Callable[[dict, float], None] | None = None
    seconds: float = 7.0


def segments() -> list[Segment]:
    melt, fall, well = doc("mosh-melt"), doc("force-mosh-fall"), doc("force-well")
    gravity = doc("force-mosh-gravity")

    def drops(vals: dict, t: float) -> None:
        # Mode empty for one frame every 3.5 s: the fall starts again from rest
        vals["accumulate.1"]["mode"] = 2 if t % 3.5 < 1.5 / FPS else 0

    def sweep(vals: dict, t: float) -> None:
        vals["line.1"]["angle"] = (t / 6.0 * math.tau) % math.tau

    def orbit(vals: dict, t: float) -> None:
        vals["point.1"].update(x=0.45 * math.cos(t * 0.9), y=0.45 * math.sin(t * 0.9))

    return [
        Segment("mosh melt, no force", "the picture dragged by its own motion: the baseline",
                melt, {}),
        Segment("force-mosh-fall: a steady fall", "Line Angle 4.712 (down), Scale × 0.004: "
                "everything slides down as it moves", fall, {"scale.1.mul": 0.004}),
        Segment("force-mosh-fall: wind", "Line Angle 0 (right), Scale × 0.006",
                fall, {"line.1.angle": 0.0, "scale.1.mul": 0.006}),
        Segment("force-mosh-fall: a current that turns", "Line Angle swept a full turn in 6 s",
                fall, {"scale.1.mul": 0.005}, sweep),
        Segment("force-mosh-gravity: a fall that builds up", "an Accumulate after the push: "
                "slow, then faster; emptied every 3.5 s to fall again", gravity,
                {"scale.1.mul": 0.0003, "accumulate.1.keep": 0.98}, drops),
        Segment("force-well on mosh-melt's field wire", "a pull toward a Point circling the "
                "middle, fading to nothing 0.4 frame heights out",
                splice(melt, well, "mosh.1.slot.1.field"), {"scale.2.mul": -0.012}, orbit),
    ]


class Stage:
    def __init__(self):
        self.ctx = moderngl.create_context(standalone=True)
        self.fbos = [self.ctx.framebuffer(color_attachments=[self.ctx.renderbuffer((W, H), 4)])
                     for _ in range(2)]

    def load(self, seg: Segment) -> Renderer:
        d = seg.patch
        inlet = next(p for p in d["ports"] if "to" in p)
        outlet = next(p for p in d["ports"] if "from" in p)
        field = next(w["from"] for w in d["wires"] if w["to"] == "mosh.1.slot.1.field")
        n, _, slot = SHOW.partition(".")
        section = {"frame": "wired",
                   "nodes": [*d["nodes"], {"kind": "effect", "file": n, "instance": int(slot)},
                             {"kind": "effect", "file": "testcard", "instance": CARD}],
                   "wires": [{"from": "pattern.1", "to": f"testcard.{CARD}.slot.1.image"},
                             {"from": f"testcard.{CARD}.slot.1", "to": "shape.1.faces"},
                             {"from": "shape.1", "to": "scene.geometry"},
                             {"from": "scene", "to": inlet["to"]}, *d["wires"],
                             {"from": field, "to": f"{SHOW}.slot.1.image"},
                             {"from": outlet["from"], "to": "output.1.image"},
                             {"from": f"{SHOW}.slot.1", "to": "output.2.image"}]}
        spec = G.read_graph(section, effects=set(FxState().specs))
        assert not spec.notes, spec.notes
        r = Renderer(self.ctx)
        r.ghost_of("hands.1").state.on = False
        r.wiring = spec.wiring()
        r.fx.state.hold(spec.effect_names())
        vals = r.fx.state.values
        for pid, v in {**d["values"], "mosh.1.refresh": REFRESH, "mosh.1.heal": 1, **seg.values}.items():
            node, key = pid.rsplit(".", 1)
            assert key in vals[node] or key == "on", f"{pid}: no such knob"
            vals[node][key] = v
        vals[SHOW].update(on=True, mul=GAIN)
        vals[f"testcard.{CARD}"].update(on=True, grid=6, line=4.0)
        return r

    def shot(self, r: Renderer, v, t: float) -> tuple[Image.Image, Image.Image]:
        views = [OutputDraw(Switches(), (W, H), target=f) for f in self.fbos]
        r.draw_outputs(v, W, H, 1.0, views, t_now=t)
        assert not r.fx.errors, r.fx.errors

        def px(f):
            return Image.fromarray(np.frombuffer(f.read(components=3), np.uint8)
                                   .reshape(H, W, 3)[::-1])
        return px(self.fbos[0]), px(self.fbos[1])


def compose(main: Image.Image, field: Image.Image, seg: Segment, k: int, n: int) -> Image.Image:
    im = main.copy()
    im.paste(field.resize((IW, IH), Image.BILINEAR), (W - IW - 24, 24))
    d = ImageDraw.Draw(im)
    d.rectangle((W - IW - 25, 23, W - 24, 24 + IH), outline=(90, 90, 90))
    d.text((W - 24, 30 + IH), f"the field into the Mosh, ×{GAIN:.0f}", font=font(13),
           fill=(160, 160, 160), anchor="ra")
    band = np.asarray(im, dtype=np.float32)
    fade = np.clip((np.arange(H) - (H - 150)) / 60, 0, 0.8)[:, None, None]
    im = Image.fromarray((band * (1 - fade)).astype(np.uint8))
    d = ImageDraw.Draw(im)
    d.text((40, H - 92), seg.title, font=font(30), fill=(235, 235, 235))
    d.text((40, H - 50), seg.sub, font=font(16), fill=(255, 92, 92))
    d.text((W - 40, H - 86), f"{k}/{n}", font=font(14), fill=(120, 120, 120), anchor="ra")
    return im


def run(out: Path, video: bool, only: set[int]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    stage, segs = Stage(), segments()
    ff = None
    if video:
        if shutil.which("ffmpeg") is None:
            raise SystemExit("ffmpeg is not on the PATH (or pass --no-video)")
        ff = encoder(out / "forces-demo.mp4")
    stills = []
    for k, seg in enumerate(segs, 1):
        if only and k not in only:
            continue
        r, v, t = stage.load(seg), view(), 2.0
        frames = int(seg.seconds * FPS)
        for f in range(frames):
            if seg.each is not None:
                seg.each(r.fx.state.values, f / FPS)
            im = compose(*stage.shot(r, v, t), seg, k, len(segs))
            if f == int(frames * 0.7):
                stills.append(im)
            if ff is not None:
                ff.stdin.write(im.tobytes())
            v.integrate(1 / FPS)
            t += 1 / FPS
        print(f"{k}/{len(segs)} {seg.title}", flush=True)
    if ff is not None:
        ff.stdin.close()
        ff.wait()
        print("wrote", out / "forces-demo.mp4")
    tw, th = W // 3, H // 3
    sheet = Image.new("RGB", (min(3, len(stills)) * tw, -(-len(stills) // 3) * th), "black")
    for k, im in enumerate(stills):
        sheet.paste(im.resize((tw, th), Image.LANCZOS), ((k % 3) * tw, (k // 3) * th))
    sheet.save(out / "forces-sheet.png", optimize=True)
    print("wrote", out / "forces-sheet.png")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--no-video", action="store_true")
    ap.add_argument("--only", default="", help="segment numbers, comma-separated")
    a = ap.parse_args()
    run(a.out, not a.no_video, {int(x) for x in a.only.split(",") if x})
