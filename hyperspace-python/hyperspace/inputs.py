"""This Mac's audio inputs: `<home>/inputs.json`, never in the library.

A Mac names its inputs (``in``, ``room``, …); each opens the input device whose name holds
its `device` (any device PortAudio lists, picked on the AUDIO page), every channel it has
on one stream at the device's own rate, pushed whole into a bus (`audio.Bus`) the engine
lists under the input's name (`AudioEngine.attach_bus`). Its channels are ``<name>:1`` …
``<name>:<C>``, and an analyzer whose `source` is the name listens to it. The other Mac's
inputs never reach this one.

The file::

    {"schema": "inputs/1", "inputs": {"in": {"device": "BlackHole 16ch", "gain": 1.0}}}

With no file, the first launch seeds one input, ``in``, on the system's default input
device, and writes it. A file that can't be read is not written over: its inputs are not
opened and the AUDIO page says why.

**Gain.** Each input's `gain` compensates for this Mac's hardware, so it is kept in this
file alone. It is the shared meta param ``input.<name>.gain`` (group `GROUP`, one of
`params.HERE_GROUPS`), so the panel, undo and a desk reach it, but no install saves or lands
it: installs are in the library both Macs share. The bus applies it as it is drained
(`Bus.gain`), so every analyzer tapping the input hears it after the gain.

**Lost.** An input whose device isn't plugged in, or whose stream stops under it, is lost:
its bus leaves the engine, `why` says why, and `poll` tries again on the registry's retry
schedule. An input whose name is an engine source's (`audio.INTERNAL_SOURCES`) or an
``audio-in`` role still in the device list (`taken`) is not opened, and says so.

**No disk on the frame thread.** Every write runs on a worker of its own
(`sharedfile.Worker`), at most one queued, carrying the newest text. The file is read once,
at launch. Call everything else from the main thread.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from pathlib import Path

from . import audio, tapers
from .sharedfile import Worker
from .sharedfile import put as _put

FILE = "inputs.json"
SCHEMA = "inputs/1"
SEED = "in"                 # the one input a first launch makes
GROUP = "input"             # ``input.<name>.gain``'s group, shared meta (`params.SHARED_META_GROUPS`)
FORBIDDEN = ".@: "          # a name is a param id's segment and a tap's ``<name>:<k>``
RETRY_S = 2.0               # a lost input is tried again after this…
RETRY_FAST = 5              # …for this many misses in a row…
RETRY_SLOW_S = 10.0         # …then after this
CLOSE_S = 0.5               # how long a quit waits for a write under way


def retry_after(misses: int) -> float:
    """Seconds until the next try to open a lost input, after `misses` in a row."""
    return RETRY_S if misses <= RETRY_FAST else RETRY_SLOW_S


def gain_id(name: str) -> str:
    """The shared meta param of input `name`'s gain."""
    return f"{GROUP}.{name}.gain"


class Input:
    """One input: its name, the device it opens (a name, or part of one) and its gain;
    while open, its stream, its bus and the device as `audio.input_devices` listed it."""

    def __init__(self, name: str, device: str = "", gain: float = 1.0):
        self.name = name
        self.device = device
        self.gain = float(gain)
        self.stream = None
        self.bus: audio.Bus | None = None
        self.info: dict | None = None
        self.why = ""
        self.misses = 0
        self.retry_at = 0.0

    @property
    def channels(self) -> int:
        """How many channels it has open; 0 while lost."""
        return self.bus.channels if self.bus is not None else 0

    @property
    def status(self) -> str:
        return "connected" if self.bus is not None else "lost"

    @property
    def last(self) -> str:
        """One line a person reads: the device, its channels and rate; or why it's lost."""
        if self.bus is None:
            return self.why
        name = (self.info or {}).get("name", self.device)
        return f"{name}  ·  {self.bus.channels} ch  ·  {self.bus.rate / 1000:.1f} kHz"


def _parse(data: bytes) -> dict[str, tuple[str, float]]:
    """{name: (device, gain)}; a ValueError or TypeError for anything that isn't an `inputs/1` file."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except RecursionError as e:
        raise ValueError("nested too deep") from e
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValueError(f"schema {doc.get('schema')!r}" if isinstance(doc, dict) else "not a table")
    raw = doc.get("inputs")
    if not isinstance(raw, dict):
        raise TypeError("no inputs table")
    out: dict[str, tuple[str, float]] = {}
    for name, e in raw.items():
        if not isinstance(e, dict):
            raise TypeError(f"input {name!r} is not a table")
        gain = e.get("gain", 1.0)
        if isinstance(gain, bool) or not isinstance(gain, int | float):
            raise TypeError(f"input {name!r}: gain {gain!r} is not a number")
        out[str(name)] = (str(e.get("device") or ""), float(gain))
    return out


class Inputs:
    """This Mac's inputs, in the order the file lists them, and the engine they open into
    (whose `inputs` it becomes).

    `path` None: nothing is read or written (a test rig, a laptop with no home). `taken`
    names the ``audio-in`` roles the device list holds now; `clock` is `poll`'s time when
    it is given none."""

    def __init__(self, engine, path: Path | None = None, *,
                 taken: Callable[[], set[str]] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.engine = engine
        engine.inputs = self
        self.path = Path(path) if path is not None else None
        self.taken = taken if taken is not None else set
        self.clock = clock
        self.inputs: dict[str, Input] = {}
        self.said = ""                 # the file's trouble, for the AUDIO page
        self.writable = True           # False: the file didn't read, and is left as it is
        self.on_change: Callable[[], None] | None = None    # rebuilds the gain params
        self._text = ""                # the newest text, which the worker writes
        self._written = ""             # the text last known to be on disk
        self._queued = False
        self._lock = threading.Lock()
        self._worker = Worker("inputs")

    @classmethod
    def load(cls, engine, home: Path | str | None, **kw) -> Inputs:
        """This Mac's: ``<home>/inputs.json``, read now; seeded with `SEED` when absent."""
        ins = cls(engine, Path(home) / FILE if home is not None else None, **kw)
        ins._read()
        return ins

    def _read(self) -> None:
        if self.path is None:
            return
        try:
            data = self.path.read_bytes()
        except FileNotFoundError:
            self.inputs = {SEED: Input(SEED, audio.default_input() or "")}
            self._save()
            return
        except OSError as e:
            self._refuse(f"{FILE} could not be read ({e})")
            return
        try:
            got = _parse(data)
        except (ValueError, TypeError) as e:
            self._refuse(f"{FILE} is not an inputs file ({e})")
            return
        self._written = self._text = data.decode("utf-8")
        for name, (device, gain) in got.items():
            why = self._name_refusal(name)
            inp = self.inputs[name] = Input(name, device, gain)
            if why is not None:
                inp.why = why

    def _refuse(self, words: str) -> None:
        self.writable = False
        self.said = f"{words}: no input is opened, and edits here aren't saved"

    # ---- names ----

    def _name_refusal(self, name: str, *, other: str | None = None) -> str | None:
        """Why `name` can't name an input (`other`: the input being renamed), or None."""
        if not name:
            return "an input needs a name"
        if any(c in name for c in FORBIDDEN):
            return f"{name!r}: an input's name holds no '.', '@', ':' or space"
        if name in audio.INTERNAL_SOURCES:
            return f"{name!r} is one of the engine's own sources: pick another name"
        if name in self.inputs and name != other:
            return f"there is already an input called {name!r}"
        return None

    def _clash(self, name: str, taken: set[str]) -> str | None:
        if name in taken:
            return (f"{name!r} is an audio-in device's role in the device list: this input "
                    "isn't opened while it is there (rename one)")
        return self._name_refusal(name, other=name)

    def free_name(self) -> str:
        """`SEED`, else its first free ``-2``, ``-3``…: not an input's nor a role's."""
        taken = set(self.inputs) | set(self.taken())
        name, n = SEED, 1
        while name in taken:
            n += 1
            name = f"{SEED}-{n}"
        return name

    # ---- edits (memory now, the file on the worker) ----

    def add(self, device: str | None = None) -> str:
        """A new input on `device` (None: the system's default input), under a free name."""
        name = self.free_name()
        self.inputs[name] = Input(name, (audio.default_input() or "") if device is None else device)
        self._changed()
        return name

    def rename(self, old: str, new: str) -> str | None:
        """Rename input `old`; why not, or None. An open input's bus moves to the new name."""
        inp = self.inputs.get(old)
        if inp is None:
            return f"no input called {old!r}"
        new = new.strip()
        if new == old:
            return None
        why = self._name_refusal(new, other=old) or (
            f"{new!r} is an audio-in device's role in the device list" if new in self.taken() else None)
        if why is not None:
            return why
        self._drop(inp)
        inp.name, inp.misses, inp.retry_at = new, 0, 0.0
        self.inputs = {(new if k == old else k): v for k, v in self.inputs.items()}
        self._changed()
        return None

    def remove(self, name: str) -> bool:
        inp = self.inputs.pop(name, None)
        if inp is None:
            return False
        self._drop(inp)
        self._changed()
        return True

    def set_device(self, name: str, device: str) -> None:
        """Point input `name` at `device`; it reopens on the next `poll`."""
        inp = self.inputs.get(name)
        if inp is None or inp.device == device:
            return
        self._drop(inp)
        inp.device, inp.why, inp.misses, inp.retry_at = device, "", 0, 0.0
        self._save()

    def set_gain(self, name: str, gain: float) -> None:
        inp = self.inputs.get(name)
        if inp is None:
            return
        inp.gain = float(gain)
        if inp.bus is not None:
            inp.bus.gain = inp.gain
        self._save()

    def _changed(self) -> None:
        self._save()
        if self.on_change is not None:
            self.on_change()

    # ---- the streams ----

    def poll(self, now: float | None = None) -> None:
        """Once a frame: each input that is lost and due is tried; one whose stream stopped
        under it is dropped; one whose name clashes is closed."""
        if not self.writable:
            return
        now = self.clock() if now is None else now
        taken = set(self.taken())
        for inp in self.inputs.values():
            why = self._clash(inp.name, taken)
            if why is not None:
                self._drop(inp)
                inp.why = why
                continue
            if inp.stream is not None:
                if getattr(inp.stream, "active", True):
                    continue
                self._drop(inp)
                inp.why = f"{inp.device} went away"
                inp.retry_at = now + retry_after(inp.misses)
                continue
            if now < inp.retry_at:
                continue
            try:
                ok = self._connect(inp)
            except Exception as e:  # noqa: BLE001 — a device that won't open is said, then retried
                ok, inp.why = False, f"could not open {inp.device}: {e}"
            if not ok:
                inp.misses += 1
                inp.retry_at = now + retry_after(inp.misses)

    def _connect(self, inp: Input) -> bool:
        """Open `inp`'s stream if its device is there; False (with `why`) if not."""
        if not inp.device:
            inp.why = "no device picked"
            return False
        info = audio.find_input(inp.device)
        if info is None:
            inp.why = f"waiting for {inp.device}"
            return False
        channels = int(info["channels"])
        rate = float(info.get("rate") or 0.0) or float(getattr(self.engine, "sr", 48_000.0))
        bus = audio.Bus(channels, rate)
        bus.gain = inp.gain
        stream = audio.sd.InputStream(device=info["index"], channels=channels, samplerate=rate,
                                      callback=lambda indata, *_: bus.push(indata))
        stream.start()
        inp.stream, inp.bus, inp.info, inp.why, inp.misses = stream, bus, info, "", 0
        self.engine.attach_bus(inp.name, bus)
        return True

    def _drop(self, inp: Input) -> None:
        stream, bus = inp.stream, inp.bus
        inp.stream = inp.bus = None
        if bus is not None:
            self.engine.detach_bus(inp.name, bus)
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as e:  # noqa: BLE001 — a stream gone with its device
                inp.why = f"{inp.device}: {e}"

    def close(self) -> None:
        """A quit or a restart: every stream closed, and a write under way given `CLOSE_S`."""
        for inp in self.inputs.values():
            self._drop(inp)
        self._worker.wait(CLOSE_S)

    # ---- the file ----

    def text(self) -> str:
        doc = {"schema": SCHEMA,
               "inputs": {i.name: {"device": i.device, "gain": i.gain} for i in self.inputs.values()}}
        return json.dumps(doc, indent=2) + "\n"

    def _save(self) -> None:
        if self.path is None or not self.writable:
            return
        text = self.text()
        with self._lock:
            if text == self._text:
                return
            self._text = text
            if self._queued:
                return
            self._queued = True
        self._worker.give(self._write)

    def _write(self) -> None:
        """On the worker: the newest text, unless the file already holds it."""
        with self._lock:
            self._queued = False
            text = self._text
        if text == self._written:
            return
        try:
            _put(self.path, text)
            self._written = text
        except OSError as e:
            self.said = f"{FILE} not written: {e}"

    def sync(self, timeout: float = 10.0) -> None:
        """Wait for the writes given so far (tests, tools); a TimeoutError past `timeout`."""
        if not self._worker.wait(timeout):
            raise TimeoutError(f"inputs: no write after {timeout} s")

    # ---- the params, and hot reload ----

    def declare(self, r) -> None:
        """Declare ``input.<name>.gain`` for each input on the meta registry `r`, and again
        whenever the set of inputs changes."""
        def build() -> None:
            for pid in [p.id for p in r if p.group == GROUP]:
                r.remove(pid)
            for inp in self.inputs.values():
                r.continuous(gain_id(inp.name), f"{inp.name} gain",
                             (lambda inp=inp: inp.gain),
                             (lambda v, inp=inp: self.set_gain(inp.name, v)),
                             taper=tapers.T_DRIVE, fmt=tapers.fmt_gain, group=GROUP,
                             modulatable=False, widget="knob",
                             tip="This Mac's gain on the input, before any analyzer taps it: "
                                 "this Mac's own, kept on this Mac and in no install.")
        build()
        self.on_change = build

    def targets(self) -> list[tuple]:
        return [(self, "inputs", "Inputs"), *[(i, "inputs", "Input") for i in self.inputs.values()]]
