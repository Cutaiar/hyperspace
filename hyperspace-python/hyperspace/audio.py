"""Audio sources — live capture and file playback — and the analyzers that
listen to them.

AUDIO picks one source at a time, mirroring the reference's single
attach() hub, published as the ``audio`` source (`AUDIO_SOURCE`) that an
analyzer device may listen to like any other. Transport
semantics are the reference's (ENGINEERING.md, transport section):
position is ``_offset + _played``, where ``_played`` counts the frames
the output callback has handed PortAudio — not the frame loop's dt;
pause freezes position and keeps the same stream open, emitting silence
so the analyzers keep stepping and the bands decay on their own time
constants; restart is return-to-zero
preserving transport state; playback loops.

Callback discipline: stream callbacks only
copy samples into a ring buffer. The FFTs and the analyzers run on the frame loop.

The third source, ``mix``: the media mixer's output — the
channels' video sound, summed — pushed by the mixer's own callback into
this engine's ring as mono at 48 kHz (`media.mixer.Mixer.listen`). The
engine opens no stream for it (no input device is grabbed) and keeps no
position: the transport is the video sound's one clock, and the ring is
read once a frame as the mic's is. Until the mixer's
stream is open (the first channel whose sound is on) the mix is
silence, and so it is once the mixer has not pushed for `MIX_IDLE_FRAMES`
frames (a stream failed, stopped, or stalled with `active` still true) —
a count of frame-loop steps, read nowhere else. The file transport below (`_played`) is a second time base, which
video sound must not have; `mix` shares nothing with it.
"""

from __future__ import annotations

import threading
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf

from .analysis import FFT_SIZE, Analyser, to_db
from .analyzer import Analyzer
from .analyzer_pool import STATE, Pool
from .bands import CEIL

MIX_IDLE_FRAMES = 6    # frames with no push from the mixer before the mix reads silence
_SILENCE = np.zeros(FFT_SIZE)    # the analyser's window of nothing (mix mode, no push)
_QUIET = np.zeros(FFT_SIZE // 2)  # the spectrum (magnitude or power) of nothing

# A source channel whose peak stays under SILENT_DB for SILENT_S is silent:
# its FFT is skipped and the analyzers on it read a spectrum of zeros, which
# an analyzer reads as it reads any signal that far down (u is 0 below U_LO).
SILENT_DB = -100.0
SILENT_S = 1.0
_SILENT_PEAK = 10.0 ** (SILENT_DB / 20)

LOOPBACK_NAMES = ("blackhole", "loopback", "soundflower")
# the source AUDIO picks, whichever of mic, file or mix runs, as one mono
# channel: the mic's `channel`, the file's channels averaged, the mix
AUDIO_SOURCE = "audio"
# the sources the engine runs itself; a source device's role may not be one
INTERNAL_SOURCES = ("mic", "file", "mix", AUDIO_SOURCE)
# the environment as an analyzer's owner: the analyzer devices, whose lanes
# are the shared sources'. Every other owner is a deck's lane layer
# (`routing_sources.LaneLayer`, its router's `lanes`): the key it holds its
# analyzers by, and where their lanes are published
ENV = "environment"


def is_loopback(name: str) -> bool:
    n = name.lower()
    return any(key in n for key in LOOPBACK_NAMES)


def input_devices() -> list[dict]:
    """Input-capable devices: [{index, name, loopback, channels, rate}], in
    device order. `channels` is the device's `max_input_channels`: an
    interface opens all of them on one stream (PortAudio has no channel
    subset). `rate` is the device's own (its default sample rate), 0 when
    PortAudio doesn't say."""
    out = []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            out.append({"index": i, "name": d["name"], "loopback": is_loopback(d["name"]),
                        "channels": int(d["max_input_channels"]),
                        "rate": float(d.get("default_samplerate") or 0.0)})
    return out


def default_input() -> str | None:
    """The name of the system's default input device, None when there is none
    (or PortAudio can't say)."""
    try:
        return str(sd.query_devices(kind="input")["name"])
    except Exception:  # noqa: BLE001 — no default input is an answer, not a failure
        return None


def find_input(name: str) -> dict | None:
    """The first input device whose name holds `name` (case folded), as
    `input_devices` lists it; None when no such device is plugged in."""
    key = name.lower()
    return next((d for d in input_devices() if key in d["name"].lower()), None)


def channel_names(source: str, channels: int) -> list[str]:
    """A source's channels as a tap names them: ``<source>:1`` … ``<source>:<C>``."""
    return [f"{source}:{k + 1}" for k in range(channels)]


def preselect(devices: list[dict]) -> int:
    """The reference's heuristic, as a position in `devices`: the first
    loopback driver wins, else the first device (0 on an empty list). The
    one implementation: `AudioEngine.device_sel` reads it, and the panel's
    combo reads `device_sel`."""
    return next((k for k, d in enumerate(devices) if d["loopback"]), 0)


class Bus:
    """One source's samples, callback → frame loop: a single-producer
    single-consumer ring of `channels` columns at `rate`. A capture
    callback pushes its block whole (`frames × channels`); the frame loop
    drains everything pushed since its last drain, once a frame, times
    `gain` (an input's, `inputs.Input.gain`): whatever reads the source
    reads it after the gain, and the callback only copies."""

    def __init__(self, channels: int = 1, rate: float = 48_000.0, seconds: float = 2.0):
        self.channels = max(1, int(channels))
        self.rate = float(rate)
        self.gain = 1.0
        self.cap = max(1, int(self.rate * seconds))
        self.buf = np.zeros((self.cap, self.channels))
        self.w = 0
        self.avail = 0
        self.lock = threading.Lock()

    def push(self, x: np.ndarray) -> None:
        """Copy `x` into the ring's own buffer, under the lock: no reference
        to `x` is kept, so a caller may reuse it at once (the mixer's
        `_mono`). A 1-D `x` is one channel's samples, or every channel's
        alike."""
        x = np.asarray(x)
        if x.ndim == 1:
            x = x[:, None]
        n = len(x)
        if n > self.cap:
            x, n = x[-self.cap:], self.cap
        with self.lock:
            i = self.w % self.cap
            first = min(n, self.cap - i)
            self.buf[i : i + first] = x[:first]
            if n > first:
                self.buf[: n - first] = x[first:]
            self.w += n
            self.avail = min(self.avail + n, self.cap)

    def drain(self) -> np.ndarray:
        """Everything pushed since the last drain, oldest first, `n × channels`
        (at most the ring's capacity: an older overrun is lost)."""
        with self.lock:
            n = self.avail
            self.avail = 0
            if n == 0:
                return np.empty((0, self.channels))
            i = (self.w - n) % self.cap
            first = min(n, self.cap - i)
            out = np.concatenate([self.buf[i : i + first], self.buf[: n - first]])
        gain = self.__dict__.get("gain", 1.0)
        return out if gain == 1.0 else out * gain


# what an analyzer id may not be: the words of the controls a desk reaches the
# analyzer it controls by, under `band.` (`params.CTL_WORDS`)
RESERVED_IDS = frozenset(("sel", "select", "add", "remove", "reset", "preset", "reload", "ctl"))
ID_FORBIDDEN = ".@: "


def id_refusal(ident: str) -> str | None:
    """Why `ident` cannot name an analyzer device, or None. It is the
    second segment of ``band.<id>.*`` and the qualifier of ``lane@<id>``,
    so no ``.``, ``@``, ``:`` or space; never purely decimal (a decimal
    segment after an id is a band's number, ``band.kick.2.atk``); never one
    of the words of the desk's controls (`RESERVED_IDS`)."""
    if not ident:
        return "an analyzer needs an id"
    if any(c in ident for c in ID_FORBIDDEN):
        return f"{ident!r}: an analyzer id holds no '.', '@', ':' or space"
    if ident.isdecimal():
        return f"{ident!r}: an analyzer id is never only digits"
    if ident in RESERVED_IDS:
        return f"{ident!r} is a word the desk's analyzer controls use"
    return None


def parse_taps(raw) -> list[tuple[int, float]]:
    """An entry's `taps` as [(channel, gain)]: each a channel number
    (1-based, gain 1) or a ``[channel, gain]`` pair; none, channel 1. A
    channel below 1 is a ValueError, a gain that is not a number a TypeError."""
    if raw is None:
        return [(1, 1.0)]
    if not isinstance(raw, list | tuple):
        raw = [raw]
    out: list[tuple[int, float]] = []
    for t in raw:
        ch, gain = (t[0], t[1]) if isinstance(t, list | tuple) and len(t) == 2 else (t, 1.0)
        if isinstance(ch, bool) or not isinstance(ch, int) or ch < 1:
            raise ValueError(f"a tap's channel is a number from 1, not {ch!r}")
        if isinstance(gain, bool) or not isinstance(gain, int | float):
            raise TypeError(f"a tap's gain is a number, not {gain!r}")
        out.append((int(ch), float(gain)))
    return out or [(1, 1.0)]


class Listener:
    """One analyzer's analysis, run by the engine: the source it
    listens to (a bus name), its taps on that source's channels — each
    ``(channel, gain)``, summed to mono; gain 0 mutes — and its own
    Analyser and Analyzer. `owner` is whose it is (`ENV`, or a deck's lane
    layer). `live` says whether its source was there this
    frame; while it is not, its lanes are not live and its routes rest.
    An environment's Listener outlives its device's absence (`listed`
    False): its layout and knobs wait for it to come back. `cold`: a deck's
    new one whose trackers have not yet been warmed from a running twin
    (`AudioEngine._warm_start`)."""

    # the band preset a node's patch says it is on (``band.<id>.patch``,
    # `params.declare_analyzer_node`); a device's is `control.Control.current`
    patch = ""

    def __init__(self, ident: str, source: str, taps, name: str = "",
                 rate: float = 48_000.0, owner=ENV):
        self.id = ident
        self.source = source
        self.taps = list(taps)
        self.name = name
        self.owner = owner
        self.an = Analyser(rate)
        self.chain = Analyzer(self.an)
        self.chain.show_history = False
        self.live = False
        self.listed = True
        self.cold = owner != ENV

    @property
    def label(self) -> str:
        """What a person reads: its name, else its id."""
        return self.name or self.id

    def _rate(self, rate: float) -> None:
        """Run at the source's rate: fresh trackers, the settings kept."""
        if rate == self.an.sample_rate:
            return
        old = self.chain
        self.an = Analyser(rate)
        self.chain = Analyzer(self.an, old.params, layout=old.layout())
        self.chain.gain, self.chain.dyn, self.chain.trim = old.gain, old.dyn, old.trim
        self.chain.show_history = old.show_history

    def audible(self, channels: int) -> list[tuple[int, float]]:
        """The taps that reach a source of `channels`: gain 0 mutes a tap,
        and a tap past the source's channels is silent."""
        return [(ch, g) for ch, g in self.taps if ch <= channels and g != 0.0]

    def mono(self, block: np.ndarray) -> np.ndarray:
        """The taps of `block` (`n × channels`) as one signal; a tap past the
        source's channels is silent."""
        out = np.zeros(len(block))
        for ch, gain in self.audible(block.shape[1]):
            out += gain * block[:, ch - 1]
        return out


def _boost(lst: Listener, channels: int) -> float:
    """How much louder than a channel's raw peak `lst` can hear it: its taps'
    gains summed (a mix can add them), and its trims at their loudest
    (the analyzer's and its hottest band's, when they lift)."""
    gain = sum(abs(g) for _ch, g in lst.audible(channels))
    chain = lst.chain
    trim = chain.trim + max((p.trim for p in chain.params), default=0.0)
    return gain * 10.0 ** (max(trim, 0.0) / 20.0)


class Channel:
    """One source channel as the analyzer devices hear it: its window of
    samples (an Analyser) and how long it has been silent. The engine keeps
    one for each channel a listed analyzer taps, and transforms it at most
    once a frame however many analyzers tap it."""

    def __init__(self, rate: float):
        self.an = Analyser(rate)
        self.quiet = 0.0             # seconds its peak has stayed under SILENT_DB
        self.mag: np.ndarray | None = None     # this frame's smoothed magnitude
        self.spec: np.ndarray | None = None    # this frame's complex spectrum

    @property
    def silent(self) -> bool:
        return self.quiet >= SILENT_S

    def hear(self, column: np.ndarray, peak: float, dt: float) -> None:
        """This frame's samples of the channel (none, some frames) and their peak."""
        self.mag = self.spec = None
        if len(column):
            self.an.feed(column)
            self.quiet = self.quiet + dt if peak < _SILENT_PEAK else 0.0
            if self.silent:
                self.an.rest()

    def magnitude(self) -> np.ndarray:
        """The channel's smoothed magnitude (zeros while silent), from the
        one transform a frame `transform` keeps."""
        if self.mag is None:
            spec = self.transform()
            self.mag = _QUIET if spec is None else self.an.smooth(np.abs(spec))
        return self.mag

    def transform(self) -> np.ndarray | None:
        """The channel's complex spectrum, None while silent."""
        if self.spec is None and not self.silent:
            self.spec = self.an.transform()
        return self.spec


class AudioEngine:
    """The environment's audio: its source buses, and the analyzers that
    listen to them, each held by its owner.

    `buses` holds every source the environment has this frame, by name: each
    of this Mac's inputs (`inputs.Inputs`, under its name, all its
    channels) and an `audio-in` device's (its role; both `attach_bus`), and the
    internal ones while they run — ``mic`` (the selected input device),
    ``file`` (the track, one column per channel of the file) and ``mix``
    (the media mix, mono). Each is drained once a frame in `step` into
    `blocks`, so whatever reads a source reads this frame's samples, and a
    bus nobody reads never fills.

    AUDIO runs one internal source at a time (`mode`: mic, file or mix),
    published each frame as the ``audio`` source, mono: the mic's
    `channel`, the file's channels averaged, the mix as it comes.

    An analyzer's owner is the environment (`ENV`: the analyzer devices,
    `analyzers`, whose lanes are the shared sources') or a deck (its lane
    layer, `routing_sources.LaneLayer`: that deck's analyzers, in `owned`,
    whose lanes are that deck's alone). An id is unique within its owner
    only: two decks may each hold ``bass``, each with its own settings and
    trackers, and a deck's ``lane@bass`` shadows the environment's for that
    deck. Every owner's analyzers run in one pooled step, each tapped
    channel transformed once a frame however many owners tap it. The
    analyzer a desk controls is the on-air deck's with the lowest id, else
    the environment's (`controls`); `on_air` says which deck is on air."""

    MIX_RATE = 48_000.0    # media.video.AUDIO_RATE — not imported: the audio stack stays below media

    def __init__(self, sample_rate: float = 48_000.0):
        self.sr = sample_rate               # the capture rate; a file runs at its own (`rate`)
        self._rate = sample_rate            # the running source's rate
        self.on = False
        self.mode: str | None = None     # "mic" | "file" | "mix"
        self.label = ""
        self.error = ""
        self._devices: list[dict] | None = None   # see `devices`
        self._device_sel: int | None = None
        self.buses: dict[str, Bus] = {}          # source name → its bus
        self.blocks: dict[str, np.ndarray] = {}   # this frame's samples, by source
        self.channel = 0                          # the mic's channel the audio source is
        self._bus = Bus(1, sample_rate)           # the running internal source's bus
        self.analyzers: dict[str, Listener] = {}  # the environment's (analyzer devices'), by id
        self.owned: dict = {}                     # a deck's lane layer → its analyzers, by id
        self.on_air = None                        # () → the on-air deck's owner (`MetaController`)
        self.channels: dict[tuple[str, int], Channel] = {}   # (source, channel) → its window
        self.pool = Pool()                        # every analyzer's bands, stepped as one
        self.on_analyzers = None                  # rebuilds their params; set by build_meta
        self.inputs = None                        # this Mac's inputs (`inputs.Inputs`); the host's
        self._stream: sd.InputStream | sd.OutputStream | None = None
        # transport (file mode)
        self.track: np.ndarray | None = None   # mono, at the file's own rate (_track_sr)
        self._track_sr = sample_rate
        self.playing = False
        self._offset = 0            # frames into the track at last start
        self._played = 0            # frames emitted since last start (callback-owned)
        self._mixer = None          # mix mode: the media mixer pushing into the ring
        self._mix_idle = 0          # mix mode: frames since the mixer last pushed

    # ---- the input devices `audio.device` chooses from ----

    @property
    def devices(self) -> list[dict]:
        """Read once, on first use (the panel's combo, a key row toggling the
        mic) — not at construction, so a headless engine never scans the
        hardware. `rescan()` reads it again for a device plugged in later."""
        if self._devices is None:
            try:
                self._devices = input_devices()
            except Exception as e:  # noqa: BLE001 — a failed scan is not fatal
                self._devices, self.error = [], f"audio devices: {e}"
        return self._devices

    def rescan(self) -> list[dict]:
        """Read the device list again (the audio page's rescan button, and
        app.main once at startup). One scan: a list never read is not read
        first. The selection follows the device by name where it can, else
        the heuristic picks afresh; a running capture is left alone; a
        failed earlier scan's error clears when this one succeeds."""
        old = self._devices or []
        sel = self._device_sel
        name = old[sel]["name"] if sel is not None and 0 <= sel < len(old) else None
        self._devices = None
        if self.error.startswith("audio devices:"):
            self.error = ""
        new = self.devices
        self._device_sel = (next((k for k, d in enumerate(new) if d["name"] == name), None)
                            if name is not None else None)
        return new

    @property
    def device_sel(self) -> int:
        """Position in `devices`; `preselect` picks a loopback driver first."""
        if self._device_sel is None:
            self._device_sel = preselect(self.devices)
        return self._device_sel

    @device_sel.setter
    def device_sel(self, k: int) -> None:
        self._device_sel = int(k)

    @property
    def device_channels(self) -> int:
        """How many input channels the selected device has (1 with none)."""
        devs = self.devices
        sel = self.device_sel
        if not devs or not 0 <= sel < len(devs):
            return 1
        return max(1, int(devs[sel].get("channels", 1)))

    # ---- the environment's source buses ----

    def attach_bus(self, name: str, bus: Bus) -> None:
        """An input's bus (`inputs.Inputs`) under its name, or a source
        device's (`devices.AudioInDevice`) under its role. The internal names
        (mic, file, mix, audio) are the engine's own."""
        if name in INTERNAL_SOURCES:
            raise ValueError(f"{name!r} is an internal source's name")
        self.buses[name] = bus

    def detach_bus(self, name: str, bus: Bus | None = None) -> None:
        """Drop a source device's bus (closed, or gone); with `bus`, only
        while that bus is still the one listed."""
        if bus is None or self.buses.get(name) is bus:
            self.buses.pop(name, None)
            self.blocks.pop(name, None)

    # ---- the analyzers, by owner ----

    def held(self, owner=ENV) -> dict[str, Listener]:
        """`owner`'s analyzers by id, listed or not (the environment's wait
        unlisted); an owner holding none, an empty dict."""
        if owner == ENV:
            return self.analyzers
        return self.__dict__.setdefault("owned", {}).get(owner, {})

    def add_analyzer(self, ident: str, source: str, taps=None, name: str = "",
                     owner=ENV) -> Listener:
        """List the analyzer `ident` of `owner` on `source`: the
        environment's (`devices.AnalyzerDevice` opening; one listed before
        keeps its layout and knobs), or a deck's (its lane layer;
        `deck.Deck.add_analyzer`), which updates in place when it holds
        `ident` already. A deck's new one starts from the trackers of a
        running analyzer with its source and taps, any owner's, at its
        first step (`_warm_start`); its settings are its own."""
        why = id_refusal(ident)
        if why is not None:
            raise ValueError(why)
        taps = parse_taps(taps)
        if owner == ENV:
            mine = self.analyzers
        else:
            mine = self.__dict__.setdefault("owned", {}).setdefault(owner, {})
        lst = mine.get(ident)
        if lst is None:
            lst = mine[ident] = Listener(ident, source, taps, name, self.sr, owner)
        else:
            lst.source, lst.taps, lst.name, lst.listed = source, taps, name, True
        self.analyzers_changed()
        return lst

    def drop_analyzer(self, ident: str, owner=ENV) -> None:
        """Unlist `ident` of `owner`. The environment's (its device closed)
        stops its lanes and keeps its settings for its return. A deck's (its
        node gone, its patch unloaded) is forgotten, its settings being the
        patch's, and its lanes leave the deck's layer at once, so a shared
        lane of that id reads through again."""
        if owner == ENV:
            lst = self.analyzers.get(ident)
            if lst is not None and lst.listed:
                lst.listed = lst.live = False
                self.analyzers_changed()
            return
        owned = self.__dict__.setdefault("owned", {})
        mine = owned.get(owner, {})
        if mine.pop(ident, None) is None:
            return
        if not mine:
            owned.pop(owner, None)
        self._unpublish(owner, f"lane@{ident}")
        self.analyzers_changed()

    def drop_owner(self, owner) -> None:
        """Every analyzer a deck holds dropped at once (its patch unloaded)."""
        mine = self.__dict__.setdefault("owned", {}).pop(owner, None)
        if not mine:
            return
        for ident in mine:
            self._unpublish(owner, f"lane@{ident}")
        self.analyzers_changed()

    def listed(self, owner=ENV) -> list[Listener]:
        """`owner`'s analyzers in the order listed: by default the
        environment's (the analyzer devices)."""
        return [lst for lst in self.held(owner).values() if lst.listed]

    def every(self) -> list[Listener]:
        """Every owner's listed analyzers: the environment's, then each deck's."""
        out = self.listed()
        for mine in self.__dict__.get("owned", {}).values():
            out += [lst for lst in mine.values() if lst.listed]
        return out

    def analyzer(self, ident: str, owner=ENV) -> Listener | None:
        lst = self.held(owner).get(ident)
        return lst if lst is not None and lst.listed else None

    def controls(self) -> Listener | None:
        """The analyzer a desk's analyzer controls and the renderer's levels
        reach (`params` ``band.ctl.*``, ``band.sel.*``; `u_levels`): the
        on-air deck's listed one with the lowest id (`on_air`), else the
        environment's with the lowest id; None with none."""
        on_air = self.__dict__.get("on_air")
        owner = on_air() if on_air is not None else None
        listed = (self.listed(owner) if owner is not None else []) or self.listed()
        return min(listed, key=lambda lst: lst.id) if listed else None

    def on_air_moved(self) -> None:
        """The deck on air changed (`deck.MetaController`): rebuild what
        depends on the analyzer the desk controls when that one changed."""
        if self.controls() is not self.__dict__.get("_controlled"):
            self.analyzers_changed()

    def analyzers_changed(self) -> None:
        """The set of analyzers, or one's band layout, changed: rebuild what
        depends on it (their params)."""
        self._controlled = self.controls()
        if self.on_analyzers is not None:
            self.on_analyzers()

    def lanes_of(self, scheme: str, owner=ENV) -> np.ndarray | None:
        """A lane scheme's vector as a route reads it (out / CEIL):
        ``lane@<id>`` `owner`'s analyzer while its source is there; None
        while not live, and for any other scheme."""
        head, at, ident = scheme.partition("@")
        lst = self.analyzer(ident, owner) if head == "lane" and at else None
        return lst.chain.lanes / CEIL if lst is not None and lst.live else None

    def sent(self, ident: str) -> Listener | None:
        """The analyzer a sink row or the bridge sending ``lane@<id>`` reads
        (the meta controller's rows, which belong to no deck): the on-air
        deck's of that id when that deck holds one, live or resting, else
        the environment's; None with neither."""
        on_air = self.__dict__.get("on_air")
        owner = on_air() if on_air is not None else None
        mine = self.analyzer(ident, owner) if owner is not None else None
        return mine if mine is not None else self.analyzer(ident)

    def sent_lanes(self, scheme: str) -> np.ndarray | None:
        """`lanes_of` for what a sink or the bridge sends: ``lane@<id>`` of
        `sent`'s analyzer, None while it rests and for any other scheme."""
        head, at, ident = scheme.partition("@")
        lst = self.sent(ident) if head == "lane" and at else None
        return lst.chain.lanes / CEIL if lst is not None and lst.live else None

    def _own_bus(self, name: str, bus: Bus) -> None:
        """The running internal source's bus, listed under its name."""
        for k in INTERNAL_SOURCES:
            self.buses.pop(k, None)
        self._bus = bus
        self.buses[name] = bus

    # ---- shared teardown ----

    def stop(self) -> None:
        mixer = getattr(self, "_mixer", None)
        if mixer is not None:
            self._mixer = None
            if getattr(mixer, "tap", None) is self._bus:
                mixer.listen(None)
        for k in INTERNAL_SOURCES:
            self.buses.pop(k, None)
            self.blocks.pop(k, None)
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None
        self.on = False
        self.mode = None
        self.playing = False
        self.track = None
        self._track_ch = None
        self._offset = 0
        self._played = 0

    def _attach(self, mode: str, label: str, rate: float, channels: int = 1) -> None:
        """Run `mode` at the source's own rate (the capture rate, or the
        track's); each analyzer on it follows the rate (`Listener._rate`)."""
        self._rate = float(rate)
        self._own_bus(mode, Bus(channels, rate))
        self.mode = mode
        self.label = label
        self.error = ""
        self.on = True

    @property
    def rate(self) -> float:
        """The running source's rate: `sr` for a capture, the track's for a file."""
        return float(self.__dict__.get("_rate", self.sr))

    # ---- mic / loopback ----

    def start_mic(self, device: int | None = None) -> bool:
        """Capture from `device` (a PortAudio index; None, the default
        input), every channel it has on one stream; the ``audio`` source is
        `channel` of them."""
        self.stop()
        try:
            info = sd.query_devices(device) if device is not None else None
            name = info["name"] if info is not None else "default input"
            channels = max(1, int(info["max_input_channels"])) if info is not None else 1
            stream = sd.InputStream(
                device=device, channels=channels, samplerate=self.sr,
                callback=self._on_input,
            )
            stream.start()
        except Exception as e:  # noqa: BLE001 — surface any device failure in the UI
            self.error = f"could not open input: {e}"
            return False
        self._stream = stream
        self._attach("mic", ("System · " if is_loopback(name) else "") + name, self.sr,
                     channels)
        return True

    def _on_input(self, indata, _frames, _t, _status) -> None:
        self._bus.push(indata)

    # ---- the media mix ----

    def start_mix(self, mixer) -> bool:
        """Listen to the media mixer (`media.mixer.Mixer`): its callback
        pushes the summed video sound, mono, into this engine's ring. No
        stream is opened here and no device grabbed; with no channel heard
        (or no push from the mixer for `MIX_IDLE_FRAMES`) the ``audio`` source
        is silence."""
        self.stop()
        if mixer is None or not hasattr(mixer, "listen"):
            self.error = "no media mixer to listen to"
            return False
        self._attach("mix", "video sound (media mix)", self.MIX_RATE)
        self._mixer = mixer
        self._mix_idle = 0
        mixer.listen(self._bus)
        return True

    # ---- file transport ----

    def start_file(self, path: str | Path) -> bool:
        self.stop()
        try:
            data, sr = sf.read(str(path), dtype="float64", always_2d=True)
        except Exception as e:  # noqa: BLE001 — any decode failure reads the same way
            self.error = f"could not decode {Path(path).name}: {e}"
            return False
        self.track = data.mean(axis=1)
        self._track_ch = data                 # the file's own channels, for the ``file`` bus
        self._track_sr = float(sr)
        try:
            stream = sd.OutputStream(
                channels=1, samplerate=self._track_sr, callback=self._on_output
            )
            stream.start()
        except Exception as e:  # noqa: BLE001
            self.error = f"could not open output: {e}"
            self.track = None
            return False
        self._stream = stream
        self._attach("file", Path(path).name[:20], self._track_sr, data.shape[1])
        self._offset = 0
        self._played = 0
        self.playing = True
        return True

    def _on_output(self, outdata, frames, _t, _status) -> None:
        if self.track is None or not self.playing:
            outdata.fill(0.0)
            # silence, so the analyzers' envelopes decay (coast-to-rest)
            self._bus.push(np.zeros(frames))
            return
        n = len(self.track)
        idx = (self._offset + self._played + np.arange(frames)) % n  # loop fold
        outdata[:, 0] = self.track[idx]
        both = self._track_ch
        self._bus.push(self.track[idx] if both is None else both[idx])
        self._played += frames

    # position measured against frames the stream actually played
    def position(self) -> float:
        if self.track is None:
            return 0.0
        n = len(self.track)
        return ((self._offset + (self._played if self.playing else 0)) % n) / self._track_sr

    def duration(self) -> float:
        return 0.0 if self.track is None else len(self.track) / self._track_sr

    def toggle_play(self) -> None:
        if self.track is None:
            return
        if self.playing:
            self._offset = int((self._offset + self._played) % len(self.track))
            self._played = 0
            self.playing = False
        else:
            self.playing = True

    def restart(self) -> None:
        """Return to zero, preserving transport state."""
        if self.track is None:
            return
        self._offset = 0
        self._played = 0

    # ---- per-frame ----

    def step(self, dt: float) -> None:
        """Called once per render frame: drain every source bus into
        `blocks` (and AUDIO's pick into ``audio``), then run every owner's
        listed analyzer whose source is there this frame as one pooled step
        (`analyzer_pool.Pool`)."""
        self.blocks = {name: bus.drain() for name, bus in self.buses.items()}
        self.rates = {name: float(bus.rate) for name, bus in self.buses.items()}
        self._hear_audio()
        members, power, rows, scales = [], [_QUIET], [], []
        shared: dict[tuple[str, int], int] = {}    # a channel's row in `power`
        running = self.every()
        self._hear_channels(dt, running)
        for lst in running:
            block = self.blocks.get(lst.source)
            lst.live = block is not None
            if block is None:
                continue
            lst._rate(self.rates[lst.source])
            if lst.__dict__.get("cold"):
                self._warm_start(lst, running)
            mag, row, scale = self._spectrum(lst, block.shape[1], power, shared)
            if lst.chain.show_history:
                lst.chain._hist_push(to_db(mag), dt)
            members.append(lst.chain)
            rows.append(row)
            scales.append(scale)
        self.pool.step(members, power, rows, scales, dt)

    def _hear_channels(self, dt: float, running: list[Listener] | None = None) -> None:
        """Feed every channel a listed analyzer of any owner (`running`,
        else `every`) taps this frame's samples, once whoever taps it;
        drop the windows of channels no analyzer taps any more. A channel is
        silent by its peak as its loudest listener hears it (`_boost`), so a
        tap's gain and an analyzer's trims never lift a signal the skip
        already dropped."""
        boost: dict[tuple[str, int], float] = {}
        rates: dict[str, float] = {}
        for lst in self.every() if running is None else running:
            block = self.blocks.get(lst.source)
            if block is None:
                continue
            rates[lst.source] = self.rates[lst.source]
            lift = _boost(lst, block.shape[1])
            for ch, _g in lst.audible(block.shape[1]):
                key = (lst.source, ch)
                boost[key] = max(boost.get(key, 0.0), lift)
        peaks: dict[str, np.ndarray] = {}
        for (source, ch), lift in boost.items():
            block = self.blocks[source]
            c = self.channels.get((source, ch))
            if c is None or c.an.sample_rate != rates[source]:
                c = self.channels[(source, ch)] = Channel(rates[source])
            if source not in peaks:
                peaks[source] = (np.abs(block).max(axis=0) if len(block)
                                 else np.zeros(block.shape[1]))
            c.hear(block[:, ch - 1], float(peaks[source][ch - 1]) * lift, dt)
        for key in [k for k in self.channels if k not in boost]:
            del self.channels[key]

    def targets(self) -> list[tuple]:
        """The hot reloader's swap targets beyond the engine: the pool, every
        owner's listener, its analyser, its analyzer and its knobs, and the
        channels' windows."""
        out: list[tuple] = [(self.pool, "analyzer_pool", "Pool")]
        held = [*self.analyzers.values(),
                *(lst for mine in self.__dict__.get("owned", {}).values()
                  for lst in mine.values())]
        for lst in held:
            out += [(lst, "audio", "Listener"), (lst.an, "analysis", "Analyser"),
                    (lst.chain, "analyzer", "Analyzer"),
                    *[(p, "bands", "Params") for p in lst.chain.params]]
        for c in self.channels.values():
            out += [(c, "audio", "Channel"), (c.an, "analysis", "Analyser")]
        inputs = self.__dict__.get("inputs")
        if inputs is not None:
            out += inputs.targets()
        return out

    def _warm_start(self, lst: Listener, running: list[Listener]) -> None:
        """A deck's new analyzer starts from the trackers of a running one
        on its source with its taps, any owner's (the first in `running`):
        each of its bands whose centre, Q and curve a band of that one has
        takes that band's trackers and shaper scratch, and when every band
        matches it takes the warm-up count too, so a patch loading on the
        other deck does not make its lanes jump. Its smoothing of a mix of
        taps comes along; its settings (knobs, trims) stay its own. With no
        such twin it starts fresh."""
        lst.cold = False
        twin = next((o for o in running if o is not lst and not o.__dict__.get("cold")
                     and o.source == lst.source and o.taps == lst.taps
                     and o.chain.warm > 0 and o.an.sample_rate == lst.an.sample_rate), None)
        if twin is None:
            return
        mine, theirs = lst.chain, twin.chain
        free: dict[tuple, list[int]] = {}
        for j, sp in enumerate(theirs.spec):
            free.setdefault((sp.f, sp.q, sp.curve), []).append(j)
        hits = 0
        for i, sp in enumerate(mine.spec):
            js = free.get((sp.f, sp.q, sp.curve))
            if not js:
                continue
            j = js.pop(0)
            hits += 1
            for name in STATE:               # in place: a seated chain's are the pool's views
                getattr(mine, name)[i] = getattr(theirs, name)[j]
            mine.sc[i] = theirs.sc[j]
        if hits == mine.n == theirs.n:
            mine.warm = theirs.warm
        lst.an._smooth = twin.an._smooth.copy()

    def _spectrum(self, lst: Listener, channels: int, power: list, shared: dict) -> tuple:
        """(magnitude, row in `power`, gain²) of what `lst` hears. One tap
        reads its channel's spectrum — one power row for every analyzer on
        that channel (`shared`), scaled by each one's gain²; a mix of taps
        sums their complex spectra and smooths the sum itself. Row 0 is
        silence."""
        taps = lst.audible(channels)
        if not taps:
            lst.an.rest()
            return _QUIET, 0, 1.0
        if len(taps) == 1:
            ch, g = taps[0]
            key = (lst.source, ch)
            mag = self.channels[key].magnitude()
            if mag is _QUIET:
                return _QUIET, 0, 1.0
            row = shared.get(key)
            if row is None:
                row = shared[key] = len(power)
                power.append(mag * mag)
            return (mag if g == 1.0 else abs(g) * mag), row, g * g
        spec = None
        for ch, g in taps:
            x = self.channels[(lst.source, ch)].transform()
            if x is not None:
                spec = g * x if spec is None else spec + g * x
        mag = lst.an.smooth(_QUIET if spec is None else np.abs(spec))
        power.append(mag * mag)
        return mag, len(power) - 1, 1.0

    def _hear_audio(self) -> None:
        """AUDIO's pick this frame as the ``audio`` source: one mono column at
        its rate while a source runs (`_mono`). The mix, once its mixer has not
        pushed for `MIX_IDLE_FRAMES` frames — a stream never opened, failed,
        stopped or stalled with `active` still true — is a window of silence,
        not its last block held for ever; the count is of frame-loop steps,
        no time base."""
        if not self.on or self.mode is None:
            return
        mono = self._mono(self.blocks.get(self.mode))
        if self.mode == "mix":
            idle = 0 if len(mono) else getattr(self, "_mix_idle", 0) + 1
            self._mix_idle = idle
            if idle >= MIX_IDLE_FRAMES:
                mono = _SILENCE
        self.blocks[AUDIO_SOURCE] = mono[:, None]
        self.rates[AUDIO_SOURCE] = self.rate

    def _mono(self, block: np.ndarray | None) -> np.ndarray:
        """The ``audio`` source's mono from the running source's block: the mic's `channel`
        (the last one, past the device's count), every channel's mean for
        the file (what its output stream plays), the mix's one."""
        if block is None or len(block) == 0:
            return np.empty(0)
        if self.mode == "mic":
            return block[:, min(max(int(self.channel), 0), block.shape[1] - 1)]
        return block[:, 0] if block.shape[1] == 1 else block.mean(axis=1)

    def publish(self, sources) -> None:
        """Every owner's lanes, once a frame like every other source (lfo.py's
        `publish` is the pattern): a lane is named by its band. It publishes
        no rests — a scheme that says nothing rests at 0 (`Router.rest_of`),
        which is where a lane idles. Each lane scheme is ``lane@<id>`` (out /
        CEIL, None while its source is not there).

        The environment's go to the shared sources (routing_sources.Sources;
        a router stands in for its own), and one no longer listed is fed None
        once, so its routes let go. A deck's go into its own lane layer and
        nowhere else, so only that deck's rows read them, and there they
        shadow a shared lane of the same id; a deck's dropped one left its
        layer when it was dropped (`drop_analyzer`)."""
        fed = set()
        for lst in self.listed():
            scheme = f"lane@{lst.id}"
            fed.add(scheme)
            sources.labels[scheme] = lst.chain.band_names
            sources.feed(scheme, self.lanes_of(scheme))
        for scheme in self.__dict__.get("_fed", set()) - fed:
            sources.feed(scheme, None)
            sources.labels.pop(scheme, None)
        self._fed = fed
        for layer, mine in self.__dict__.get("owned", {}).items():
            for lst in mine.values():
                scheme = f"lane@{lst.id}"
                layer.labels[scheme] = lst.chain.band_names
                layer.feeds[scheme] = (lst.chain.lanes / CEIL
                                       if lst.listed and lst.live else None)

    @staticmethod
    def _unpublish(layer, scheme: str) -> None:
        """`scheme` out of a deck's lane layer: none of its lanes, labels or rests left."""
        drop = getattr(layer, "drop", None)
        if drop is not None:
            drop(scheme)
