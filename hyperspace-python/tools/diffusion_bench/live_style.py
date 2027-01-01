#!/usr/bin/env python3
"""One-step diffusion that rebuilds a base picture so its own scene composes a
control picture: how fast it runs on a GPU, and how it looks live.

SD 1.5 with the Hyper-SD one-step LoRA, a ControlNet reading the control's
brightness, and TAESD as the VAE. Standalone: it imports nothing of
`hyperspace`, so it runs on a machine that has only this file and

    torch (a ROCm, CUDA or MPS build), diffusers, transformers, peft,
    opencv-python, numpy, and cyndilib for `live`

    python live_style.py bench                              # ms a part, fps, memory
    python live_style.py files base.mp4 control.mp4 out.mp4
    python live_style.py live --source "Hyperspace pair"    # NDI in, NDI out

The first run downloads about 5 GB of weights from Hugging Face.

`live` reads one NDI picture holding the pair, the base in the left half and
the control in the right, so the two cannot slip apart. It always works on the
newest frame, never queues, and sends the result as `--send`. The `held` time
it prints runs from a frame's arrival to its result being sent; the network
and the engine's own capture and drawing are not in it.

The control's features should land small on the base. `--fine` takes its large
forms out, keeping what is smaller than about that many pixels: zooming a
fractal out is not enough alone, as larger forms of the same kind come into the
frame. `--shrink n` applies the control at 1/n of its size, mirrored copies
filling the frame, for pictures that cannot be zoomed out. `--widen` thickens
thin lines, for wireframes. `--protect` holds the base's large forms: 0 lets
every octave change, 1 keeps the largest and frees only the finest. `--strength` is the timestep the base is noised to, of 1000: higher lets
the scene move further to make the control. `--weight` is the ControlNet's.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import statistics
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np
import torch

SD15 = "stable-diffusion-v1-5/stable-diffusion-v1-5"
CONTROL = "monster-labs/control_v1p_sd15_qrcode_monster"
LORA = ("ByteDance/Hyper-SD", "Hyper-SD15-1step-lora.safetensors")
TAESD = "madebyollin/taesd"
PROMPT = "lush green foliage by the sea, bright sun in a clear blue sky, photograph"
SIGMAS = (1, 2, 4, 8)  # the blurs that part the latent's octaves, in cells of 8 px
FREED = (1.0, 0.85, 0.5, 0.2, 0.05)  # at full protection, how far each octave may change: finest first
FLOOR = 32.0  # the least brightness range `levels` stretches by, so an unlit control stays dark


def shrunk(a: np.ndarray, n: int) -> np.ndarray:
    """`a` (h, w) at 1/n of its size, mirrored copies filling the same frame."""
    if n <= 1:
        return a
    h, w = a.shape
    small = cv2.resize(a, (w // n, h // n), interpolation=cv2.INTER_AREA)
    row = np.concatenate([small[:, ::-1] if i % 2 else small for i in range(n)], 1)
    full = np.concatenate([row[::-1] if i % 2 else row for i in range(n)], 0)
    return full if full.shape == a.shape else cv2.resize(full, (w, h))


def pick_device(name: str) -> str:
    if name != "auto":
        return name
    if torch.cuda.is_available():  # ROCm builds answer here too
        return "cuda"
    return "mps" if torch.backends.mps.is_available() else "cpu"


def fined(g: np.ndarray, px: float) -> np.ndarray:
    """`g` (h, w), 0 to 255, without its forms larger than about `px`: each
    point against its surroundings, with the contrast evened over the frame."""
    s = px / 4
    d = g.astype(np.float32)
    d = d - cv2.GaussianBlur(d, (0, 0), s)
    around = np.sqrt(cv2.GaussianBlur(d * d, (0, 0), s)) + 12  # 12: flat areas stay flat
    return np.clip(118 + d / around * 62, 0, 255)


class Levels:
    """The control's brightness, 0 to 255: stretched to the full range by its
    own percentiles, eased over frames so it does not pulse, then shrunk
    (`shrunk`), its thin lines widened to a width the latent grid (8 px a cell)
    can hold, and its large forms taken out (`fined`), each where asked."""

    def __init__(self, shrink: int = 1, widen: bool = False, fine: float = 0.0,
                 ease: float = 0.9):
        self.shrink, self.widen, self.fine, self.ease = shrink, widen, fine, ease
        self.lo: float | None = None
        self.hi: float | None = None

    def __call__(self, rgb: np.ndarray) -> np.ndarray:
        g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
        lo, hi = (float(v) for v in np.percentile(g, (1, 99.5)))
        if self.lo is None or self.hi is None:
            self.lo, self.hi = lo, hi
        else:
            self.lo += (lo - self.lo) * (1 - self.ease)
            self.hi += (hi - self.hi) * (1 - self.ease)
        g = np.clip((g - self.lo) / max(self.hi - self.lo, FLOOR), 0, 1) * 255
        g = shrunk(g, self.shrink)
        if self.widen:
            g = np.maximum(g, cv2.GaussianBlur(cv2.dilate(g, np.ones((7, 7))), (0, 0), 5))
        if self.fine > 0:
            g = fined(g, self.fine)
        return g.astype(np.uint8)


class Styler:
    """The models on `device`, and one step of them at `size` (w, h)."""

    def __init__(self, device: str, size: tuple[int, int], prompt: str, seed: int = 21):
        from diffusers import (
            AutoencoderTiny,
            ControlNetModel,
            StableDiffusionPipeline,
            UNet2DConditionModel,
        )
        from transformers import CLIPTextModel, CLIPTokenizer

        w, h = size
        if w % 64 or h % 64:
            raise SystemExit(f"--size {w}x{h}: both sides must be multiples of 64")
        self.device, self.size = device, size
        self.dtype = torch.float32 if device == "cpu" else torch.float16
        half = {"variant": "fp16", "torch_dtype": torch.float16}
        unet = UNet2DConditionModel.from_pretrained(SD15, subfolder="unet", **half)
        lora, alphas = StableDiffusionPipeline.lora_state_dict(
            LORA[0], weight_name=LORA[1], unet_config=unet.config)[:2]
        StableDiffusionPipeline.load_lora_into_unet(lora, network_alphas=alphas, unet=unet)
        unet.fuse_lora()
        unet.unload_lora()
        put = {"device": device, "dtype": self.dtype, "memory_format": torch.channels_last}
        self.unet = unet.to(**put).eval()
        self.control = ControlNetModel.from_pretrained(CONTROL).to(**put).eval()
        self.vae = AutoencoderTiny.from_pretrained(TAESD).to(**put).eval()
        self.tokens = CLIPTokenizer.from_pretrained(SD15, subfolder="tokenizer")
        self.text = CLIPTextModel.from_pretrained(SD15, subfolder="text_encoder", **half)
        self.text.to(device=device, dtype=self.dtype).eval()
        beta = torch.linspace(0.00085**0.5, 0.012**0.5, 1000) ** 2
        self.kept = torch.cumprod(1 - beta, 0)
        g = torch.Generator().manual_seed(seed)
        self.noise = torch.randn(1, 4, h // 8, w // 8, generator=g).to(device, self.dtype)
        self.kernels = []
        for s in SIGMAS:
            x = torch.arange(-3 * s, 3 * s + 1, dtype=torch.float32)
            k = torch.exp(-(x**2) / (2 * s * s))
            self.kernels.append((k / k.sum()).to(device))
        self.say(prompt)

    @torch.inference_mode()
    def say(self, prompt: str) -> None:
        ids = self.tokens([prompt], padding="max_length", max_length=77, truncation=True,
                          return_tensors="pt").input_ids.to(self.device)
        self.words = self.text(ids)[0]

    def wait(self) -> None:
        if self.device == "cuda":
            torch.cuda.synchronize()
        elif self.device == "mps":
            torch.mps.synchronize()

    def _up(self, a: np.ndarray) -> torch.Tensor:
        t = torch.from_numpy(a).to(self.device)
        t = t[..., None].expand(-1, -1, 3) if t.ndim == 2 else t
        return t.permute(2, 0, 1)[None].to(self.dtype) / 255

    def _guard(self, z: torch.Tensor, base: torch.Tensor, protect: float) -> torch.Tensor:
        """`z` with its change from `base` held back octave by octave, the
        largest most (`FREED`, scaled by `protect`)."""
        finer = z - base
        out = base
        for freed, k in zip(FREED, self.kernels):
            r = len(k) // 2
            x = torch.nn.functional.pad(finer.transpose(0, 1), (r, r, r, r), mode="replicate")
            x = torch.nn.functional.conv2d(x, k.view(1, 1, 1, -1))
            x = torch.nn.functional.conv2d(x, k.view(1, 1, -1, 1)).transpose(0, 1)
            out = out + (1 - protect * (1 - freed)) * (finer - x)
            finer = x
        return out + (1 - protect * (1 - FREED[-1])) * finer

    @torch.inference_mode()
    def __call__(self, base: np.ndarray, light: np.ndarray, strength: int, weight: float,
                 protect: float = 0.0, clock: dict[str, list[float]] | None = None) -> np.ndarray:
        """`base` (h, w, 3) and `light` (h, w), uint8 at `size`; the result
        likewise. With `clock` the GPU is waited on after each part and its
        ms appended there, which makes the whole slower than without."""
        t0 = time.perf_counter()

        def lap(name: str) -> None:
            nonlocal t0
            if clock is not None:
                self.wait()
                t1 = time.perf_counter()
                clock.setdefault(name, []).append((t1 - t0) * 1000)
                t0 = t1

        picture, cond = self._up(base), self._up(light)
        lap("upload")
        z0 = self.vae.encode(picture * 2 - 1).latents
        lap("encode")
        a = float(self.kept[strength])
        x = a**0.5 * z0 + (1 - a) ** 0.5 * self.noise
        t = torch.tensor(strength, device=self.device)
        down, mid = self.control(x, t, self.words, controlnet_cond=cond,
                                 conditioning_scale=weight, return_dict=False)
        lap("control")
        eps = self.unet(x, t, self.words, down_block_additional_residuals=down,
                        mid_block_additional_residual=mid, return_dict=False)[0]
        lap("unet")
        # in 32 bits: at a high strength the division magnifies half-precision error
        z = (x.float() - (1 - a) ** 0.5 * eps.float()) / a**0.5
        if protect > 0:
            z = self._guard(z, z0.float(), protect)
            lap("protect")
        out = self.vae.decode(z.to(self.dtype), return_dict=False)[0]
        out = ((out[0].float().clamp(-1, 1) + 1) * 127.5).byte().permute(1, 2, 0)
        lap("decode")
        out = out.cpu().numpy()
        lap("download")
        return out


def fitted(a: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """`a` cropped about its middle to `size`'s shape, then resized to it."""
    (w, h), (ah, aw) = size, a.shape[:2]
    k = min(aw / w, ah / h)
    cw, ch = round(w * k), round(h * k)
    x, y = (aw - cw) // 2, (ah - ch) // 2
    return cv2.resize(a[y:y + ch, x:x + cw], size, interpolation=cv2.INTER_AREA)


def moving_pair(k: int, size: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
    """A made-up base (sky over ground) and control (a turning hexagon), frame `k`."""
    w, h = size
    base = np.empty((h, w, 3), np.uint8)
    base[: h // 2], base[h // 2:] = (110, 150, 215), (40, 80, 30)
    ang = np.arange(6) * np.pi / 3 + k * 0.03
    pts = np.stack([w / 2 + h * 0.3 * np.cos(ang), h / 2 + h * 0.3 * np.sin(ang)], 1)
    ctl = np.zeros((h, w, 3), np.uint8)
    cv2.polylines(ctl, [pts.round().astype(np.int32)], True, (255, 255, 255), max(2, h // 25))
    return base, ctl


def spread(ms: list[float]) -> str:
    s = sorted(ms)
    return f"{statistics.median(s):7.1f} ms   p95 {s[math.ceil(0.95 * (len(s) - 1))]:7.1f}"


def bench(a: argparse.Namespace, device: str) -> None:
    rows = []
    for size in a.sizes:
        st, lv = Styler(device, size, a.prompt), Levels(a.shrink, a.widen, a.fine)
        pairs = [moving_pair(k, size) for k in range(a.frames)]
        for k in range(a.warm):  # kernels are built and picked on the first passes
            st(pairs[k % len(pairs)][0], lv(pairs[k % len(pairs)][1]), a.strength, a.weight, a.protect)
        if device == "cuda":
            torch.cuda.reset_peak_memory_stats()
        parts: dict[str, list[float]] = {}
        whole, prep = [], []
        for base, ctl in pairs:
            t0 = time.perf_counter()
            light = lv(ctl)
            t1 = time.perf_counter()
            st(base, light, a.strength, a.weight, a.protect)
            prep.append((t1 - t0) * 1000)
            whole.append((time.perf_counter() - t0) * 1000)
        for base, ctl in pairs:
            st(base, lv(ctl), a.strength, a.weight, a.protect, parts)
        print(f"\n{size[0]}x{size[1]} on {device}")
        print(f"  whole frame {spread(whole)}   = {1000 / statistics.median(whole):.1f} fps")
        print(f"  levels      {spread(prep)}")
        for name, ms in parts.items():
            print(f"  {name:11s} {spread(ms)}")
        row = {"size": size, "whole_ms": whole, "levels_ms": prep, "parts_ms": parts}
        if device == "cuda":
            row["peak_gb"] = torch.cuda.max_memory_allocated() / 2**30
            print(f"  peak memory {row['peak_gb']:.1f} GB")
        rows.append(row)
        del st
        if device == "cuda":
            torch.cuda.empty_cache()
    if a.json:
        gpu = torch.cuda.get_device_name(0) if device == "cuda" else device
        with open(a.json, "w") as f:
            json.dump({"gpu": gpu, "torch": torch.__version__, "runs": rows}, f, indent=1)
        print(f"\nwrote {a.json}")


def paired(base, control, base_fps: float, control_fps: float) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Each frame of `base` with the frame of `control` on show at that time, control frames
    dropped or repeated as their rates ask, until either clip runs out."""
    n, at, held = 0, -1, None
    while True:
        ok, frame = base.read()
        want = int(n * control_fps / base_fps + 1e-6)
        while ok and at < want:
            ok, held = control.read()
            at += 1
        if not ok:
            return
        yield frame, held
        n += 1


def files(a: argparse.Namespace, device: str) -> None:
    for p in (a.base, a.control):       # opening the writer empties the file it is given
        if os.path.exists(p) and os.path.exists(a.out) and os.path.samefile(p, a.out):
            raise SystemExit(f"{a.out} is {p}: write the result to another file")
    st, lv = Styler(device, a.size, a.prompt), Levels(a.shrink, a.widen, a.fine)
    ins = [cv2.VideoCapture(p) for p in (a.base, a.control)]
    for p, v in zip((a.base, a.control), ins):
        if not v.isOpened():
            raise SystemExit(f"cannot read {p}")
    fps = ins[0].get(cv2.CAP_PROP_FPS) or 30.0
    control_fps = ins[1].get(cv2.CAP_PROP_FPS) or fps
    out = cv2.VideoWriter(a.out, cv2.VideoWriter_fourcc(*"mp4v"), fps, a.size)
    if not out.isOpened():
        raise SystemExit(f"cannot write {a.out}")
    n, change, last = 0, [], None
    for got in itertools.islice(paired(*ins, fps, control_fps), a.frames or None):
        base, ctl = (fitted(cv2.cvtColor(f, cv2.COLOR_BGR2RGB), a.size) for f in got)
        img = st(base, lv(ctl), a.strength, a.weight, a.protect)
        out.write(cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
        if last is not None:
            change.append([float(np.abs(x.astype(np.int16) - y).mean())
                           for x, y in ((img, last[0]), (base, last[1]))])
        last, n = (img, base), n + 1
    out.release()
    print(f"wrote {n} frames to {a.out}")
    if change:
        r, b = np.mean(change, 0)
        print(f"mean change a frame, 0-255: result {r:.1f}, base {b:.1f}")


class Newest(threading.Thread):
    """Receives NDI source `want` and keeps only its newest frame, with its
    arrival time. `take` waits for one not taken yet."""

    def __init__(self, want: str):
        super().__init__(daemon=True)
        self.want, self.name = want, "ndi-in"
        self.ready = threading.Condition()
        self.frame: tuple[np.ndarray, float] | None = None
        self.stop = threading.Event()
        self.fault: Exception | None = None
        self.came = 0

    def run(self) -> None:
        try:
            self._receive()
        except Exception as e:  # noqa: BLE001 - raised again by `take`, on the caller's thread
            self.fault = e

    def _receive(self) -> None:
        import cyndilib as ndi

        finder = ndi.Finder()
        finder.open()
        rx = ndi.Receiver(color_format=ndi.RecvColorFormat.RGBX_RGBA,
                          bandwidth=ndi.RecvBandwidth.highest)
        video = ndi.VideoFrameSync()
        rx.frame_sync.set_video_frame(video)
        source, stamp, said = None, None, None
        try:
            while not self.stop.is_set():
                if source is None:
                    names = finder.get_source_names()
                    hit = next((n for n in names if self.want in n), None)
                    if hit is None:
                        if names != said:
                            print(f"waiting for '{self.want}'; NDI sources now: {names}")
                            said = names
                        time.sleep(0.25)
                        continue
                    source = finder.get_source(hit)
                    rx.set_source(source)
                    print(f"receiving {hit}")
                rx.frame_sync.capture_video()  # the newest frame, never waits
                if video.xres <= 0 or video.get_timestamp_posix() == stamp:
                    time.sleep(0.001)
                    continue
                stamp = video.get_timestamp_posix()
                w, h = int(video.xres), int(video.yres)
                stride = int(video.get_line_stride()) or w * 4
                flat = np.asarray(video.get_array(), np.uint8)
                px = flat[: h * stride].reshape(h, stride)[:, : w * 4].reshape(h, w, 4)
                with self.ready:
                    self.frame = (px[..., :3].copy(), time.perf_counter())
                    self.came += 1
                    self.ready.notify()
        finally:
            rx.set_source(None)
            finder.close()

    def take(self, wait: float = 1.0) -> tuple[np.ndarray, float] | None:
        with self.ready:
            if self.frame is None:
                self.ready.wait(wait)
            got, self.frame = self.frame, None
        if self.fault is not None:
            raise self.fault
        return got


def ndi_sender(name: str, size: tuple[int, int]):
    from fractions import Fraction

    import cyndilib as ndi

    video = ndi.VideoSendFrame()
    video.set_resolution(*size)
    video.set_fourcc(ndi.FourCC.RGBA)
    video.set_frame_rate(Fraction(30, 1))
    # unclocked: a result goes out when it is made, not held back to a frame rate
    snd = ndi.Sender(name, clock_video=False)
    snd.set_video_frame(video)
    snd.open()
    return snd


def live(a: argparse.Namespace, device: str) -> None:
    if a.ip:  # the NDI library reads this once, as it loads
        folder = Path(tempfile.mkdtemp(prefix="ndi-"))
        (folder / "ndi-config.v1.json").write_text(
            json.dumps({"ndi": {"networks": {"ips": ",".join(a.ip)}}}))
        os.environ["NDI_CONFIG_DIR"] = str(folder)
    import cyndilib  # noqa: F401 - found missing before the models load, not after

    st, lv = Styler(device, a.size, a.prompt), Levels(a.shrink, a.widen, a.fine)
    blank = np.zeros((a.size[1], a.size[0], 3), np.uint8)
    for _ in range(a.warm):
        st(blank, blank[..., 0], a.strength, a.weight, a.protect)
    snd = ndi_sender(a.send, a.size)
    rx = Newest(a.source)
    rx.start()
    rgba = np.full((a.size[1], a.size[0], 4), 255, np.uint8)
    held: list[float] = []
    n, came, mark, end = 0, 0, time.perf_counter(), time.perf_counter() + (a.seconds or 1e9)
    print(f"sending '{a.send}'; Ctrl+C stops")
    try:
        while time.perf_counter() < end:
            got = rx.take()
            if got is not None:
                pair, at = got
                half = pair.shape[1] // 2
                base, ctl = fitted(pair[:, :half], a.size), fitted(pair[:, half:], a.size)
                rgba[..., :3] = st(base, lv(ctl), a.strength, a.weight, a.protect)
                snd.write_video(rgba.ravel())
                held.append((time.perf_counter() - at) * 1000)
                n += 1
            now = time.perf_counter()
            if now - mark >= 2.0:
                if held:
                    print(f"{n / (now - mark):5.1f} fps out   {(rx.came - came) / (now - mark):5.1f} in"
                          f"   held {spread(held)}", flush=True)
                n, came, mark, held = 0, rx.came, now, []
    except KeyboardInterrupt:
        pass
    finally:
        rx.stop.set()
        rx.join(2)
        snd.close()


def size_of(s: str) -> tuple[int, int]:
    w, h = s.lower().split("x")
    return int(w), int(h)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--device", default="auto", help="auto, cuda (ROCm too), mps or cpu")
    common.add_argument("--prompt", default=PROMPT, help="what the scene is made of")
    common.add_argument("--strength", type=int, default=800, help="1 to 999 (800)")
    common.add_argument("--weight", type=float, default=1.5, help="the control's weight (1.5)")
    common.add_argument("--shrink", type=int, default=1, help="the control at 1/n size (1)")
    common.add_argument("--fine", type=float, default=112,
                        help="take out the control's forms larger than this, px; 0: none (112)")
    common.add_argument("--widen", action="store_true", help="thicken the control's thin lines")
    common.add_argument("--protect", type=float, default=1.0,
                        help="how far the base's large forms are held, 0 to 1 (1)")
    sub = ap.add_subparsers(dest="do", required=True)
    b = sub.add_parser("bench", parents=[common])
    b.add_argument("--sizes", type=size_of, nargs="+",
                   default=[(448, 448), (512, 512), (640, 384), (768, 448)])
    b.add_argument("--frames", type=int, default=60)
    b.add_argument("--warm", type=int, default=10)
    b.add_argument("--json", default="")
    f = sub.add_parser("files", parents=[common])
    f.add_argument("base")
    f.add_argument("control")
    f.add_argument("out")
    f.add_argument("--size", type=size_of, default=(768, 448))
    f.add_argument("--frames", type=int, default=0, help="stop after this many (0: all)")
    v = sub.add_parser("live", parents=[common])
    v.add_argument("--source", required=True, help="part of the NDI source's name")
    v.add_argument("--ip", nargs="+", default=[],
                   help="addresses of machines to look on, where the network hides NDI senders")
    v.add_argument("--send", default="Hyperspace style")
    v.add_argument("--size", type=size_of, default=(640, 384))
    v.add_argument("--warm", type=int, default=10)
    v.add_argument("--seconds", type=float, default=0, help="stop after this long (0: never)")
    a = ap.parse_args(argv)
    if not 1 <= a.strength <= 999:
        ap.error("--strength is 1 to 999")
    if a.shrink < 1 or a.fine < 0 or not 0 <= a.protect <= 1:
        ap.error("--shrink is 1 or more, --fine 0 or more, --protect 0 to 1")
    device = pick_device(a.device)
    if device == "cpu":
        print("no GPU found: running on the CPU, seconds a frame", file=sys.stderr)
    {"bench": bench, "files": files, "live": live}[a.do](a, device)


if __name__ == "__main__":
    main()
