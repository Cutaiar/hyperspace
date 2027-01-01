"""The Style effect's network: a picture redrawn in the look of another, in
two passes. Torch, and so imported by the style worker's own process alone
(`stylework.serve`).

The network is the one released with "Exploring the structure of a real-time,
arbitrary neural artistic stylization network" (Ghiasi and others, 2017): half
of it (`Net.vector`) sees the patch and gives 100 numbers, its style; the other
(`Net.forward`) redraws a picture with them, a scale and a shift for every
channel of its later layers. The numbers hold no positions, so nothing of the
patch's layout can show.

`Look.frame` is the picture:

- the **medium pass** draws at the smaller size with the patch read large, so
  its bold shapes go into the picture's medium features;
- the **fine pass** draws over that at the larger size with the patch read
  small, so all of it, its largest shapes too, goes into the small ones;
- each pass's change is parted into five sizes of feature (`by_size`), and the
  two largest are let through by nothing: the picture's own large forms stay;
- the patch is read turned four ways and averaged, so the marks take their
  direction from the picture and not from the patch;
- each pass keeps a share of its last result, moved as the picture moved
  (`motion`), so the marks do not boil.

What it returns is the redrawn colour and, as alpha, how much small and medium
detail the picture has at each place (`detail`): the effect's shader has the
rest to do (Colour, Light, Reach), which a knob then moves at once, whatever
the network's rate.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from .styleweights import weights

# Quality's choices → each pass's short side, px
SIZES = {"low": (216, 288), "normal": (288, 432), "high": (432, 720)}
READ = (256, 96)            # the size each pass reads the patch at, px, at mark size 1
READ_MOST, READ_LEAST = 384, 80     # the network's first half needs 75 px
WIDE = 0.45                 # of Medium, for the features a size above medium
FINE_MID = 0.25             # of Fine, for medium features
KEEP = 0.7                  # how far the picture's own detail stands where the patch draws none
SHARP = 0.5                 # how much of what a pass's smaller size lost comes back
BACK = 0.5                  # how much of the picture's own finest detail comes back at the end
STYLE_HOLD = 0.5            # share of the last style kept
GATE_HOLD = 0.7             # share of the last detail map kept
STEADY_MOST = 0.9
DETAIL_FULL = 0.25          # the detail that is alpha 1 (`stylehook.DETAIL_FULL`, the shader's)
LUMA = (0.2126, 0.7152, 0.0722)
FLOW_SIDE = 144             # the short side motion is followed at, px


# ---- the network ----

class Net(nn.Module):
    """The authors' network (the module's words), from ``style.npz``'s arrays."""

    STEM = ("Conv2d_1a_3x3", "Conv2d_2a_3x3", "Conv2d_2b_3x3", "pool", "Conv2d_3b_1x1",
            "Conv2d_4a_3x3", "pool", "Mixed_5b", "Mixed_5c", "Mixed_5d", "Mixed_6a", "Mixed_6b",
            "Mixed_6c", "Mixed_6d", "Mixed_6e")

    def __init__(self, arrays: dict[str, np.ndarray]):
        super().__init__()
        from torchvision.models.inception import BasicConv2d, inception_v3

        got = {k: torch.from_numpy(a.transpose(3, 2, 0, 1).copy() if a.ndim == 4 else a)
               for k, a in arrays.items()}
        net, parts = inception_v3(weights=None, init_weights=False, aux_logits=False), []
        for name in self.STEM:
            if name == "pool":
                parts.append(nn.MaxPool2d(3, 2))
                continue
            part = getattr(net, name)
            theirs = sorted(k[:-8] for k in got
                            if k.startswith(f"InceptionV3/{name}/") and k.endswith("/weights"))
            ours = [m for m in part.modules() if isinstance(m, BasicConv2d)]
            for k, m in zip(theirs, ours, strict=True):     # both list a block's branches in order
                m.conv.weight.data.copy_(got[k + "/weights"])
                m.bn.weight.data.fill_(1)
                m.bn.bias.data.copy_(got[k + "/BatchNorm/beta"])
                m.bn.running_mean.copy_(got[k + "/BatchNorm/moving_mean"])
                m.bn.running_var.copy_(got[k + "/BatchNorm/moving_variance"])
            parts.append(part)
        self.see = nn.Sequential(*parts)
        for k, v in got.items():
            if not k.startswith("InceptionV3"):
                self.register_buffer(k.replace("/", "_"), v)
        self.eval().requires_grad_(False)

    def w(self, name: str) -> torch.Tensor:
        return getattr(self, name.replace("/", "_"))

    def vector(self, x: torch.Tensor) -> torch.Tensor:
        """The style of each picture of `x` (n, 3, h, w), 0 to 1: (n, 100, 1, 1)."""
        return F.conv2d(self.see(x).mean((2, 3), True), self.w("Conv/weights"), self.w("Conv/biases"))

    def _conv(self, x: torch.Tensor, name: str, stride: int = 1) -> torch.Tensor:
        w = self.w(f"transformer/{name}/weights")
        return F.conv2d(F.pad(x, [w.shape[-1] // 2] * 4, mode="reflect"), w, None, stride)

    def _styled(self, x: torch.Tensor, name: str, v: torch.Tensor) -> torch.Tensor:
        x = self._conv(x, name)
        mean = x.mean((2, 3), True)
        spread = ((x - mean).float() ** 2).mean((2, 3), True).add(1e-5).sqrt().to(x.dtype)
        at = f"style_params/transformer/{name}/StyleNorm"
        shift, scale = (F.conv2d(v, self.w(f"{at}/{k}/weights"), self.w(f"{at}/{k}/biases"))
                        for k in ("Conv", "Conv_1"))
        return (x - mean) / spread * scale + shift

    def forward(self, x: torch.Tensor, v: torch.Tensor) -> torch.Tensor:
        """`x` (1, 3, h, w), sides in eights, redrawn with style `v`."""
        for i, stride in ((1, 1), (2, 2), (3, 2)):
            name = f"contract/conv{i}"
            x, norm = self._conv(x, name, stride), f"transformer/{name}/BatchNorm"
            mean, var, beta = (self.w(f"{norm}/{k}")[:, None, None]
                               for k in ("moving_mean", "moving_variance", "beta"))
            x = F.relu((x - mean) / (var + 1e-3).sqrt() + beta)
        for i in range(1, 6):
            name = f"residual/residual{i}"
            x = x + self._styled(F.relu(self._styled(x, f"{name}/conv1", v)), f"{name}/conv2", v)
        for i in (1, 2):
            x = F.relu(self._styled(F.interpolate(x, scale_factor=2), f"expand/conv{i}/conv", v))
        return torch.sigmoid(self._styled(x, "expand/conv3/conv", v))


# ---- pictures ----

def soft(x: torch.Tensor, sigma: float) -> torch.Tensor:
    """`x` blurred by a Gaussian of `sigma` px, made at a reduced size when it is wide."""
    f = max(int(sigma // 4), 1)
    small = F.avg_pool2d(x, f, ceil_mode=True, count_include_pad=False)
    r = min(max(math.ceil(3 * sigma / f), 1), 24)
    at = torch.arange(-r, r + 1, device=x.device, dtype=torch.float32)
    k = torch.exp(-(at**2) / (2 * (sigma / f) ** 2))
    k = (k / k.sum()).to(x.dtype).view(1, 1, 1, -1)
    y = F.pad(small.transpose(0, 1), (r, r, r, r), mode="replicate")
    y = F.conv2d(F.conv2d(y, k), k.transpose(2, 3)).transpose(0, 1)
    return y if f == 1 else F.interpolate(y, x.shape[-2:], mode="bilinear")


def fit(x: torch.Tensor, size: tuple[int, int]) -> torch.Tensor:
    """`x` at `size`, blurred first by as much as it shrinks. Of operations every
    device has: the antialiased and the area resize are missing on some."""
    shrink = max(x.shape[-2] / size[0], x.shape[-1] / size[1])
    if shrink > 1:
        x = soft(x, 0.5 * math.sqrt(shrink * shrink - 1) + 1e-3)
    return x if tuple(x.shape[-2:]) == tuple(size) else F.interpolate(x, size, mode="bilinear")


def luma(x: torch.Tensor) -> torch.Tensor:
    return (x * x.new_tensor(LUMA).view(1, 3, 1, 1)).sum(1, True)


def by_size(out: torch.Tensor, base: torch.Tensor, gains: tuple[float, ...]) -> torch.Tensor:
    """`base` with its change to `out` let through by a gain for each size of
    feature, finest first; the sizes part at 8, 16, 32 and 64 px of a picture 448
    px on its short side. Where `out` has less detail of a size than `base`, base
    keeps `KEEP` of its own. Fine change that clips leaves a large one behind,
    which is taken out again."""
    left, own, got = out - base, base, base
    unit = min(base.shape[-2:]) / 448
    for i, gain in enumerate(gains):
        if not any(gains[i:]):
            break
        near = 8 * 2**i * unit
        wide = soft(left, near)
        change = left - wide
        next_own = soft(own, near)
        mine = own - next_own
        theirs = soft(((mine + change) ** 2).mean(1, True), near)
        share = (theirs / (soft((mine**2).mean(1, True), near) + 1e-5)).sqrt().clamp(0, 1)
        got = got + gain * change * (1 - KEEP * (1 - share))
        left, own = wide, next_own
    for _ in range(2):
        got = got - soft(got.clamp(0, 1) - got, 32 * unit)
    return got.clamp(0, 1)


def detail(base: torch.Tensor) -> torch.Tensor:
    """How much small and medium detail `base` has round each place."""
    unit = min(base.shape[-2:]) / 720
    grey = luma(base)
    band = soft(grey, max(1.5 * unit, 0.5)) - soft(grey, 14 * unit)
    return soft(band**2, 8 * unit).clamp_min(0).sqrt()


def _at(flow: torch.Tensor) -> torch.Tensor:
    """The places `flow` (1, 2, h, w; px) points at, for `grid_sample`."""
    h, w = flow.shape[-2:]
    y, x = torch.meshgrid(torch.arange(h, device=flow.device, dtype=flow.dtype),
                          torch.arange(w, device=flow.device, dtype=flow.dtype), indexing="ij")
    return torch.stack([(x + flow[0, 0] + 0.5) * 2 / w - 1, (y + flow[0, 1] + 0.5) * 2 / h - 1], -1)[None]


def _sample(x: torch.Tensor, at: torch.Tensor) -> torch.Tensor:
    """`x` read at the places `at`, its edge pixels beyond its edges (by moving the
    places in: not every device's `grid_sample` can)."""
    h, w = x.shape[-2:]
    most = at.new_tensor([1 - 1 / w, 1 - 1 / h])
    return F.grid_sample(x, torch.minimum(torch.maximum(at, -most), most), align_corners=False)


def motion(now: torch.Tensor, last: torch.Tensor) -> torch.Tensor:
    """Where each pixel of `now` was in `last` (both (1, 1, h, w) grey), as an
    offset in px: Lucas and Kanade's, coarse to fine."""
    pyramid = [(now, last)]
    while min(pyramid[-1][0].shape[-2:]) >= 24 and len(pyramid) < 5:
        pyramid.append(tuple(F.avg_pool2d(p, 2, ceil_mode=True, count_include_pad=False)
                             for p in pyramid[-1]))

    def near(x: torch.Tensor) -> torch.Tensor:
        return F.avg_pool2d(F.pad(x, (3, 3, 3, 3), mode="replicate"), 7, 1)

    flow = torch.zeros(1, 2, *pyramid[-1][0].shape[-2:], device=now.device, dtype=now.dtype)
    for a, b in reversed(pyramid):
        h, w = a.shape[-2:]
        if flow.shape[-2:] != (h, w):
            scale = flow.new_tensor([w / flow.shape[-1], h / flow.shape[-2]]).view(1, 2, 1, 1)
            flow = F.interpolate(flow, (h, w), mode="bilinear") * scale
        p = F.pad(a, (1, 1, 1, 1), mode="replicate")
        gx, gy = (p[..., 1:-1, 2:] - p[..., 1:-1, :-2]) / 2, (p[..., 2:, 1:-1] - p[..., :-2, 1:-1]) / 2
        xx, yy, xy = near(gx * gx) + 1e-5, near(gy * gy) + 1e-5, near(gx * gy)
        det = xx * yy - xy * xy
        for _ in range(3):
            d = _sample(b, _at(flow)) - a
            ex, ey = near(gx * d), near(gy * d)
            step = torch.cat([xy * ey - yy * ex, xy * ex - xx * ey], 1) / det
            flow = flow + step.clamp(-1, 1)
        flow = near(flow)
    return flow


# ---- the look ----

class Look:
    """The two passes over a run of pictures, and what they remember of the last."""

    def __init__(self, net: Net, device: torch.device, dtype: torch.dtype):
        self.net = net.to(device=device, dtype=dtype)
        self.device, self.dtype = device, dtype
        self.forget()

    def forget(self) -> None:
        """Nothing kept of the pictures before: a new run of them."""
        self.styles: list[torch.Tensor | None] = [None, None]
        self.last: list[torch.Tensor | None] = [None, None]
        self.grey: torch.Tensor | None = None
        self.gate: torch.Tensor | None = None

    def picture(self, a: np.ndarray) -> torch.Tensor:
        """`a` (h, w, 4) uint8 as (1, 3, h, w), 0 to 1, its alpha dropped."""
        t = torch.from_numpy(a).to(self.device)[..., :3]
        return t.permute(2, 0, 1)[None].to(self.dtype) / 255

    def _style(self, i: int, patch: torch.Tensor, marks: float, freeze: bool) -> torch.Tensor:
        was = self.styles[i]
        if freeze and was is not None:
            return was
        px = min(max(round(READ[i] * marks), READ_LEAST), READ_MOST, max(patch.shape[-1], READ_LEAST))
        x = fit(patch, (px, px))
        new = self.net.vector(torch.cat([torch.rot90(x, r, (2, 3)) for r in range(4)])).mean(0, True)
        self.styles[i] = new if was is None else STYLE_HOLD * was + (1 - STYLE_HOLD) * new
        return self.styles[i]

    def _settled(self, i: int, out: torch.Tensor, flow: torch.Tensor | None, steady: float) -> torch.Tensor:
        """`out` mixed with this pass's last result moved by `flow`; where that
        was outside the picture, `out` alone. In 32 bits: 16 cannot hold a place."""
        was = self.last[i]
        if steady > 0 and was is not None and flow is not None and was.shape == out.shape:
            h, w = out.shape[-2:]
            scale = flow.new_tensor([w / flow.shape[-1], h / flow.shape[-2]]).view(1, 2, 1, 1)
            at = _at(F.interpolate(flow, (h, w), mode="bilinear") * scale)
            now = out.float()
            moved = _sample(was.float(), at)
            share = steady * (at.abs().amax(-1)[:, None] < 1).float()
            out = (share * moved + (1 - share) * now).to(out.dtype)
        self.last[i] = out
        return out

    @torch.no_grad()
    def frame(self, base: np.ndarray, patch: np.ndarray, p: dict[str, Any]) -> torch.Tensor:
        """`base` (h, w, 4) and the patch's square, both uint8 and the right way up, with
        the knobs `p` (`stylehook.params_of`): (h, w, 4) uint8 on the device, the redrawn
        colour and the detail (the module's words)."""
        own, seen = self.picture(base), self.picture(patch)
        h, w = own.shape[-2:]
        short = min(h, w)
        steady = min(max(float(p["steady"]), 0.0), STEADY_MOST)
        k = min(FLOW_SIDE / short, 1.0)
        small = fit(luma(own).float(), (max(round(h * k), 8), max(round(w * k), 8)))
        flow = motion(small, self.grey) if steady > 0 and self.grey is not None \
            and self.grey.shape == small.shape else None
        self.grey = small
        medium, fine = float(p["medium"]), float(p["fine"])
        gains = ((medium, medium, WIDE * medium), (fine, FINE_MID * fine))
        out = own
        for i, side in enumerate(SIZES[p["quality"]]):
            style = self._style(i, seen, float(p["marks"]), bool(p["freeze"]))
            if gains[i][0] <= 0:
                self.last[i] = None
                continue
            k = min(side / short, 1.0)
            x = fit(out, (max(round(h * k / 8) * 8, 64), max(round(w * k / 8) * 8, 64)))
            drawn = self._settled(i, self.net(x, style), flow, steady)
            up = [F.interpolate(t, (h, w), mode="bilinear") for t in (drawn, x)]
            out = by_size(up[0] + SHARP * (out - up[1]), out, gains[i])
        finest = max(1.5 * short / 720, 0.5)
        out = out + BACK * ((own - soft(own, finest)) - (out - soft(out, finest)))
        gate = detail(own)
        if self.gate is not None and self.gate.shape == gate.shape:
            gate = GATE_HOLD * self.gate + (1 - GATE_HOLD) * gate
        self.gate = gate
        rgba = torch.cat([out, (gate / DETAIL_FULL).clamp(0, 1).sqrt()], 1).float()
        if not bool(torch.isfinite(rgba).all()):
            self.forget()
            raise FloatingPointError("the network's picture is not a number")
        return (rgba[0].permute(1, 2, 0) * 255).round().clamp(0, 255).to(torch.uint8)


def load(folder: Path, device: str, precision: str, say: Callable[[str], None] = lambda _: None) -> Look:
    """The look on `device` ("auto": an AMD or NVIDIA GPU, then Apple's, then the
    CPU), its weights from `folder`."""
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    if device == "cpu":
        torch.set_flush_denormal(True)      # tiny numbers slow a CPU many times over
    path = weights(folder, say)
    say("loading the network")
    with np.load(path) as z:
        net = Net({k: z[k] for k in z.files})
    return Look(net, torch.device(device), torch.float16 if precision == "fp16" else torch.float32)
