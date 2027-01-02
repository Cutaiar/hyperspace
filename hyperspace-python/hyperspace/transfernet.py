"""The Transfer effect's network: Stable Diffusion 1.5 redraws a picture of the
footage while a live control pushes its light and dark (torch; imported in the
worker's process alone, `transferwork`).

- **The control is a push** (`push_of`): its brightness, sized, bent along the
  footage's own light and dark, its broad shapes taken off and its strength evened
  out, −1 to 1 at each place. Nothing else of it reaches the network, and no word.
- **The push moves brightness**: the picture the passes start from and the one the
  brightness ControlNet is shown are the footage, lighter and darker by it.
- **Each pass keeps the footage**: its attention also reads the clean footage's own
  tokens near each place (`Tokens`; Material), and after it the change is scaled down the
  larger its shapes are (`by_size`), so the composition stays.
- **What the network does with no control is taken away** (`Prepared.plain`): the
  result is the footage and the difference, so at Amount 0 it is the footage. Where
  the control rebuilt a place outright, the network's own picture stands there whole.

`Net.prepare` is all that needs the footage and no control: about four times a live
picture's work, once a frame of footage."""

from __future__ import annotations

import functools
import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F

AREA = {"fast": (640 * 384, 2), "normal": (768 * 448, 3)}   # Quality → about how many pixels it draws, its passes
CELL = 64                   # px: the network's sizes come in these
NOISE = (1.0, 0.67, 0.34)   # each pass's share of the first one's noise
STEP = 50                   # the noise levels a pass may start from are this far apart
KEPT = (1.0, 0.6, 0.25, 0.08, 0.02)     # what stays of the change at each size of shape, the finest first
CONTROL = 1.8               # the ControlNet's weight
SHARP = 1.3                 # the reading of the footage's tokens, sharpened
REACH = 0.09                # …from this far off, of the picture's width
MATERIALS = (0.0, 0.5, 1.0)     # the places of Material that `Prepared.plain` holds; between, they are mixed
REBUILT = (0.25, 0.7)       # the change, in the latent, from which a place counts as rebuilt: none of it, all of it
SEED = 21
FORMAT = 1                  # counted up when what is prepared changes: what was kept is made again


# ---------------------------------------------------------------- pictures

def _mirrored(i: torch.Tensor, n: int) -> torch.Tensor:
    """Places `i`, any whole number, in a row of `n` that turns back at its ends."""
    if n == 1:
        return torch.zeros_like(i)
    i = i.remainder(2 * (n - 1))
    return torch.where(i < n, i, 2 * (n - 1) - i)


@functools.lru_cache(maxsize=64)
def _weights(n: int, m: int, kind: str) -> torch.Tensor:
    """(m, n): how much of each of `n` places goes into each of `m`, by the kernel `kind`
    (``area``, ``linear``, ``cubic``), as wide as what it takes together when `m` is fewer."""
    k = n / m
    wide = max(k, 1.0)
    d = ((torch.arange(m, dtype=torch.float64)[:, None] + 0.5) * k - 0.5 - torch.arange(n, dtype=torch.float64)) / wide
    a = d.abs()
    if kind == "area":
        g = (0.5 + 0.5 / wide - a).clamp(0, 1 / wide)       # the part of each place inside the span
    elif kind == "linear":
        g = (1 - a).clamp(min=0)
    else:
        g = torch.where(a < 1, (1.25 * a - 2.25) * a * a + 1, ((-0.75 * a + 3.75) * a - 6) * a + 3) * (a < 2)
    return (g / g.sum(1, keepdim=True)).float()


def resized(x: torch.Tensor, size: tuple[int, int], kind: str) -> torch.Tensor:
    """`x` (n, c, h, w) at `size` (h, w). By two products of matrices, which every device
    has: Apple's lacks PyTorch's own ways to shrink a picture to any size."""
    h, w = x.shape[-2:]
    if h != size[0]:
        x = _weights(h, size[0], kind).to(x.device, x.dtype) @ x
    if w != size[1]:
        x = x @ _weights(w, size[1], kind).to(x.device, x.dtype).T
    return x


def _sampled(x: torch.Tensor, at_x: torch.Tensor, at_y: torch.Tensor) -> torch.Tensor:
    """`x` (1, 1, h, w) at the places `at_x`, `at_y` (h, w), in pixels, mirrored past its edges."""
    h, w = x.shape[-2:]
    x0, y0 = at_x.floor(), at_y.floor()
    fx, fy = at_x - x0, at_y - y0
    v = x[0, 0]
    (xa, xb), (ya, yb) = ([_mirrored(i.long() + k, n) for k in (0, 1)] for i, n in ((x0, w), (y0, h)))
    top, low = torch.lerp(v[ya, xa], v[ya, xb], fx), torch.lerp(v[yb, xa], v[yb, xb], fx)
    return torch.lerp(top, low, fy)[None, None]


def blur(x: torch.Tensor, s: float) -> torch.Tensor:
    """`x` (n, c, h, w) blurred by a Gaussian of `s` pixels, mirrored at the edges. A wide
    one is done on a smaller picture."""
    if s <= 0.05:
        return x
    h, w = x.shape[-2:]
    k = min(2 ** int(math.log2(max(s / 4.0, 1.0))), max(min(h, w) // 8, 1))
    if k > 1:
        small = resized(x, (max(h // k, 1), max(w // k, 1)), "area")
        return F.interpolate(blur(small, s / k), (h, w), mode="bilinear", align_corners=False)
    r = max(int(3.0 * s + 0.5), 1)
    at = torch.arange(-r, r + 1, device=x.device)
    g = torch.exp(-at.to(x.dtype) ** 2 / (2 * s * s))
    g = (g / g.sum()).expand(x.shape[1], 1, -1)
    for dim in (-1, -2):
        n = x.shape[dim]
        x = x.index_select(dim, _mirrored(torch.arange(-r, n + r, device=x.device), n))
        x = F.conv2d(x, g[:, :, None] if dim == -1 else g[:, :, :, None], groups=x.shape[1])
    return x


def luma(x: torch.Tensor) -> torch.Tensor:
    return (x * x.new_tensor([0.299, 0.587, 0.114])[None, :, None, None]).sum(1, keepdim=True)


def _levelled(g: torch.Tensor) -> torch.Tensor:
    """`g` on 0 to 1 by its own darkest and lightest parts."""
    s = g.flatten().sort().values
    lo, hi = s[int(0.02 * (len(s) - 1))], s[int(0.98 * (len(s) - 1))]
    return ((g - lo) / (hi - lo).clamp(min=8 / 255)).clamp(0, 1)


def _sized(g: torch.Tensor, size: tuple[int, int], scale: float) -> torch.Tensor:
    """`g` at `scale` of the frame `size` (w, h): mirrored copies fill it under 1, and it is
    cut to it above."""
    w, h = size
    gh, gw = g.shape[-2:]
    k = max(w / gw, h / gh) * scale
    b, a = max(round(gw * k), 8), max(round(gh * k), 8)
    q = resized(g, (a, b), "area" if k < 1 else "cubic").clamp(0, 1)
    y = _mirrored(torch.arange(h, device=g.device) - h // 2 + a // 2, a)
    x = _mirrored(torch.arange(w, device=g.device) - w // 2 + b // 2, b)
    return q.index_select(-2, y).index_select(-1, x)


def push_of(control: torch.Tensor, footage: torch.Tensor, knobs: dict[str, Any]) -> torch.Tensor:
    """What the control does at each place, −1 to 1 (1, 1, h, w), from two pictures of 0 to 1:
    `control` at any size, `footage` at the network's."""
    h, w = footage.shape[-2:]
    q = _sized(_levelled(luma(control)), (w, h), float(knobs["scale"]))
    if knobs["follow"] > 0:
        # a slope a pixel, of the footage's broad light and dark, smoothed
        light = blur(luma(footage), h * 0.02)
        k = float(knobs["follow"]) * h * 22.4
        pad = F.pad(light, (1, 1, 1, 1), mode="replicate")
        dx = blur((pad[..., 1:-1, 2:] - pad[..., 1:-1, :-2]) / 2, h * 0.01) * k
        dy = blur((pad[..., 2:, 1:-1] - pad[..., :-2, 1:-1]) / 2, h * 0.01) * k
        y, x = torch.meshgrid(torch.arange(h, device=q.device), torch.arange(w, device=q.device), indexing="ij")
        q = _sampled(q, x + dx[0, 0], y + dy[0, 0])
    q = blur(q, h / 330)
    wide = h * 0.9 * (0.012 / 0.9) ** float(knobs["detail"])        # the largest shapes let through
    v = q - blur(q, wide)
    near, all_ = blur(v * v, wide * 1.5).clamp(min=0).sqrt(), (v * v).mean().sqrt()
    return (1.2 * v / (near + 0.35 * all_ + 0.01)).clamp(-1, 1)


def by_size(change: torch.Tensor, kept: tuple[float, ...]) -> torch.Tensor:
    """A latent's change, scaled by the size of its shapes: `kept`, the finest first."""
    out, prev = torch.zeros_like(change), change
    for k, s in zip(kept[:-1], (1, 2, 4, 8), strict=True):
        n = blur(change, s)
        out, prev = out + k * (prev - n), n
    return out + kept[-1] * prev


def work_size(size: tuple[int, int], quality: str) -> tuple[int, int]:
    """The size the network draws a picture of `size` at, whole `CELL`s of its shape."""
    area, _ = AREA[quality]
    k = math.sqrt(area / max(size[0] * size[1], 1))
    return tuple(max(round(x * k / CELL), 2) * CELL for x in size)  # type: ignore[return-value]


def noise_levels(freedom: float, quality: str) -> tuple[int, ...]:
    """The noise each pass starts from, of 1000."""
    top = 250 + 550 * min(max(freedom, 0.0), 1.0)
    return tuple(max(round(top * k / STEP), 1) * STEP for k in NOISE[:AREA[quality][1]])


# ---------------------------------------------------------------- the network

Packed = tuple[torch.Tensor, torch.Tensor, torch.Tensor]      # tokens as bytes, and each channel's least and step


def packed(x: torch.Tensor) -> Packed:
    """Tokens (1, n, channels) in a byte each, on the CPU: half the room, and no difference to see."""
    x = x.float()
    lo = x.amin(1, keepdim=True)
    step = (x.amax(1, keepdim=True) - lo).clamp(min=1e-6) / 255
    return ((x - lo) / step).round().byte().cpu(), lo.cpu(), step.cpu()


def unpacked(p: Packed, like: torch.Tensor) -> torch.Tensor:
    x, lo, step = (t.to(like.device) for t in p)
    return (x.float() * step + lo).to(like.dtype)


class Tokens:
    """What a self-attention layer of the network's second half does besides its own work:
    keep the tokens it is given (``keep``), or also read the footage's near each place."""

    def __init__(self) -> None:
        self.keep: dict[str, torch.Tensor] | None = None
        self.read: dict[str, Packed] | None = None
        self.share = 0.0
        self.shape: tuple[int, int] = (1, 1)
        self._near: dict[tuple, torch.Tensor] = {}

    def near(self, n: int, like: torch.Tensor) -> torch.Tensor:
        """Added to the attention scores of `n` tokens: what lies across the picture does not count."""
        key = (n, self.shape, like.dtype, like.device)
        got = self._near.get(key)
        if got is None:
            w, h = self.shape
            rows = round(math.sqrt(n * h / w))
            cols = n // rows
            y, x = torch.meshgrid((torch.arange(rows) + 0.5) / rows * h / w, (torch.arange(cols) + 0.5) / cols,
                                  indexing="ij")
            at = torch.stack([x.ravel(), y.ravel()], 1)
            d = ((at[:, None] - at[None]) ** 2).sum(-1)
            if len(self._near) > 8:
                self._near.clear()
            got = self._near[key] = (-d / (2 * REACH * REACH)).clamp(min=-1e4).to(like.device, like.dtype)
        return got


class _Reading:
    """One such layer's attention (diffusers' processor)."""

    def __init__(self, name: str, tokens: Tokens):
        self.name, self.tokens = name, tokens

    def __call__(self, attn: Any, hidden_states: torch.Tensor, encoder_hidden_states: Any = None,
                 attention_mask: Any = None, temb: Any = None, **_: Any) -> torch.Tensor:
        x, t = hidden_states, self.tokens

        def heads(v: torch.Tensor) -> torch.Tensor:
            return v.view(v.shape[0], -1, attn.heads, v.shape[-1] // attn.heads).transpose(1, 2)

        if t.keep is not None:
            t.keep[self.name] = x
        q = heads(attn.to_q(x))
        out = F.scaled_dot_product_attention(q, heads(attn.to_k(x)), heads(attn.to_v(x)))
        if t.read is not None and t.share > 0:
            own = unpacked(t.read[self.name], x)
            theirs = F.scaled_dot_product_attention(q * SHARP, heads(attn.to_k(own)), heads(attn.to_v(own)),
                                                    attn_mask=t.near(x.shape[1], q))
            out = (1 - t.share) * out + t.share * theirs
        return attn.to_out[1](attn.to_out[0](out.transpose(1, 2).flatten(2)))


@dataclass
class Prepared:
    """A frame of footage as the network needs it (`Net.prepare`), on the CPU."""

    full: np.ndarray            # the frame at the effect's size (h, w, 3), uint8
    small: torch.Tensor         # …at the network's (1, 3, h, w), uint8
    latent: torch.Tensor
    lost: torch.Tensor          # what the small decoder loses of it
    plain: torch.Tensor         # (len(MATERIALS), 4, h, w): what the passes make of it with no control
    tokens: dict[str, Packed]   # "<noise>/<layer>" → its own tokens there

    def nbytes(self) -> int:
        kept = (self.small, self.latent, self.lost, self.plain, *(t for p in self.tokens.values() for t in p))
        return self.full.nbytes + sum(t.nbytes for t in kept)


def merge_lora(unet: torch.nn.Module, lora: dict[str, torch.Tensor]) -> int:
    """`lora` (kohya's names) added into `unet`'s weights; how many layers took one."""
    n = 0
    for name, m in unet.named_modules():
        pre = f"lora_unet_{name.replace('.', '_')}"
        down, up = lora.get(f"{pre}.lora_down.weight"), lora.get(f"{pre}.lora_up.weight")
        if down is None or up is None:
            continue
        rank = down.shape[0]
        k = float(lora.get(f"{pre}.alpha", torch.tensor(float(rank)))) / rank
        d, u = down.float(), up.float()
        w: torch.Tensor = m.weight      # type: ignore[assignment]
        add = (u.flatten(1) @ d.flatten(1)).reshape(w.shape)
        w.data += (k * add).to(w.dtype)
        n += 1
    return n


class Net:
    """The network on one device. Pictures are (1, 3, h, w), 0 to 1, rows running down."""

    def __init__(self, unet: Any, control: Any, coder: Any, words: Callable[[str], torch.Tensor],
                 device: torch.device, dtype: torch.dtype):
        self.device, self.dtype = device, dtype
        self.unet = unet.to(device, dtype).eval()
        self.control = control.to(device, dtype).eval()
        self.coder = coder.to(device, torch.float32).eval()
        self.words = words
        self.tokens = Tokens()
        self.unet.set_attn_processor({
            n: _Reading(n, self.tokens) if n.startswith("up_blocks") and n.endswith("attn1.processor") else p
            for n, p in self.unet.attn_processors.items()})
        betas = torch.linspace(0.00085 ** 0.5, 0.012 ** 0.5, 1000, dtype=torch.float64) ** 2
        self.signal = torch.cumprod(1 - betas, 0).float()
        self._said: dict[str, torch.Tensor] = {}
        self._noise: dict[tuple, torch.Tensor] = {}

    def picture(self, a: np.ndarray, size: tuple[int, int] | None = None) -> torch.Tensor:
        """`a` (h, w, 3 or 4), uint8, on the device, at `size` (w, h)."""
        x = torch.from_numpy(np.array(a[..., :3])).to(self.device)
        x = x.permute(2, 0, 1)[None].float() / 255
        if size is not None and size != (x.shape[3], x.shape[2]):
            x = resized(x, (size[1], size[0]), "linear")
        return x

    @staticmethod
    def recipe(job: dict[str, Any]) -> str:
        """What of `job` a prepared frame depends on, in words: two with the same need it once."""
        w, h = work_size(job["size"], job["quality"])
        levels = noise_levels(job["freedom"], job["quality"])
        return f"{FORMAT} {job['size']} {w}x{h} {levels} {job['prompt']}"

    @staticmethod
    def save(p: Prepared, path: Path) -> None:
        torch.save({**vars(p), "full": torch.from_numpy(p.full)}, path)

    @staticmethod
    def load(path: Path) -> Prepared:
        got = torch.load(path, map_location="cpu", weights_only=True)
        return Prepared(**{**got, "full": got["full"].numpy()})

    def _encode(self, x: torch.Tensor) -> torch.Tensor:
        return self.coder.encode(x.float() * 2 - 1).latents.float()

    def _decode(self, z: torch.Tensor) -> torch.Tensor:
        return (self.coder.decode(z.float()).sample.clamp(-1, 1) + 1) / 2

    def _text(self, prompt: str) -> torch.Tensor:
        got = self._said.get(prompt)
        if got is None:
            if len(self._said) > 16:
                self._said.clear()
            got = self._said[prompt] = self.words(prompt).to(self.device, self.dtype)
        return got

    def _noises(self, shape: torch.Size, n: int, seed: int) -> list[torch.Tensor]:
        """The same noise for every frame, so what the passes invent does not boil. Made on
        the CPU, so every device draws the same."""
        key = (tuple(shape), n, seed)
        got = self._noise.get(key)
        if got is None:
            if len(self._noise) > 16:
                self._noise.clear()
            g = torch.Generator().manual_seed(seed)
            got = self._noise[key] = [torch.randn(shape, generator=g).to(self.device) for _ in range(n)]
        return got

    def _passes(self, z: torch.Tensor, start: torch.Tensor, hint: torch.Tensor, levels: tuple[int, ...],
                text: torch.Tensor, tokens: dict[str, Packed], material: float) -> torch.Tensor:
        """The passes from `start` with the brightness `hint`, each held to the footage `z`."""
        y = self._encode(start)
        cond = hint.expand(-1, 3, -1, -1).to(self.device, self.dtype)
        kept = tuple(k ** (0.7 / len(levels)) for k in KEPT)
        t: Tokens = self.tokens
        t.share = 0.95 * material
        try:
            for level, noise in zip(levels, self._noises(z.shape, len(levels), SEED), strict=True):
                t.read = {k.partition("/")[2]: v for k, v in tokens.items() if k.startswith(f"{level}/")}
                a = float(self.signal[level])
                x = math.sqrt(a) * y + math.sqrt(1 - a) * noise
                at, xx = torch.tensor(level, device=self.device), x.to(self.dtype)
                down, mid = self.control(xx, at, text, controlnet_cond=cond, conditioning_scale=CONTROL,
                                         return_dict=False)
                e = self.unet(xx, at, text, down_block_additional_residuals=down,
                              mid_block_additional_residual=mid).sample.float()
                y = z + by_size((x - math.sqrt(1 - a) * e) / math.sqrt(a) - z, kept)
        finally:
            t.read = None
        return y

    @torch.no_grad()
    def prepare(self, full: np.ndarray, job: dict[str, Any]) -> Prepared:
        """All that the frame of footage `full` (h, w, 3) needs before a control is known, by
        the ``prompt``, ``freedom`` and ``quality`` of `job`."""
        prompt, freedom, quality = job["prompt"], job["freedom"], job["quality"]
        size = work_size((full.shape[1], full.shape[0]), quality)
        levels, text = noise_levels(freedom, quality), self._text(prompt)
        x = (self.picture(full, size) * 255).round() / 255
        z = self._encode(x)
        t: Tokens = self.tokens
        tokens: dict[str, Packed] = {}
        t.shape = (size[0], size[1])
        for level in levels:
            a = float(self.signal[level])
            noisy = math.sqrt(a) * z + math.sqrt(1 - a) * self._noises(z.shape, 1, SEED + level)[0]
            t.keep = {}
            try:
                self.unet(noisy.to(self.dtype), torch.tensor(level, device=self.device), text)
                tokens |= {f"{level}/{k}": packed(v) for k, v in t.keep.items()}
            finally:
                t.keep = None
        hint = blur(luma(x), size[1] / 900 + 0.4)
        plain = torch.cat([self._passes(z, x, hint, levels, text, tokens, m) for m in MATERIALS])
        return Prepared(full, (x * 255).round().byte().cpu(), z.cpu(), (x - self._decode(z)).half().cpu(), plain.cpu(),
                        tokens)

    @torch.no_grad()
    def push(self, control: np.ndarray, p: Prepared, job: dict[str, Any]) -> torch.Tensor:
        """`push_of` the picture `control` (h, w, 3 or 4) over the prepared frame, by `job`'s knobs."""
        return push_of(self.picture(control), p.small.to(self.device).float() / 255, job)

    @torch.no_grad()
    def draw(self, p: Prepared, push: torch.Tensor, job: dict[str, Any]) -> np.ndarray:
        """The prepared frame under `push`, (h, w, 3) uint8 at the size of `p.full`, by `job`'s
        ``amount`` and ``material`` and by what it was prepared with."""
        prompt, freedom, quality, amount, material = (
            job[k] for k in ("prompt", "freedom", "quality", "amount", "material"))
        if amount <= 0:
            return p.full
        levels, text = noise_levels(freedom, quality), self._text(prompt)
        x, z = p.small.to(self.device).float() / 255, p.latent.to(self.device)
        h, w = x.shape[-2:]
        self.tokens.shape = (w, h)
        light = luma(x)
        mean = blur(light, h / 80)
        give = 2 * amount * torch.minimum(mean, 1 - mean).clamp(28 / 255, 80 / 255) * push    # no more than there is room for
        start = (x * (1 + 0.7 * give / mean.clamp(min=28 / 255))).clamp(0, 1)
        hint = (blur(light, h / 900 + 0.4) + give).clamp(0, 1)
        y = self._passes(z, start, hint, levels, text, p.tokens, material)
        at = material * (len(MATERIALS) - 1)
        i = min(int(at), len(MATERIALS) - 2)
        plain = p.plain.to(self.device)
        d = y - torch.lerp(plain[i:i + 1], plain[i + 1:i + 2], at - i)
        e = blur((d * d).mean(1, keepdim=True).sqrt(), 1.5)
        new = ((e - REBUILT[0]) / (REBUILT[1] - REBUILT[0])).clamp(0, 1)
        new = new * new * (3 - 2 * new)
        out = self._decode(new * y + (1 - new) * (z + d))
        new = F.interpolate(new, (h, w), mode="bilinear", align_corners=False)
        out = out + (1 - new) * p.lost.to(self.device).float()
        # where a place was rebuilt, the footage's own colour there
        hue = blur(x - light, h / 128) - blur(out - luma(out), h / 128)
        out = out + hue * math.sqrt(material) * new
        return self._whole(p, x, out, new)

    def _whole(self, p: Prepared, x: torch.Tensor, out: torch.Tensor, new: torch.Tensor) -> np.ndarray:
        """`out` at the frame's own size: the detail the network's size cannot hold is put
        back where the place was not rebuilt."""
        full = self.picture(p.full)
        size = full.shape[-2:]

        def up(v: torch.Tensor) -> torch.Tensor:
            return F.interpolate(v, size, mode="bilinear", align_corners=False)

        got = (up(out) + (1 - up(new)) * (full - up(x))).clamp(0, 1)
        return (got[0].permute(1, 2, 0) * 255).round().byte().cpu().numpy()


def load(folder: Path, device: str, precision: str, say: Callable[[str], None] = lambda _: None) -> Net:
    """The network on `device` ("auto": an AMD or NVIDIA GPU, then Apple's, then the CPU),
    its weights from `folder`, downloaded on first use."""
    from diffusers import AutoencoderTiny, ControlNetModel, UNet2DConditionModel
    from safetensors.torch import load_file
    from transformers import CLIPTextModel, CLIPTokenizer

    from . import transferweights as tw

    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    at = tw.fetch(folder, say)
    say("loading the network")
    dtype = torch.float32 if precision == "fp32" else torch.bfloat16 if device == "cpu" else torch.float16

    def built(make: Any, part: str) -> Any:
        config = json.loads((at[part] / tw.CONFIG).read_text())
        m = make.from_config(config)
        m.load_state_dict(load_file(next(at[part].glob("*.safetensors"))))
        return m

    unet = built(UNet2DConditionModel, "unet").to(torch.float32)
    if merge_lora(unet, load_file(at["lora"] / tw.LORA)) == 0:
        raise ValueError("the one-step weights fit none of the network's layers")
    # (by its own loader: the names of its layers differ between the library's versions)
    text, said = CLIPTextModel.from_pretrained(str(at["text"]), variant="fp16", dtype=torch.float32,
                                               output_loading_info=True)
    if said["missing_keys"]:
        raise ValueError(f"the text encoder's weights lack {len(said['missing_keys'])} of its layers")
    text.eval()
    read = CLIPTokenizer.from_pretrained(str(at["tokenizer"]))

    @torch.no_grad()
    def words(prompt: str) -> torch.Tensor:
        ids = read([prompt], padding="max_length", max_length=77, truncation=True, return_tensors="pt").input_ids
        return text(ids)[0]

    return Net(unet, built(ControlNetModel, "control"), built(AutoencoderTiny, "coder"), words,
               torch.device(device), dtype)
