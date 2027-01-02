"""Every device type Hyperspace supports, and how a plugged-in unit is
recognised.

**A `Model` per device type**: what GRAPH calls it, the device class that
opens it (`kind`, a key of `devices.kinds`, or ``display``), the bus it is
found on, how a found unit is told to be one (`match`), its role, an audio
interface's input count, whether its units sit in different places
(`positional`) and a unit's settings with no override (`defaults`).

**A `Found` is what a bus reports for one unit**: a CoreAudio device's name
and inputs, a MIDI port's name, a pad's or a USB device's vendor and product
ids, a serial where the bus gives one. Nothing here asks a bus: detection
builds `Found`s, and `tools/device_probe.py` prints them.

**Recognising** (`recognise`): a found unit is the first specific model in
`MODELS` that matches it, else its bus's generic model (`GENERIC`), so any
MIDI port, pad, audio input, camera or display is a device. The USB bus has
no generic model: an unknown USB device is not one.

**The role is what the device is**, the same on every Mac (`role_of`): a
specific model's `role`; with a generic model, the slug of the unit's name
(a pad with no name, its USB id as ``pad-vvvv-pppp``). A slug that a model
or a player already uses, or `CONTROL` (the control server's lanes), takes
its bus as a prefix (``midi-p2``), so a generic unit never answers to a role
it is not. The second unit of a role
sits at ``<role>-2`` (`seat`).

**The records' rules**, held by `tests/devices/test_device_catalog.py`:
roles are unique, every kind is one the registry opens, and no two specific
models match one found unit of `tests/fixtures/devices/found.json`, the
units the probe printed.

A pure leaf: the standard library and the package's pure leaves alone.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from . import kinectspec
from .apc40spec import PORT_MATCH as APC40_PORT
from .duty import NUMBERS
from .pads.models import MODELS as PAD_MODELS
from .pads.models import Model as PadModel

MIDI, PAD, AUDIO, USB, CAMERA, DISPLAY = "midi", "pad", "audio", "usb", "camera", "display"
BUSES = (MIDI, PAD, AUDIO, USB, CAMERA, DISPLAY)
XINPUT = "xinput"       # a trait: a pad read over libusb's XInput interface, not as HID
ROLE_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PLAYER_NAMES = frozenset(f"p{n}" for n in NUMBERS[1:])     # as `players.NAMES`: `@p2` is player 2
CONTROL = "control"     # the scheme the control server's clients feed (`ingest.SCHEME`): no unit's role


@dataclass(frozen=True)
class Found:
    """One unit as its bus reports it. `vid` and `pid` are USB ids (None where
    the bus gives none); `inputs` an audio device's input channels; `traits`
    what else the bus said that tells models apart (`XINPUT`); `at` the other
    computer it is on, by name, "" for this one. That is no part of what it is:
    it has the same role wherever it is plugged in."""

    bus: str
    name: str = ""
    vid: int | None = None
    pid: int | None = None
    serial: str = ""
    inputs: int = 0
    traits: frozenset[str] = frozenset()
    at: str = ""

    def to_json(self) -> dict:
        """The unit as JSON, only what the bus gave: ids as ``vvvv`` hex."""
        out: dict = {"bus": self.bus}
        if self.name:
            out["name"] = self.name
        if self.vid is not None:
            out["vid"] = f"{self.vid:04x}"
        if self.pid is not None:
            out["pid"] = f"{self.pid:04x}"
        if self.serial:
            out["serial"] = self.serial
        if self.inputs:
            out["inputs"] = self.inputs
        if self.at:
            out["at"] = self.at
        if self.traits:
            out["traits"] = sorted(self.traits)
        return out

    @classmethod
    def from_json(cls, d: dict) -> Found:
        """`to_json`'s inverse. ValueError for a table that is not a unit."""
        bus = d.get("bus")
        if bus not in BUSES:
            raise ValueError(f"bus {bus!r} is not one of {', '.join(BUSES)}")

        def hexid(key: str) -> int | None:
            v = d.get(key)
            return None if v is None else int(str(v), 16)
        return cls(bus, str(d.get("name", "")), hexid("vid"), hexid("pid"),
                   str(d.get("serial", "")), int(d.get("inputs", 0)),
                   frozenset(str(t) for t in d.get("traits", ())))


@dataclass(frozen=True)
class Model:
    """One supported device type. `role` is the first unit's role (a generic
    model's is its bus: the unit's own comes from its name, `role_of`);
    `inputs` an audio interface's input channels (0: as the unit reports);
    `defaults` a unit's settings with no override on this Mac."""

    id: str
    name: str
    kind: str
    bus: str
    match: Callable[[Found], bool] = field(compare=False, repr=False)
    role: str
    inputs: int = 0
    positional: bool = False
    defaults: dict = field(default_factory=dict, compare=False)
    generic: bool = False


# ---------------------------------------------------------------- how a unit is told

def usb_id(vid: int, pid: int) -> Callable[[Found], bool]:
    """Matches a unit with exactly this USB id."""
    return lambda f: f.vid == vid and f.pid == pid


def usb_ids(vid: int, *pids: int) -> Callable[[Found], bool]:
    """Matches a unit of vendor `vid` with any of these products."""
    return lambda f: f.vid == vid and f.pid in pids


def port_has(text: str) -> Callable[[Found], bool]:
    """Matches a unit whose name holds `text`, in any case."""
    low = text.lower()
    return lambda f: low in f.name.lower()


def _pad_match(m: PadModel) -> Callable[[Found], bool]:
    """A pad model's own test, from `pads.models`: its exact USB ids, a
    vendor-wide entry (product 0) for any other pad of that vendor read as
    HID or by GLFW, and for the wired 360 pad, the XInput trait."""
    exact = {i for i in m.ids if i[1] != 0}
    vendors = {v for v, p in m.ids if p == 0}
    if m.road == "usb":
        return lambda f: XINPUT in f.traits
    return lambda f: XINPUT not in f.traits and (
        (f.vid, f.pid) in exact or (f.vid in vendors and not _claimed(f)))


def _claimed(f: Found) -> bool:
    """Is (vid, pid) a pad model's exact id? A vendor-wide entry yields to it."""
    return any((f.vid, f.pid) in m.ids for m in PAD_MODELS.values())


def _pad_models() -> tuple[Model, ...]:
    return tuple(Model(m.id, m.name, "gamepad", PAD, _pad_match(m), m.id)
                 for m in PAD_MODELS.values() if m.id != "generic")


def _everything(_f: Found) -> bool:
    return True


LEAP = "Ultraleap"           # what the program that hears the tracking service calls its camera

MODELS: tuple[Model, ...] = (
    *_pad_models(),
    Model("apc40", "APC40", "midi", MIDI, port_has(APC40_PORT), "apc40",
          defaults={"profile": "apc40"}),
    Model("ddj-flx4", "Pioneer DDJ-FLX4", "midi", MIDI, port_has("DDJ-FLX4"), "ddj-flx4",
          defaults={"profile": "ddj-flx4"}),
    Model("blackhole-16ch", "BlackHole 16ch", "audio-in", AUDIO, port_has("BlackHole 16ch"),
          "blackhole-16ch", inputs=16),
    Model("kinect-360", "Xbox 360 Kinect", "kinect", USB,
          usb_id(kinectspec.USB_VENDOR, kinectspec.USB_CAMERA), "kinect-360", positional=True),
    Model("kinect-one", "Xbox One Kinect", "kinect2", USB,
          usb_ids(kinectspec.USB_VENDOR, kinectspec.USB_ONE, kinectspec.USB_ONE_WINDOWS),
          "kinect-one", positional=True),
    Model("leap", "Ultraleap hand tracker", "hands", USB, lambda f: f.name == LEAP, "leap"),
)

GENERIC: dict[str, Model] = {m.bus: m for m in (
    Model("midi", "MIDI controller", "midi", MIDI, _everything, MIDI, generic=True,
          defaults={"profile": "generic"}),
    Model("pad", "gamepad", "gamepad", PAD, _everything, PAD, generic=True),
    Model("audio", "audio input", "audio-in", AUDIO, _everything, AUDIO, generic=True),
    Model("camera", "camera", "camera", CAMERA, _everything, CAMERA, generic=True,
          positional=True),
    Model("display", "display", "display", DISPLAY, _everything, DISPLAY, generic=True,
          positional=True),
)}

BY_ID: dict[str, Model] = {m.id: m for m in (*MODELS, *GENERIC.values())}
ROLES = frozenset(m.role for m in MODELS)


# ---------------------------------------------------------------- what a unit is

def candidates(found: Found) -> tuple[Model, ...]:
    """Every specific model that matches `found`: one, or none (the records'
    rule is never two)."""
    return tuple(m for m in MODELS if m.bus == found.bus and m.match(found))


def recognise(found: Found) -> Model | None:
    """The model `found` is: the first specific one that matches, else its
    bus's generic model; None for a USB unit no model knows."""
    return next(iter(candidates(found)), None) or GENERIC.get(found.bus)


def slug(name: str) -> str:
    """`name` as a role: lower case, a dash for anything else. No ':' (a role
    can't hold one) and no '@' (rows use it to name a role)."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def role_of(model: Model, found: Found) -> str:
    """The role a unit has on every Mac (the module's words)."""
    if not model.generic:
        return model.role
    base = slug(found.name)
    if not base and found.vid is not None and found.pid is not None:
        base = f"{found.bus}-{found.vid:04x}-{found.pid:04x}"
    if not base:
        return model.role
    if base in ROLES or base in PLAYER_NAMES or base in GENERIC or base == CONTROL:
        return f"{found.bus}-{base}"
    return base


def audio_role(name: str) -> str:
    """The role detection gives an audio input the system calls `name`, the
    same on every Mac: its model's, else the slug of the name (`role_of`)."""
    found = Found(AUDIO, name)
    model = recognise(found)
    return role_of(model, found) if model is not None else slug(name)


def seat(role: str, n: int) -> str:
    """The `n`th unit's role (1-based): `role` itself, then ``<role>-2`` …"""
    return role if n <= 1 else f"{role}-{n}"


def inputs_of(model: Model, found: Found) -> int:
    """An audio unit's input channels: the model's where it says, else the
    unit's own."""
    return model.inputs or found.inputs
