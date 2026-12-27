"""Feed-forward style transfer with both pictures moving: restyle a folder of base frames by a folder of control frames.

    python live_style.py --base BASE --control CONTROL --out OUT --weights WEIGHTS

Frames are read in name order and paired one to one; the shorter folder repeats. OUT gets a
folder of frames for each mode, `sheet.jpg` comparing the modes, and `report.json` with
milliseconds a frame and steadiness. Needs torch, numpy, pillow and opencv. `--device mps` on a Mac;
`--bench N` times N repeats of the first pair and writes no pictures.

WEIGHTS holds two files, from Hugging Face:
    vgg_normalised.pth  datnguyentien204/Sty_TR2_38, experiments/vgg_normalised.pth
                        sha256 804ca2835ecf7539f0cd2a7ac3c18ce81e6f8468969ae7117ac0c148d286bb4a
    decoder.pth         the space tidalove/adain, decoder.pth
                        sha256 730aa53686c21cd05f7282dceb7beac9994ff9d695dfafc91fb76a6844368868

Modes (the control is the style):
    published  the control's statistics over its whole picture, on the whole base
    lit        its statistics over its lit part, on the whole base
    shape      the same, on the control's shape only; the base elsewhere is untouched
    place      statistics in a window about each point, on the shape only
    detail     as place, with the control's own feature detail mixed in
    magenta    another network (Ghiasi and others, 2017), its style read from inside the
               control's lit part, on the shape only; needs onnx, onnxruntime and one more file:
                   magenta.onnx  nkyygitt/magenta-style-transfer-onnx, style_transfer.onnx
                       sha256 e2ab8d62713c150060cbd4cfde0dcd5ee5da19271351e8b405d376eaad0c8c33
    magenta-all  the same, on the whole base
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import statistics
import time
from pathlib import Path
from typing import ClassVar

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from torch import nn

MODES = ("published", "lit", "shape", "place", "detail", "magenta", "magenta-all")
SHA256 = {
    "vgg_normalised.pth": "804ca2835ecf7539f0cd2a7ac3c18ce81e6f8468969ae7117ac0c148d286bb4a",
    "decoder.pth": "730aa53686c21cd05f7282dceb7beac9994ff9d695dfafc91fb76a6844368868",
    "magenta.onnx": "e2ab8d62713c150060cbd4cfde0dcd5ee5da19271351e8b405d376eaad0c8c33",
}


class TensorsOnly(pickle.Unpickler):
    """The first file is an old-style pickle, which `weights_only` refuses: this builds tensors
    and refuses everything else."""

    ALLOWED: ClassVar = {("collections", "OrderedDict"), ("torch._utils", "_rebuild_tensor_v2"),
                         ("torch._utils", "_rebuild_tensor"), ("torch", "FloatStorage"),
                         ("torch", "LongStorage")}

    def find_class(self, module, name):
        if (module, name) in self.ALLOWED:
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"refused {module}.{name}")


class SafePickle:
    Unpickler = TensorsOnly
    load = staticmethod(lambda f, **k: TensorsOnly(f, **k).load())


def checked(path: Path) -> Path:
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256[path.name]:
        raise SystemExit(f"{path} is not the file this was tested with")
    return path


def read_weights(path: Path) -> dict:
    checked(path)
    try:
        return torch.load(path, map_location="cpu", weights_only=True)
    except pickle.UnpicklingError:
        return torch.load(path, map_location="cpu", weights_only=False, pickle_module=SafePickle)


def conv(a: int, b: int) -> list[nn.Module]:
    return [nn.ReflectionPad2d(1), nn.Conv2d(a, b, 3), nn.ReLU()]


def encoder() -> nn.Sequential:
    """VGG-19 up to relu4_1."""
    pool = [nn.MaxPool2d(2, 2, 0, ceil_mode=True)]
    return nn.Sequential(nn.Conv2d(3, 3, 1), *conv(3, 64), *conv(64, 64), *pool,
                         *conv(64, 128), *conv(128, 128), *pool, *conv(128, 256),
                         *conv(256, 256), *conv(256, 256), *conv(256, 256), *pool,
                         *conv(256, 512))


def decoder() -> nn.Sequential:
    up = [nn.Upsample(scale_factor=2)]
    return nn.Sequential(*conv(512, 256), *up, *conv(256, 256), *conv(256, 256),
                         *conv(256, 256), *conv(256, 128), *up, *conv(128, 128),
                         *conv(128, 64), *up, *conv(64, 64), nn.ReflectionPad2d(1),
                         nn.Conv2d(64, 3, 3))


def fill(net: nn.Module, weights: dict) -> nn.Module:
    """The file's tensors into the net's, in order (files name their layers differently)."""
    mine = list(net.state_dict().values())
    theirs = list(weights.values())[: len(mine)]
    for a, b in zip(mine, theirs, strict=True):
        if a.shape != b.shape:
            raise SystemExit(f"weights do not fit: {tuple(a.shape)} and {tuple(b.shape)}")
        a.copy_(b)
    return net.eval()


def box(x: torch.Tensor, k: int) -> torch.Tensor:
    return F.avg_pool2d(F.pad(x, [k // 2] * 4, mode="replicate"), k, 1)


def stats(f: torch.Tensor, w: torch.Tensor | None = None) -> tuple[torch.Tensor, torch.Tensor]:
    """Each channel's mean and spread, over the weight `w`."""
    w = torch.ones_like(f[:, :1]) if w is None else w
    w = w / (w.sum() + 1e-6)
    mean = (f * w).sum((2, 3), True)
    return mean, ((f - mean) ** 2 * w).sum((2, 3), True).clamp_min(1e-8).sqrt()


class Magenta:
    """The ONNX file cut in two at its style vector, so the vector can be held steady, and its
    picture size freed (the file fixes 256 by 256)."""

    VECTOR = "StatefulPartitionedCall/bottleneck/Mean:0"

    def __init__(self, path: Path, size: tuple[int, int], device: str):
        import onnx
        import onnxruntime as ort

        model = onnx.load(checked(path))
        model.graph.ClearField("value_info")
        end = model.graph.output[0].name
        for i in model.graph.input:
            if i.name == "content":
                i.type.tensor_type.shape.dim[1].dim_value = size[1]
                i.type.tensor_type.shape.dim[2].dim_value = size[0]
        del model.graph.output[0].type.tensor_type.shape.dim[:]
        have = ort.get_available_providers()
        want = {"mps": ["CoreMLExecutionProvider"], "cpu": [],
                "cuda": ["CUDAExecutionProvider", "ROCMExecutionProvider", "MIGraphXExecutionProvider"]}
        run_on = [p for p in want[device] if p in have] + ["CPUExecutionProvider"]
        self.providers = run_on

        def part(takes: list[str], makes: str):
            made_by = {o: n for n in model.graph.node for o in n.output}
            need, todo = set(), [makes]
            while todo:
                name = todo.pop()
                node = made_by.get(name)
                if name in takes or node is None or id(node) in need:
                    continue
                need.add(id(node))
                todo += node.input
            nodes = [n for n in model.graph.node if id(n) in need]
            used = {i for n in nodes for i in n.input}
            ins = [i for i in model.graph.input if i.name in takes]
            if self.VECTOR in takes:
                ins.append(onnx.helper.make_tensor_value_info(self.VECTOR, 1, [1, 768, 1, 1]))
            out = onnx.helper.make_tensor_value_info(makes, 1, None)
            graph = onnx.helper.make_graph(nodes, "part", ins, [out],
                                           [w for w in model.graph.initializer if w.name in used])
            whole = onnx.helper.make_model(graph, opset_imports=model.opset_import)
            whole.ir_version = model.ir_version
            return ort.InferenceSession(whole.SerializeToString(), providers=run_on)

        self.style, self.draw = part(["style"], self.VECTOR), part(["content", self.VECTOR], end)

    def vector(self, picture: np.ndarray) -> np.ndarray:
        a = cv2.resize(picture, (256, 256), interpolation=cv2.INTER_AREA)
        return self.style.run(None, {"style": a[None].astype(np.float32) / 255})[0]

    def __call__(self, picture: torch.Tensor, vector: np.ndarray) -> torch.Tensor:
        a = picture.permute(0, 2, 3, 1).float().cpu().numpy()
        out = self.draw.run(None, {"content": a, self.VECTOR: vector})[0]
        return torch.from_numpy(out).permute(0, 3, 1, 2)


def inside(control: np.ndarray, lit: float) -> np.ndarray:
    """A square of the control that is mostly lit, as large as can be and near the shape's middle:
    its colours and pattern, little of its ground."""
    on = (control.max(-1) > lit * 255).astype(np.float32)
    y, x = np.nonzero(on)
    if len(y) < 100:
        return control
    (y0, y1), (x0, x1) = np.percentile(y, (20, 80)), np.percentile(x, (20, 80))
    whole = max(y1 - y0, x1 - x0, 48)
    gy, gx = np.ogrid[: on.shape[0], : on.shape[1]]
    away = np.hypot(gy - (y0 + y1) / 2, gx - (x0 + x1) / 2) / whole
    for share in (1.0, 0.7, 0.5, 0.35, 0.25):
        side = max(int(whole * share), 32)
        full = cv2.boxFilter(on, -1, (side, side), borderType=cv2.BORDER_CONSTANT)
        cy, cx = np.unravel_index(np.argmax(full - 0.2 * away), on.shape)
        if full[cy, cx] > 0.8:
            break
    top, left = max(cy - side // 2, 0), max(cx - side // 2, 0)
    return control[top:top + side, left:left + side]


class Live:
    """One stream. `hold` keeps that share of the last frame's whole-picture statistics;
    `settle` keeps that share of the last result, carried along by the base's motion."""

    def __init__(self, weights: Path, device: str, size: tuple[int, int], control_scale: float,
                 hold: float, half: bool, settle: float = 0.0,
                 lit: float = 0.1, close: int = 20):
        self.dtype = torch.float16 if half else torch.float32
        to = {"device": device, "dtype": self.dtype}
        self.weights, self.to, self.enc, self.dec, self.magenta = weights, to, None, None, None
        self.device, self.hold, self.kept = device, hold, {}
        self.lit, self.close = lit, close
        self.settle, self.last, self.last_grey = settle, None, None
        self.flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST)
        self.size = tuple(n // 8 * 8 for n in size)
        self.control_size = tuple(max(int(n * control_scale) // 8 * 8, 64) for n in self.size)

    def steady(self, name: str, got: tuple) -> tuple:
        was = self.kept.get(name)
        if was is not None and self.hold > 0:
            got = tuple(self.hold * a + (1 - self.hold) * b for a, b in zip(was, got, strict=True))
        self.kept[name] = got
        return got

    def tensor(self, a: np.ndarray, size: tuple[int, int]) -> torch.Tensor:
        a = cv2.resize(a, size, interpolation=cv2.INTER_AREA)
        t = torch.from_numpy(a).to(self.device).permute(2, 0, 1)[None]
        return t.to(self.dtype) / 255

    def mask(self, control: np.ndarray) -> torch.Tensor:
        """1 where the control is lit, 360 lines high; gaps between lines up to twice `close`
        pixels are filled."""
        h = 360
        lit = self.tensor(control, (round(control.shape[1] * h / control.shape[0]), h))
        lit = (lit.amax(1, True) > self.lit).to(self.dtype)
        if self.close > 0:
            k, p = 2 * self.close + 1, self.close
            for sign in (1, -1):
                lit = sign * F.max_pool2d(F.max_pool2d(sign * lit, (k, 1), 1, (p, 0)), (1, k), 1, (0, p))
        return lit

    def settled(self, out: torch.Tensor, base: np.ndarray) -> torch.Tensor:
        """`out` mixed with the last result moved as the base moved (flow on the CPU)."""
        if self.settle <= 0:
            return out
        w, h = self.size
        grey = cv2.cvtColor(cv2.resize(base, self.size, interpolation=cv2.INTER_AREA),
                            cv2.COLOR_RGB2GRAY)
        if self.last is not None:
            v = self.flow.calc(grey, self.last_grey, None)
            x, y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
            at = np.stack([(x + v[..., 0] + 0.5) * 2 / w - 1, (y + v[..., 1] + 0.5) * 2 / h - 1], -1)
            at = torch.from_numpy(at.astype(np.float32))[None].to(self.device, out.dtype)
            was = F.grid_sample(self.last, at, align_corners=False)
            out = self.settle * was + (1 - self.settle) * out
        self.last, self.last_grey = out, grey
        return out

    @torch.no_grad()
    def frame(self, base: np.ndarray, control: np.ndarray, mode: str, strength: float,
              sharp: float) -> np.ndarray:
        """Base and control as (H, W, 3) uint8; the result at the base's own size."""
        b, c = self.tensor(base, self.size), self.tensor(control, self.control_size)
        lit = self.mask(control)
        if mode.startswith("magenta"):
            if self.magenta is None:
                self.magenta = Magenta(self.weights / "magenta.onnx", self.size, self.device)
            style, = self.steady("style", (self.magenta.vector(inside(control, self.lit)),))
            own = self.magenta.vector(base) if strength < 1 else style
            out = self.magenta(b, style * strength + own * (1 - strength)).to(b)
            return self.finish(self.settled(out, base), base, b, lit, sharp, mode == "magenta")
        if self.enc is None:
            self.enc = fill(encoder(), read_weights(self.weights / "vgg_normalised.pth")).to(**self.to)
            self.dec = fill(decoder(), read_weights(self.weights / "decoder.pth")).to(**self.to)
        fb, fc = self.enc(b), self.enc(c)
        w = F.interpolate(lit, fc.shape[-2:], mode="area")
        mean_b, std_b = self.steady("base", stats(fb))
        plain = (fb - mean_b) / std_b

        def up(x: torch.Tensor) -> torch.Tensor:
            return F.interpolate(x, fb.shape[-2:], mode="bilinear")

        if mode == "published":
            m, s = self.steady("control", stats(fc))
            out = plain * s + m
        else:
            m, s = self.steady("control", stats(fc, w))
            if mode in ("place", "detail"):
                k = max(fc.shape[-2] // 7, 1) | 1
                near = box(w, k) + 1e-3
                here = box(fc * w, k) / near
                spread = (box(fc * fc * w, k) / near - here**2).clamp_min(0).sqrt()
                if mode == "place":
                    out = plain * up(0.5 * spread + 0.5 * s) + up(here)
                else:
                    out = plain * 0.55 * up(spread) + up(here + 0.45 * (fc - here))
            else:
                out = plain * s + m
        out = self.settled(self.dec(out * strength + fb * (1 - strength)), base)
        return self.finish(out, base, b, lit, sharp, mode in ("shape", "place", "detail"))

    def finish(self, out: torch.Tensor, base: np.ndarray, b: torch.Tensor, lit: torch.Tensor,
               sharp: float, on_shape: bool) -> np.ndarray:
        """The network's picture at the base's size, over the base, as (H, W, 3) uint8."""
        full = (base.shape[1], base.shape[0])
        out = F.interpolate(out, full[::-1], mode="bilinear").clamp(0, 1)
        big = self.tensor(base, full)
        if sharp > 0:                                  # the base's fine detail, lost to the small size
            soft = F.interpolate(b, full[::-1], mode="bilinear")
            out = (out + sharp * (big - soft)).clamp(0, 1)
        if on_shape:
            on = box(F.interpolate(lit, full[::-1], mode="bilinear"), max(full[1] // 90, 1) | 1)
            out = big * (1 - on) + out * on
        return (out[0].permute(1, 2, 0) * 255).round().to(torch.uint8).cpu().numpy()


def frames(folder: str, limit: int) -> list[np.ndarray]:
    files = sorted(p for p in Path(folder).iterdir()
                   if p.suffix.lower() in (".png", ".jpg", ".jpeg"))[: limit or None]
    if not files:
        raise SystemExit(f"no pictures in {folder}")
    return [np.asarray(Image.open(p).convert("RGB")) for p in files]


def fit(a: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """`a` cropped about its middle to `size`'s shape and resized to it."""
    h, w = a.shape[:2]
    k = min(w / size[0], h / size[1])
    cw, ch = int(size[0] * k), int(size[1] * k)
    x, y = (w - cw) // 2, (h - ch) // 2
    return cv2.resize(a[y:y + ch, x:x + cw], size, interpolation=cv2.INTER_AREA)


def unsteady(outs: list[np.ndarray], bases: list[np.ndarray], controls: list[np.ndarray],
             bright: float, close: int) -> dict:
    """Mean change a frame (0-255) once the base's own motion is taken out by optical flow, on
    the control's shape and off it."""
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    grey = [cv2.cvtColor(b, cv2.COLOR_RGB2GRAY) for b in bases]
    h, w = grey[0].shape
    x, y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    on, off = [], []
    for i in range(1, len(outs)):
        v = flow.calc(grey[i], grey[i - 1], None)
        last = cv2.remap(outs[i - 1], x + v[..., 0], y + v[..., 1], cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_REPLICATE)
        d = np.abs(outs[i].astype(float) - last).mean(-1)
        lit = (np.maximum(controls[i], controls[i - 1]).max(-1) > bright * 255).astype(np.uint8)
        lit = cv2.morphologyEx(lit, cv2.MORPH_CLOSE, np.ones((4 * close + 1,) * 2, np.uint8))
        lit = cv2.dilate(lit, np.ones((9, 9), np.uint8)) > 0
        if lit.any():
            on.append(d[lit].mean())
        if not lit.all():
            off.append(d[~lit].mean())
    return {"on_shape": round(float(np.mean(on)), 2) if on else None,
            "elsewhere": round(float(np.mean(off)), 2) if off else None}


def wait(device: str) -> None:
    if device == "mps":
        torch.mps.synchronize()
    elif device == "cuda":
        torch.cuda.synchronize()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", required=True)
    p.add_argument("--control", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--weights", required=True)
    p.add_argument("--modes", default=",".join(MODES))
    p.add_argument("--size", default="512x288", help="what the network sees")
    p.add_argument("--control-scale", type=float, default=0.5, help="the control's size beside it")
    p.add_argument("--strength", type=float, default=1.0)
    p.add_argument("--sharp", type=float, default=0.5, help="how much of the base's fine detail returns")
    p.add_argument("--hold", type=float, default=0.8, help="share of the last frame's statistics kept")
    p.add_argument("--settle", type=float, default=0.0,
                   help="share of the last result kept, moved with the base: 0.7 calms the strokes")
    p.add_argument("--lit", type=float, default=0.1, help="how bright counts as the shape, 0 to 1")
    p.add_argument("--close", type=int, default=20,
                   help="fills gaps between lines: 20 for a wireframe, 0 to keep a fractal's edge")
    p.add_argument("--limit", type=int, default=0, help="most frames read; 0, all")
    p.add_argument("--device", default="cpu", choices=("cpu", "mps", "cuda"))
    p.add_argument("--half", action="store_true", help="16-bit floats")
    p.add_argument("--bench", type=int, default=0)
    a = p.parse_args()
    size = tuple(int(n) for n in a.size.split("x"))
    base, control = frames(a.base, a.limit), frames(a.control, a.limit)
    n = max(len(base), len(control))
    base = [base[i % len(base)] for i in range(n)]
    full = (base[0].shape[1], base[0].shape[0])
    control = [fit(control[i % len(control)], full) for i in range(n)]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    report = {"size": a.size, "control_scale": a.control_scale, "hold": a.hold, "settle": a.settle, "lit": a.lit, "close": a.close,
              "device": a.device, "half": a.half, "frames": n}
    if not a.bench:
        report["base_itself"] = unsteady(base, base, control, a.lit, a.close)
    rows = []
    for mode in a.modes.split(","):
        if mode not in MODES:
            raise SystemExit(f"no mode {mode!r}: {', '.join(MODES)}")
        live = Live(Path(a.weights), a.device, size, a.control_scale, a.hold, a.half, a.settle,
                    a.lit, a.close)
        outs, ms = [], []
        for i in range(a.bench or n):
            b, c = (base[0], control[0]) if a.bench else (base[i], control[i])
            wait(a.device)
            t = time.perf_counter()
            got = live.frame(b, c, mode, a.strength, a.sharp)
            wait(a.device)
            ms.append((time.perf_counter() - t) * 1000)
            outs.append(got)
        late = sorted(ms[min(5, len(ms) - 1):])        # the first runs compile
        report[mode] = {"ms_median": round(statistics.median(late), 1), "ms_worst": round(late[-1], 1)}
        if not a.bench:
            report[mode] |= unsteady(outs, base, control, a.lit, a.close)
            (out / mode).mkdir(exist_ok=True)
            for i, x in enumerate(outs):
                Image.fromarray(x).save(out / mode / f"{i:05d}.png")
            rows.append(outs)
        print(mode, report[mode], flush=True)
    if rows:
        pick = [0, n // 2, n - 1]
        cell = (480, round(480 * full[1] / full[0]))
        strip = [np.hstack([cv2.resize(r[i], cell, interpolation=cv2.INTER_AREA) for i in pick])
                 for r in (control, *rows)]
        Image.fromarray(np.vstack(strip)).save(out / "sheet.jpg", quality=88)
    (out / "report.json").write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    main()
