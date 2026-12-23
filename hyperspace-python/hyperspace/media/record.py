"""Record: output 1's picture, and a sound the operator picks, saved to a
video file at a preset's shape and a constant 60 fps.

A `Preset` is a file's shape: `reel` (1080×1920, 9:16, Instagram's reel) or
`hd` (1920×1080, 16:9), both H.264 High at 60 fps, BT.709 limited range,
AAC stereo at 48 kHz, in an ``.mp4``. A frame of another shape is
**cropped**, never letterboxed: the centred rect of the preset's shape
(`cover`), scaled to the preset's size. A 9:16 crop of a 16:9 frame is
narrow — at the 1080p render cap 608×1080, upscaled 1.8× — so the panel
says the crop and its scale (`Recorder.note`).

The recorder is a publisher in shape (media/publish.py) that `_draw_render`
adds to output 1's view while it records, with its own tap when the window
has none — what is recorded is what output 1 shows, dim and hands
included. Each frame it is handed the picture it:

1. picks the frame's slot on the file's 60 fps grid (`Pace`): a frame
   the file does not need (every other one on a 120 Hz display) is
   skipped before any work; a late one leaves a gap the writer fills with
   the frame before (`filled`), so the file is constant frame rate
   whatever the display did;
2. draws it, cropped and scaled, as NV12 into an 8-bit texture of
   ``w × 1.5h`` on the GPU (`NV12_FS`: the luma plane, then the chroma
   rows, rows top first) — the readback is 1.5 bytes a pixel and the
   writer converts nothing;
3. reads it into one of two pixel-pack buffers (a GPU command, no wait)
   and copies the other, filled at the last recorded frame, into a buffer
   from a fixed pool for the writer. With no buffer free — the writer has
   `POOL` frames it has not encoded — the frame is dropped (`dropped`),
   never queued: the frame thread never waits on the encoder.

The writer (`_Writer`, thread ``media-record``) opens the file at the first
frame, with the first encoder in `VIDEO_CODECS` that opens (Apple's
hardware H.264, else libx264), encodes each frame at its slot, and the
sound alongside (`Recorder.hear`: this frame's samples of the chosen
source, resampled to 48 kHz stereo). It writes ``<name>.mp4.part`` and
renames it to ``<name>.mp4`` once the file is whole.

**Where the file goes.** A file is always made on this Mac's disk
(`Recorder.work`: `MADE_IN` in the home) and, once whole, moved into the
recordings folder (`record_folder`): ``record.folder`` in ``machine.json``, with none the
library's `SHARED` folder (``<library>/recordings``, in the cloud folder
both Macs and a phone see). So a cloud folder's sync never sees a growing
file and never slows the writer. With no such folder, or one that cannot
be reached (`_Writer.kept`), the file stays where it was made, said.

**Sound** (`Recorder.audio`, `audio_choices`): none; a source the audio
engine already has this frame — ``audio`` (AUDIO's pick, what the analyzers
hear), the running mic / file / mix bus, an ``audio-in`` device's bus by its
role — read from `AudioEngine.blocks` once a frame after `step`; or any
input device by name, captured by the recorder's own stream, opened on the
pool when the recording starts. A source with more than two channels gives
its first two. While the source is absent (not running, the stream not open
yet) the file gets silence for that time, so sound and picture stay in step.

Start and stop are asked from anywhere (`ask`: the panel, ``record.on``)
and carried out on the frame with the render context current (`take`).
A stop flushes the last frame read and leaves the writer to finish the
file; only the app's exit (`close`) waits for it. Nothing here imports
`av` or `sounddevice` until a recording starts (tests/host/test_boundary.py).
"""

from __future__ import annotations

import collections
import queue
import shutil
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np

from .. import machinestore
from . import live, pool
from .publish import _Rate

# --------------------------------------------------------------------------
# presets


@dataclass(frozen=True)
class Preset:
    """A file's shape: `size` (w, h, both even), `fps`, the video bitrate."""

    key: str
    label: str
    size: tuple[int, int]
    fps: int
    bitrate: int


PRESETS: tuple[Preset, ...] = (
    Preset("reel", "Reel 9:16", (1080, 1920), 60, 25_000_000),
    Preset("hd", "HD 16:9", (1920, 1080), 60, 25_000_000),
)
DEFAULT_PRESET = "reel"
# the encoders tried in order: the first that opens at the preset's size writes the file
VIDEO_CODECS = ("h264_videotoolbox", "libx264")
CODEC_OPTIONS = {"h264_videotoolbox": {"profile": "high"},
                 "libx264": {"preset": "veryfast", "profile": "high"}}
AUDIO_RATE = 48_000
AUDIO_BITRATE = 192_000
POOL = 12                 # frames between the frame thread and the encoder (0.2 s at 60 fps)
JOIN_S = 5.0              # how long the app's exit waits for a file to be finished
MAX_FILL_S = 2.0          # a gap longer than this is left a gap, not filled with copies
CHOICE_KEYS = ("preset", "audio")    # this Mac's choice: keys of the store's `record`
DONE_KEPT = 8             # the names of the files finished last, kept for a client to find its own
MADE_IN = "recording"     # the home's folder a file is made in
STARTING = "starting: the encoder loads"   # a recording's status until its writer can take frames
SHARED = "recordings"     # the library's folder of recordings
# BT.709 (AVCOL_PRI/TRC/SPC_BT709) and limited range (AVCOL_RANGE_MPEG), as libav numbers them
BT709, LIMITED = 1, 1


def record_folder(cfg: dict, home=None, library=None) -> Path | None:
    """Where whole files are moved: the ``record`` namespace's ``folder``, `~` expanded, a
    relative path relative to the home; with none, `SHARED` in `library`
    (the library's folder); None with neither."""
    section = cfg.get("record") if isinstance(cfg, dict) else None
    raw = section.get("folder") if isinstance(section, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        return Path(library) / SHARED if library else None
    folder = Path(raw.strip()).expanduser()
    if not folder.is_absolute() and home is not None:
        folder = Path(home) / folder
    return folder


def preset_of(key: str) -> Preset:
    """The preset named `key`; the default's for any other."""
    return next((p for p in PRESETS if p.key == key),
                next(p for p in PRESETS if p.key == DEFAULT_PRESET))


def cover(src: tuple[int, int], dst: tuple[int, int]) -> tuple[float, float, float, float]:
    """The centred rect of `dst`'s shape inside `src`, (x, y, w, h) in
    source pixels from the top left: what a recording of shape `dst` keeps
    of a frame of size `src`."""
    sw, sh = float(src[0]), float(src[1])
    want = dst[0] / dst[1]
    if sw / sh > want:
        w = sh * want
        return ((sw - w) / 2.0, 0.0, w, sh)
    h = sw / want
    return (0.0, (sh - h) / 2.0, sw, h)


class Pace:
    """A frame's slot on the file's `fps` grid, from the time it was drawn,
    or None for a frame the file skips. The first frame is slot 0.

    The display's rate is followed (an average of the frames' intervals),
    as frames per slot:

    - **under 0.75** (the render is slow): each frame takes the slot it is
      nearest, so a 30 fps render lands on every other slot, evenly, and
      the writer fills the slots between;
    - **from 1.5** (a 120 Hz display): every `round(ratio)`-th frame is
      taken, the others skipped;
    - a taken frame otherwise gets the slot after the last one, unless the
      file has drifted more than one and a half slots off the clock: ahead,
      the frame is skipped; behind, it takes the slot it is nearest and the
      slots between are a gap the writer fills.

    The window keeps a display's jitter off the file: a steady 60 Hz
    never skips or fills, and a 59.94 Hz one fills a slot about every 25 s."""

    def __init__(self, fps: int):
        self.fps = float(fps)
        self.t0: float | None = None
        self.prev = 0.0
        self.dt: float | None = None     # the frames' interval, averaged
        self.since = 0                   # frames since the last one taken
        self.last = -1

    def slot(self, t: float) -> int | None:
        if self.t0 is None:
            self.t0 = self.prev = t
            self.last = 0
            return 0
        d, self.prev = t - self.prev, t
        if d > 0:
            self.dt = d if self.dt is None else self.dt * 0.9 + d * 0.1
        ratio = 1.0 / (self.dt * self.fps) if self.dt else 1.0
        self.since += 1
        if self.since < (round(ratio) if ratio >= 1.5 else 1):
            return None
        ideal = (t - self.t0) * self.fps
        nxt = self.last + 1
        if ratio < 0.75:
            s = max(nxt, round(ideal))
        elif ideal < nxt - 1.5:
            return None
        elif ideal > nxt + 1.5:
            s = round(ideal)
        else:
            s = nxt
        self.since, self.last = 0, s
        return s


def stamp(seconds: float) -> str:
    """``mm:ss`` (``h:mm:ss`` past the hour)."""
    s = max(0, int(seconds))
    h, m = divmod(s // 60, 60)
    return f"{h}:{m:02d}:{s % 60:02d}" if h else f"{m:02d}:{s % 60:02d}"


# --------------------------------------------------------------------------
# sound sources

ENGINE = "bus:"           # a source the audio engine has: bus:<name>
DEVICE = "device:"        # an input device the recorder captures itself: device:<name>
NO_SOUND = ""
# AUDIO's pick as the engine names it (`audio.AUDIO_SOURCE`); not imported:
# media is a patch module and reaches the meta controller's engine duck-typed
AUDIO_PICK = "audio"


def audio_choices(engine, devices=None) -> list[tuple[str, str]]:
    """(key, label) of every sound a recording can take: none; AUDIO's pick
    and each bus the engine has now; each input device (`devices`,
    `audio.input_devices`' list; scanned by the engine when None) that is
    not already one of those buses."""
    out = [(NO_SOUND, "No sound")]
    if engine is None:
        return out
    buses = sorted(getattr(engine, "buses", {}) or {})
    if getattr(engine, "on", False):
        label = getattr(engine, "label", "") or getattr(engine, "mode", "")
        out.append((ENGINE + AUDIO_PICK, f"AUDIO: {label}" if label else "AUDIO"))
    out += [(ENGINE + name, f"source: {name}") for name in buses if name != AUDIO_PICK]
    if devices is None:
        devices = getattr(engine, "devices", []) or []
    out += [(DEVICE + d["name"], f"device: {d['name']}") for d in devices]
    return out


def choice_label(key: str) -> str:
    """How a sound choice reads where its source is not listed now."""
    if key == NO_SOUND:
        return "No sound"
    if key.startswith(ENGINE):
        return f"source: {key[len(ENGINE):]}"
    if key.startswith(DEVICE):
        return f"device: {key[len(DEVICE):]}"
    return key


class _DeviceCapture:
    """An input device captured for a recording: a PortAudio stream of up to
    two channels at 48 kHz, opened on the pool (`open`), its callback
    keeping a copy of each block; `drain` is what came since the last
    drain, None while not open."""

    def __init__(self, name: str):
        self.name = name
        self.stream = None
        self.error = ""
        self.closed = False
        self._blocks: list[np.ndarray] = []
        self._lock = threading.Lock()

    def _push(self, data, _frames, _t, _status) -> None:
        block = np.array(data, np.float32)
        with self._lock:
            self._blocks.append(block)

    def open(self) -> None:
        try:
            sd = live.need("sounddevice")
            dev = next((k, d) for k, d in enumerate(sd.query_devices())
                       if d["max_input_channels"] > 0 and self.name.lower() in d["name"].lower())
        except StopIteration:
            self.error = f"no input device named {self.name!r}"
            return
        except Exception as e:  # noqa: BLE001 — the recording goes on silent, said
            self.error = live._said(e)
            return
        try:
            ch = max(1, min(2, int(dev[1]["max_input_channels"])))  # DEBT: record-first-two-channels
            stream = sd.InputStream(device=dev[0], channels=ch, samplerate=AUDIO_RATE,
                                    callback=self._push)
            stream.start()
        except Exception as e:  # noqa: BLE001
            self.error = live._said(e)
            return
        if self.closed:                # stopped while it opened
            live._quiet(stream.stop)
            live._quiet(stream.close)
            return
        self.stream = stream

    def drain(self):
        if self.stream is None:
            return None
        with self._lock:
            blocks, self._blocks = self._blocks, []
        x = np.concatenate(blocks) if blocks else np.empty((0, 1), np.float32)
        return x, float(AUDIO_RATE)

    def close(self) -> None:
        self.closed = True
        stream, self.stream = self.stream, None
        if stream is not None:
            live._quiet(stream.stop)
            live._quiet(stream.close)


# --------------------------------------------------------------------------
# the GPU pass: cropped, scaled, BT.709 limited range, NV12

NV12_VS = """
#version 330
in vec2 in_pos;
void main() { gl_Position = vec4(in_pos, 0.0, 1.0); }
"""

# Drawn into an 8-bit, one-channel target of w × 1.5h. Target row r (row 0
# is the first a readback returns) is the file's row r, top first: rows
# below h are luma, one per picture row; the rest are the interleaved
# chroma rows, U then V per pair of columns, each the mean of its 2×2
# block. Shrinking (`u_down`), a luma sample is the mean of four taps a
# quarter pixel about its centre, so a downscale up to 2× is filtered; at
# 1:1 or enlarging it is one tap, so a 1:1 picture is copied exactly.
NV12_FS = """
#version 330
uniform sampler2D u_src;
uniform vec2 u_src_size;   // the picture's size, px
uniform vec4 u_crop;       // the kept rect, px from the picture's top left
uniform vec2 u_size;       // the file's size, px
uniform bool u_down;       // the kept rect is larger than the file
out vec4 f;

const vec3 KY = vec3(0.2126, 0.7152, 0.0722);

vec3 at(vec2 p) {          // p: px in the file, from its top left
    vec2 s = u_crop.xy + p / u_size * u_crop.zw;
    vec2 uv = vec2(s.x, u_src_size.y - s.y) / u_src_size;   // GL's rows run bottom first
    return clamp(texture(u_src, uv).rgb, 0.0, 1.0);
}

vec3 four(vec2 c, float d) {
    return 0.25 * (at(c + vec2(-d, -d)) + at(c + vec2(d, -d))
                 + at(c + vec2(-d, d)) + at(c + vec2(d, d)));
}

void main() {
    float row = floor(gl_FragCoord.y);
    float col = floor(gl_FragCoord.x);
    float v;
    if (row < u_size.y) {
        vec2 c = vec2(col + 0.5, row + 0.5);
        vec3 rgb = u_down ? four(c, 0.25) : at(c);
        v = 16.0 + 219.0 * dot(KY, rgb);
    } else {
        float j = row - u_size.y;
        float cx = floor(col * 0.5);
        vec3 rgb = four(vec2(2.0 * cx + 1.0, 2.0 * j + 1.0), 0.5);
        float y = dot(KY, rgb);
        v = mod(col, 2.0) < 0.5 ? 128.0 + 224.0 * (rgb.b - y) / 1.8556
                                : 128.0 + 224.0 * (rgb.r - y) / 1.5748;
    }
    f = vec4(clamp(v, 0.0, 255.0) / 255.0);
}
"""


class Nv12Pass:
    """The GL half of a recording on the render context `ctx`: a texture's
    picture drawn as NV12 at `size` (`draw`), read into two pixel-pack
    buffers taken in turn (`read`). Made at `Recorder.take`'s start,
    released at its stop."""

    def __init__(self, ctx, size: tuple[int, int]):
        import moderngl
        self.ctx, self.size = ctx, (int(size[0]), int(size[1]))
        w, h = self.size
        self.bytes = w * h * 3 // 2
        self.prog = ctx.program(vertex_shader=NV12_VS, fragment_shader=NV12_FS)
        self.vbo = ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], np.float32).tobytes())
        self.vao = ctx.vertex_array(self.prog, [(self.vbo, "2f", "in_pos")])
        self.sampler = ctx.sampler(filter=(moderngl.LINEAR, moderngl.LINEAR),
                                   repeat_x=False, repeat_y=False)
        self.tex = ctx.texture((w, h * 3 // 2), 1, dtype="f1")
        self.fbo = ctx.framebuffer(color_attachments=[self.tex])
        self.pbo = [ctx.buffer(reserve=self.bytes), ctx.buffer(reserve=self.bytes)]
        self._k = 0

    def draw(self, tex) -> None:
        """`tex`'s picture, cropped to the file's shape, as NV12 in the target."""
        import moderngl
        ctx = self.ctx
        w, h = self.size
        sw, sh = int(tex.size[0]), int(tex.size[1])
        self.prog["u_src_size"].value = (float(sw), float(sh))
        crop = cover((sw, sh), (w, h))
        self.prog["u_crop"].value = crop
        self.prog["u_down"].value = crop[3] > h * 1.01
        self.prog["u_size"].value = (float(w), float(h))
        self.prog["u_src"].value = 0
        self.fbo.use()
        ctx.viewport = (0, 0, w, h * 3 // 2)
        ctx.disable(moderngl.BLEND)
        tex.use(0)
        self.sampler.use(0)
        try:
            self.vao.render(moderngl.TRIANGLE_STRIP)
        finally:
            self.sampler.clear(0)

    def read(self) -> int:
        """The target into the next pixel-pack buffer (no wait); its index."""
        k, self._k = self._k, self._k ^ 1
        self.tex.read_into(self.pbo[k], alignment=1)
        return k

    def release(self) -> None:
        for o in (*self.pbo, self.fbo, self.tex, self.sampler, self.vao, self.vbo, self.prog):
            live._quiet(o.release)
        self.pbo = []


# --------------------------------------------------------------------------
# the writer thread


def _open_codec(av, name: str, preset: Preset):
    """Open `name` standalone at `preset`'s size, so one that will not open
    is known before the file is made. Raises when it will not."""
    cc = av.CodecContext.create(name, "w")
    cc.width, cc.height = preset.size
    cc.pix_fmt = "nv12"
    cc.time_base = Fraction(1, preset.fps)
    cc.framerate = Fraction(preset.fps, 1)
    cc.bit_rate = preset.bitrate
    cc.options = dict(CODEC_OPTIONS.get(name, {}))
    cc.open()


class _Writer:
    """The file: opened at the first frame, written on its own thread from
    `jobs` — ``("v", slot, buffer)`` a frame (its buffer goes back to `free`
    once encoded), ``("a", samples, rate)`` sound, ``("end",)`` the last.
    `codecs` are tried in order (`_open_codec`).

    The file is written in `work` (`path`'s folder with none) and moved to
    `path` once whole. `saved` is where it is then: `path`, or its name in
    `work` when `path`'s folder could not be reached, `kept` saying why."""

    def __init__(self, path: Path, preset: Preset, sound: bool, free: queue.Queue,
                 codecs=VIDEO_CODECS, work: Path | None = None):
        self.path, self.preset, self.sound = path, preset, sound
        self.work = Path(work) if work is not None else path.parent
        self.saved: Path | None = None
        self.kept = ""
        self.free, self.codecs = free, tuple(codecs)
        self.jobs: queue.Queue = queue.Queue()
        self.error = ""
        self.codec = ""
        self.frames = 0          # frames written, copies included
        self.filled = 0          # of them, copies of the frame before (a gap)
        self.done = False
        self.ready = threading.Event()   # set: the encoder's library is in, or the writer failed
        self.thread = threading.Thread(target=self._run, name="media-record", daemon=True)
        self.thread.start()

    @property
    def part(self) -> Path:
        return self.work / (self.path.name + ".part")

    def _run(self) -> None:
        av: Any = None
        out: Any = None
        vs: Any = None
        aus: Any = None
        resampler: Any = None
        last: Any = None
        last_slot, a_pts, a_key, early = -1, 0, None, []
        try:
            av = live.need("av")             # the first may wait on its warm (`live.warm`)
            self.ready.set()
            while True:
                job = self.jobs.get()
                if job[0] == "end":
                    break
                if self.error:
                    if job[0] == "v":
                        self.free.put(job[2])
                    continue
                try:
                    if job[0] == "a":
                        if out is None:
                            early.append(job)
                            continue
                        resampler, a_key, a_pts = self._sound(av, out, aus, resampler, a_key,
                                                              a_pts, job[1], job[2])
                        continue
                    _, slot, buf = job
                    try:
                        if out is None:
                            out, vs, aus = self._open(av)
                            for _a, x, rate in early:
                                resampler, a_key, a_pts = self._sound(
                                    av, out, aus, resampler, a_key, a_pts, x, rate)
                            early = []
                        w, h = self.preset.size
                        frame = av.VideoFrame.from_ndarray(buf.reshape(h * 3 // 2, w),
                                                           format="nv12")
                    finally:
                        self.free.put(buf)
                    frame.colorspace, frame.color_range = BT709, LIMITED
                    gap = slot - last_slot - 1
                    if last is not None and 0 < gap <= MAX_FILL_S * self.preset.fps:
                        for k in range(last_slot + 1, slot):
                            last.pts = k
                            self._mux(out, vs.encode(last))
                            self.frames += 1
                            self.filled += 1
                    frame.pts = slot
                    self._mux(out, vs.encode(frame))
                    self.frames += 1
                    last, last_slot = frame, slot
                except Exception as e:  # noqa: BLE001 — the file stops; said by the recorder
                    self.error = live._said(e)
            if out is not None and not self.error:
                self._mux(out, vs.encode())
                if aus is not None:
                    if resampler is not None:
                        self._sound_frames(out, aus, resampler.resample(None), a_pts)
                    self._mux(out, aus.encode())
        except Exception as e:  # noqa: BLE001 — said by the recorder
            self.error = self.error or live._said(e)
        finally:
            self.ready.set()
            if out is not None:
                try:
                    out.close()
                except Exception as e:  # noqa: BLE001
                    self.error = self.error or live._said(e)
            self._finish(out is not None)

    def _finish(self, opened: bool) -> None:
        if opened and self.frames:
            whole = self.work / self.path.name
            try:
                self.part.replace(whole)
            except OSError as e:
                self.error = self.error or f"could not name the file: {e}"
            else:
                self.saved = whole
                if whole != self.path:
                    self._deliver(whole)
        elif opened:
            live._quiet(self.part.unlink)
        self.done = True

    def _deliver(self, whole: Path) -> None:
        """The whole file from `work` into `path`'s folder: a rename on one
        volume, else a copy under ``.part`` named once complete, so the
        folder never holds a half file under the file's name."""
        dest = self.path
        tmp = dest.with_name(dest.name + ".part")
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                whole.replace(dest)
            except OSError:
                shutil.copyfile(whole, tmp)
                tmp.replace(dest)
                live._quiet(whole.unlink)
        except OSError as e:
            live._quiet(tmp.unlink)
            self.kept = f"could not reach {dest.parent}: {e}"
            return
        self.saved = dest

    def _open(self, av):
        p = self.preset
        name, why = "", []
        for c in self.codecs:
            try:
                _open_codec(av, c, p)
            except Exception as e:  # noqa: BLE001 — the next encoder is tried
                why.append(f"{c}: {live._said(e)}")
                continue
            name = c
            break
        if not name:
            raise RuntimeError("no H.264 encoder opened (" + "; ".join(why) + ")")
        self.codec = name
        self.work.mkdir(parents=True, exist_ok=True)
        out = av.open(str(self.part), "w", format="mp4")   # DEBT: record-plain-mp4
        vs = out.add_stream(name, rate=p.fps)
        vs.width, vs.height = p.size
        vs.pix_fmt = "nv12"
        vs.bit_rate = p.bitrate
        vs.time_base = Fraction(1, p.fps)
        cc = vs.codec_context
        cc.gop_size = p.fps                    # a key frame every second: cuts and seeks land
        cc.options = dict(CODEC_OPTIONS.get(name, {}))
        cc.colorspace = cc.color_primaries = cc.color_trc = BT709
        cc.color_range = LIMITED
        aus = None
        if self.sound:
            aus = out.add_stream("aac", rate=AUDIO_RATE, layout="stereo")
            aus.bit_rate = AUDIO_BITRATE
        return out, vs, aus

    def _sound(self, av, out, aus, resampler, key, pts, x: np.ndarray, rate: float):
        """Samples `x` (n × channels, at `rate`) into the file as 48 kHz
        stereo; the resampler is made again when the input's shape changes."""
        if aus is None or x is None or len(x) == 0:
            return resampler, key, pts
        x = np.asarray(x, np.float32)
        if x.ndim == 1:
            x = x[:, None]
        x = x[:, :2]                    # DEBT: record-first-two-channels
        layout = "mono" if x.shape[1] == 1 else "stereo"
        if resampler is None or key != (layout, int(rate)):
            if resampler is not None:
                pts = self._sound_frames(out, aus, resampler.resample(None), pts)
            resampler = av.AudioResampler(format="fltp", layout="stereo", rate=AUDIO_RATE)
            key = (layout, int(rate))
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(x).reshape(1, -1),
                                           format="flt", layout=layout)
        frame.sample_rate = int(rate)
        return resampler, key, self._sound_frames(out, aus, resampler.resample(frame), pts)

    def _sound_frames(self, out, aus, frames, pts: int) -> int:
        for f in frames or ():
            f.pts = pts
            f.time_base = Fraction(1, AUDIO_RATE)
            pts += f.samples
            self._mux(out, aus.encode(f))
        return pts

    @staticmethod
    def _mux(out, packets) -> None:
        for p in packets:
            out.mux(p)


# --------------------------------------------------------------------------
# the recorder


class Recorder:
    """Output 1's picture to a file (see the module docstring). The panel
    and ``record.on`` ask (`ask`); the frame carries it out (`take`,
    `publish`, `hear`). `preset` and `audio` are this Mac's choice, kept in
    the store's ``record`` namespace (`choose`); a change applies to the next
    recording. A file is made in `work` (`folder` with none) and moved to
    `folder` once whole; with no `folder` it stays in `work`. `say` is told
    each file saved or failed, once."""

    kind = "record"

    def __init__(self, ctx=None, folder: str | Path | None = None, home=None,
                 make_tap=None, clock=time.perf_counter, codecs=VIDEO_CODECS, say=None,
                 work: str | Path | None = None):
        self.ctx, self.home, self.clock, self.codecs, self.say = ctx, home, clock, codecs, say
        self.folder = Path(folder).expanduser() if folder is not None else None
        self.work = Path(work).expanduser() if work is not None else self.folder
        self.tap = make_tap(ctx) if make_tap is not None and ctx is not None else None
        here = load_here(home)
        self.preset: Preset = preset_of(here.get("preset", DEFAULT_PRESET))
        self.audio: str = here.get("audio", NO_SOUND)
        self.asked: bool | None = None
        self.on = False
        self.status = "idle"
        self.readback_ms = 0.0
        self.dropped = 0
        self.src_size: tuple[int, int] | None = None
        self.last = ""              # what the last recording came to
        self.finished = 0           # files finished, saved or failed (`_reap`)
        self.starts = 0             # starts tried, begun or failed (`_start`)
        self.done: collections.deque[str] = collections.deque(maxlen=DONE_KEPT)  # files finished, by name
        self.notes: list | None = None
        self._rate = _Rate(clock)
        self._pass: Nv12Pass | None = None
        self._pace: Pace | None = None
        self._writer: _Writer | None = None
        self._free: queue.Queue | None = None
        self._pending: tuple[int, int] | None = None     # (buffer, slot) read last time
        self._rec: Preset | None = None                  # the preset being recorded
        self._capture: _DeviceCapture | None = None
        self._heard: float | None = None
        self._started = 0.0
        self._finishing: list[_Writer] = []

    # ---- the asking side (the panel, record.on)

    @property
    def name(self) -> str:
        return (self._rec or self.preset).key

    @property
    def file(self) -> str:
        """The name of the file being recorded, "" while idle."""
        w = self._writer
        return w.path.name if w is not None else ""

    @property
    def fps(self) -> float:
        return self._rate.fps

    @property
    def recording(self) -> bool:
        """Recording, or asked to start (and not asked to stop)."""
        return self.asked if self.asked is not None else self.on

    def ask(self, on: bool) -> None:
        """Start or stop at the next frame."""
        self.asked = bool(on)

    def choose(self, preset: str | None = None, audio: str | None = None) -> None:
        """This Mac's preset and sound, for the next recording; written to
        its file on the pool."""
        if preset is not None:
            self.preset = preset_of(preset)
        if audio is not None:
            self.audio = audio
        if self.home is not None:
            pool.submit(save_here, self.home, {"preset": self.preset.key, "audio": self.audio})

    def elapsed(self) -> float:
        return self.clock() - self._started if self.on else 0.0

    def note(self, src: tuple[int, int] | None = None) -> str:
        """What the preset keeps of a frame of `src` (the last recorded
        frame's by default): ``crop 608×1080 → 1080×1920, 1.8× up``."""
        src = src or self.src_size
        if not src or min(src) <= 0:
            return ""
        p = self._rec or self.preset
        _x, _y, w, h = cover(src, p.size)
        k = p.size[1] / h
        if abs(k - 1.0) < 0.01:
            scale = "1:1"
        else:
            scale = f"{k:.1f}× up" if k > 1 else f"{1 / k:.1f}× down"
        if (round(w), round(h)) == tuple(src):
            return f"{src[0]}×{src[1]} → {p.size[0]}×{p.size[1]}, {scale}"
        return f"crop {round(w)}×{round(h)} → {p.size[0]}×{p.size[1]}, {scale}"

    def line(self) -> str:
        """The panel's line: what it records now, else what it last made."""
        if not self.on:
            return self.last
        w = self._writer
        if w is not None and w.error:
            return f"error: {w.error}"
        parts = [f"REC {self.name} {stamp(self.elapsed())}", f"{self.fps:.0f} fps"]
        if w is not None and w.codec:
            parts.append(w.codec)
        if self.dropped:
            parts.append(f"{self.dropped} dropped")
        if w is not None and w.filled:
            parts.append(f"{w.filled} filled")
        cap = self._capture
        if cap is not None and cap.error:
            parts.append(f"no sound: {cap.error}")
        return " · ".join(parts)

    # ---- the frame (render context current)

    def take(self, ctx=None) -> bool:
        """Carry out an ask: start or stop. True when there was one."""
        want, self.asked = self.asked, None
        self._reap()
        if want is None or want == self.on:
            return want is not None
        if want:
            self._start(ctx or self.ctx)
        else:
            self._stop()
        return True

    def _start(self, ctx) -> None:
        self.starts += 1
        p = self._rec = self.preset
        into = self.folder or self.work
        try:
            if into is None:
                raise ValueError("no folder to record into")
            self._pass = Nv12Pass(ctx, p.size)
        except Exception as e:  # noqa: BLE001 — a recording must not take the frame down
            self._said(f"could not start: {live._said(e)}")
            self._rec = None
            return
        stamp_ = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
        path = into / f"hyperspace-{p.key}-{stamp_}.mp4"
        self._free = queue.Queue()
        for _ in range(POOL):
            self._free.put(np.empty(self._pass.bytes, np.uint8))
        sound = bool(self.audio)
        self._writer = _Writer(path, p, sound, self._free, self.codecs, self.work)
        self._pace, self._pending, self._heard = Pace(p.fps), None, None
        self._rate = _Rate(self.clock)
        self.dropped, self.src_size = 0, None
        self._started = self.clock()
        if self.audio.startswith(DEVICE):
            cap = self._capture = _DeviceCapture(self.audio[len(DEVICE):])
            pool.submit(cap.open)
        self.on, self.status = True, "recording"

    def _stop(self) -> None:
        pas, w = self._pass, self._writer
        if pas is not None and w is not None and self._pending is not None:
            try:
                self._hand(*self._pending)          # the last frame read
            except Exception as e:  # noqa: BLE001
                self._said(f"the last frame: {live._said(e)}")
        self._pending = None
        if pas is not None:
            pas.release()
        cap, self._capture = self._capture, None
        if cap is not None:
            cap.close()
        if w is not None:
            w.jobs.put(("end",))
            self._finishing.append(w)
            self.last = f"finishing {w.path.name}…"
        self._pass = self._writer = None
        self.on, self.status = False, "idle"
        self._rec = None

    def _reap(self) -> None:
        """Say what each finished file came to, once."""
        for w in [w for w in self._finishing if w.done]:
            self._finishing.remove(w)
            self.finished += 1
            self.done.append(w.path.name)
            if w.error:
                self._said(f"{w.path.name}: {w.error}")
            elif not w.frames:
                self.last = "nothing recorded"
            else:
                secs = w.frames / w.preset.fps
                self.last = f"saved {w.saved} ({stamp(secs)})"
                if w.kept:
                    self.last += f" — {w.kept}"
                    self._note(f"{w.path.name} is in {w.work}: {w.kept}")
                say = self.say
                if say is not None:
                    live._quiet(lambda w=w, say=say: say(f"recording saved: {w.path.name}"))

    def _said(self, why: str) -> None:
        self.last = self.status = f"error: {why}"
        self._note(why)

    def _note(self, why: str) -> None:
        note = f"record: {why}"
        print(note, file=sys.stderr)
        if self.notes is not None:
            self.notes.append(note)

    def publish(self, tex, t: float) -> None:
        """Output 1's picture for this frame (see the module docstring)."""
        if not self.on or tex is None or self._pass is None or self._pace is None:
            return
        w = self._writer
        if w is not None and w.error:
            return
        if not self._ready():
            return
        slot = self._pace.slot(self.clock())
        if slot is None:
            return
        t0 = time.perf_counter()
        self.src_size = (int(tex.size[0]), int(tex.size[1]))
        self._pass.draw(tex)
        k = self._pass.read()
        if self._pending is not None:
            self._hand(*self._pending)
        self._pending = (k, slot)
        self._rate.tick()
        ms = (time.perf_counter() - t0) * 1000.0
        self.readback_ms = ms if self.readback_ms == 0.0 else self.readback_ms * 0.9 + ms * 0.1

    def _ready(self) -> bool:
        """Is the writer's encoder in? Until it is the recording is `STARTING`,
        taking no frame and no sound; the clip, its clock and its pace start
        the frame it is (the encoder's first import can wait on its warm)."""
        w = self._writer
        if w is None:
            return False
        if not w.ready.is_set():
            self.status = STARTING
            return False
        if self.status == STARTING:
            self._pace, self._heard = Pace(w.preset.fps), None
            self._started, self.status = self.clock(), "recording"
            if self._capture is not None:
                self._capture.drain()        # the sound heard while it loaded: the clip starts now
        return True

    def _hand(self, k: int, slot: int) -> None:
        """Pixel-pack buffer `k` (read at an earlier frame) to the writer, in a
        pooled buffer; dropped when none is free."""
        free, w, pas = self._free, self._writer, self._pass
        if free is None or w is None or pas is None:
            return
        try:
            buf = free.get_nowait()
        except queue.Empty:
            self.dropped += 1
            return
        pas.pbo[k].read_into(buf)
        w.jobs.put(("v", slot, buf))

    def hear(self, engine) -> None:
        """This frame's samples of the chosen sound, to the writer; once a
        frame, after the engine's `step`. An absent source is silence for
        the time since the last frame."""
        w = self._writer
        if not self.on or w is None or not w.sound:
            return
        if not self._ready():
            if self._capture is not None:
                self._capture.drain()        # what it heard before the clip starts is no part of it
            return
        now = self.clock()
        dt = 0.0 if self._heard is None else now - self._heard
        self._heard = now
        got = None
        if self._capture is not None:
            got = self._capture.drain()
        elif self.audio.startswith(ENGINE) and engine is not None:
            src = self.audio[len(ENGINE):]
            block = getattr(engine, "blocks", {}).get(src)
            if block is not None:
                got = (block, float(getattr(engine, "rates", {}).get(src, AUDIO_RATE)))
        if got is None:
            n = round(dt * AUDIO_RATE)
            if n > 0:
                w.jobs.put(("a", np.zeros((n, 1), np.float32), float(AUDIO_RATE)))
            return
        block, rate = got
        if len(block):
            w.jobs.put(("a", np.array(block, np.float32), rate))

    def fail(self, why: str) -> None:
        """The renderer could not give this frame's picture."""
        self._said(why)

    def close(self) -> None:
        """The app's exit: stop, wait for the file to be finished, free the tap."""
        if self.on:
            try:
                self._stop()
            except Exception as e:  # noqa: BLE001
                self._said(live._said(e))
        for w in self._finishing:
            w.thread.join(pool.left(JOIN_S))
        self._reap()
        if self.tap is not None:
            live._quiet(self.tap.release)
            self.tap = None


# --------------------------------------------------------------------------
# this Mac's choice


def load_here(home) -> dict:
    """{"preset": key, "audio": choice} as this Mac last chose (the store's
    ``record`` namespace); {} with none."""
    if home is None:
        return {}
    raw = machinestore.read(home, machinestore.RECORD)
    return {k: v for k, v in raw.items() if k in CHOICE_KEYS and isinstance(v, str)}


def save_here(home, chosen: dict) -> None:
    """`chosen` into this Mac's store, beside the ``record`` namespace's folder."""
    machinestore.write(home, machinestore.RECORD,
                       {k: v for k, v in chosen.items() if k in CHOICE_KEYS})


# --------------------------------------------------------------------------
# record.on


RECORD_ON = "record.on"
RECORD_TIP = ("Record output 1 to a video file, Reel 9:16 or HD 16:9 at 60 fps, with the "
              "chosen sound, into record.folder in machine.json (the library's recordings with none). "
              "Not kept in any patch.")


def register(reg, rec: Recorder) -> list[str]:
    """`record.on` over `rec`: the meta controller's, group `output`, never
    persisted and not modulatable, so a key or a desk can learn it."""
    reg.toggle(RECORD_ON, "Record", lambda: rec.recording, lambda v: rec.ask(bool(v)),
               tip=RECORD_TIP, group="output", persist=False, modulatable=False)
    return [RECORD_ON]
