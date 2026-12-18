"""What is plugged in now, as the device registry's entries: plugged in is on.

**Detection per bus** (`Detector`): MIDI ports (`midiports.port_names`, its
own gate) and GLFW's pads are looked at on the main thread, each a cheap
look; the USB bus (the Kinects by USB id, a wired Xbox 360 pad by its XInput
interface) on a worker, through libusb's descriptors alone: nothing is
opened, and a Mac without a device's SDK never imports it. Each unit is a
`devicecatalog.Found`; the catalog says what it is (`recognise`) and its
role (`role_of`), the same on every Mac.

**Seats.** Two units of one role are ``<role>`` and ``<role>-2``
(`devicecatalog.seat`), in the bus's order: pads are alike, so first found
is fine; a MIDI port keeps the seat it took for the run; an Xbox 360
Kinect's seat is its place in libusb's order, which is libfreenect's index; an
Xbox One Kinect's (`SERIAL_KINDS`) is its USB serial, by which `kinect2` opens it;
one plugged back in reads no serial for a moment, and once one has been seen this
run, a unit with none waits for the next look rather than taking a seat by place.

**A unit seen stays for the run.** Unplugged, its entry stays and its device
says it is lost, so the rows on it rest until it is back; nothing about
which devices exist is stored, so a launch lists what is plugged in then.

**An entry** is the role, the kind, what tells the device which unit it is
(a MIDI port's name and profile, a pad's ``controller``, a Kinect's
``index``), over the unit's settings on this Mac (`devicesettings.settings`:
its model's defaults with this Mac's entry laid over them).

`DeviceSet` is what the registry watches (its `store`): the detected entries
after the entries of every kind this module does not detect, which another
list holds (`rest`, a `devicelist.DeviceList`). A detected kind's entry in
that list is not read. Call everything from the main thread.
"""

from __future__ import annotations

import copy
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

from . import devicecatalog as cat
from . import devicesettings, kinectspec

# the device kinds this module lists: an entry of one of these in `rest` is not read
DETECTED = ("midi", "gamepad", "kinect", "kinect2")
# the meta controller's own outputs (`MetaState.device_entries`): a list's entry of these is not read
META_KINDS = ("bridge", "osc", "midi-out")
# the app's own: (role, kind), always listed (`DeviceSet`'s `own`)
OWN = (("ndi", "ndi"), ("syphon", "syphon"), ("camera", "camera"), ("control", "control"))
# an Xbox One Kinect's adaptor (a hub) with no sensor behind it, said on SYSTEM
ADAPTOR_ALONE = ("devices: an Xbox One Kinect's adaptor is plugged in, but no sensor is behind "
                 "it — the sensor's cable to the adaptor, or the adaptor's power")
SERIAL_KINDS = ("kinect2",)       # told apart by their USB serial (`usb_scan` reads it)
ADAPTOR = "NuiSensor Adaptor"     # the name a found Xbox One Kinect adaptor is given
LOOK_S = 1.0             # the main thread's buses are looked at this often
USB_S = 2.0              # the USB bus is scanned this often, on its worker
OURS = "hyperspace"      # a virtual port of our own is listed as an input too: never a desk
XINPUT_IFACE = (0xFF, 0x5D, 0x01)     # an Xbox 360 pad's input interface: class, subclass, protocol
SINK_KEYS = ("port", "out", "in")     # where a sink's entry names its MIDI ports

Scan = Callable[[], list[cat.Found]]


# ---------------------------------------------------------------- the buses

def midi_scan(sinks: Callable[[], Iterable[str]] = tuple) -> Scan:
    """The MIDI inputs the Mac sees, less our own virtual ports and a sink's
    (`sinks`: the port names a sink's entry gives, lower case)."""
    def scan() -> list[cat.Found]:
        from .midiports import port_names
        names = port_names().inputs
        theirs = [s.lower() for s in sinks() if s]
        return [cat.Found(cat.MIDI, n) for n in names
                if OURS not in n.lower() and not any(s in n.lower() for s in theirs)]
    return scan


def glfw_scan() -> list[cat.Found]:
    """The pads GLFW sees, by name and USB id, in its slots' order."""
    import glfw

    from .pads.models import glfw_ids
    out = []
    for j in range(glfw.JOYSTICK_1, glfw.JOYSTICK_LAST + 1):
        if not glfw.joystick_present(j):
            continue
        name = glfw.get_joystick_name(j)
        name = name.decode() if isinstance(name, bytes) else str(name or "")
        vid, pid = glfw_ids(glfw.get_joystick_guid(j))
        out.append(cat.Found(cat.PAD, name, vid, pid))
    return out


def _xinput(dev) -> bool:
    try:
        return any((i.bInterfaceClass, i.bInterfaceSubClass, i.bInterfaceProtocol) == XINPUT_IFACE
                   for cfg in dev for i in cfg)
    except Exception:  # noqa: BLE001 — a device that will not describe itself is not a pad
        return False


def _serial(dev: Any) -> str:
    """A USB device's serial-number string: a descriptor read, which opens the
    device for a moment and claims no interface, so a sensor another thread
    holds goes on streaming; "" where it gives none."""
    try:
        import usb.util
        index = int(dev.iSerialNumber)
        return str(usb.util.get_string(dev, index) or "").strip() if index else ""
    except Exception:  # noqa: BLE001 — no serial read: the unit is told by its place
        return ""


def usb_scan() -> list[cat.Found]:
    """Every USB device a model knows by its id, and a wired 360 pad by its
    interface: descriptors only. [] where libusb cannot be had."""
    try:
        import usb.core
    except ImportError:
        return []
    try:
        import libusb_package
        backend = libusb_package.get_libusb1_backend()
    except Exception:  # noqa: BLE001 — optional wheel: pyusb's own search then
        backend = None
    out = []
    try:
        devs: list[Any] = list(usb.core.find(find_all=True, backend=backend) or ())
    except Exception:  # noqa: BLE001 — no backend: no USB bus to look at
        return []
    for dev in devs:
        found = cat.Found(cat.USB, "", int(dev.idVendor), int(dev.idProduct))
        models = cat.candidates(found)
        if models and any(m.kind in SERIAL_KINDS for m in models):
            found = replace(found, serial=_serial(dev))
        if models:
            out.append(found)
        elif (found.vid, found.pid) == (kinectspec.USB_VENDOR, kinectspec.USB_ONE_ADAPTOR):
            out.append(replace(found, name=ADAPTOR))      # no model: `Detector` says it, alone
        if _xinput(dev):
            out.append(cat.Found(cat.PAD, "", int(dev.idVendor), int(dev.idProduct),
                                 traits=frozenset({cat.XINPUT})))
    return out


# ---------------------------------------------------------------- what a unit is listed as

def identity(model: cat.Model, found: cat.Found, n: int) -> dict[str, Any]:
    """What tells a device which unit is its: a MIDI port's name and profile,
    a pad's controller, a Kinect's index (`n`, its place among its model's
    units on the bus)."""
    if model.kind == "midi":
        return {"port": found.name}
    if model.kind == "gamepad":
        if not model.generic:
            return {"controller": model.id}
        if found.vid is not None and found.pid is not None:
            return {"controller": f"{found.vid:04x}:{found.pid:04x}"}
        return {"controller": "generic"}
    if model.kind == "kinect":
        return {"index": n}
    if model.kind in SERIAL_KINDS:
        # libfreenect2's order of its sensors is libusb's, which a replug can change
        return {"serial": found.serial} if found.serial else {"index": n}
    return {}


class Detector:
    """The units plugged in now, and the entries they are (the module's
    words). `scans` are the main thread's buses, `usb` the worker's; `home`
    this Mac's folder, whose device settings each entry lays over its
    defaults (None: the defaults alone)."""

    def __init__(self, home: Path | None = None, *, scans: dict[str, Scan] | None = None,
                 usb: Scan | None = usb_scan, clock: Callable[[], float] = time.monotonic,
                 start: bool = True):
        self.home = home
        self.scans = dict(scans or {})
        self.clock = clock
        self.notes: list[str] = []
        self._usb = usb
        self._usb_found: list[cat.Found] = []
        self._usb_lock = threading.Lock()
        self._stop = threading.Event()
        self._next = float("-inf")
        self._seats: dict[tuple[str, str], str] = {}    # (bus, what tells the unit) → its role
        self._entries: dict[str, dict] = {}             # role → entry, every unit seen this run
        self._failed: set[str] = set()                  # buses whose look raised, said once
        self._adaptor_alone = False                     # said once each time it comes about
        self._told = 0                                  # `notes` handed out (`fresh_notes`)
        self._thread: threading.Thread | None = None
        if usb is not None and start:
            self._thread = threading.Thread(target=self._run, name="detect-usb", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            self.scan_usb()
            self._stop.wait(USB_S)

    def scan_usb(self) -> None:
        """One look at the USB bus (the worker's; a test's to call)."""
        if self._usb is None:
            return
        try:
            got = self._usb()
        except Exception as e:  # noqa: BLE001 — a bus that cannot be asked costs only its units
            self._fail("usb", e)
            return
        with self._usb_lock:
            self._usb_found = list(got)
        alone = (any(f.name == ADAPTOR for f in got)
                 and not any(m.kind in SERIAL_KINDS for f in got for m in cat.candidates(f)))
        if alone and not self._adaptor_alone:
            self.notes.append(ADAPTOR_ALONE)
        self._adaptor_alone = alone

    def close(self) -> None:
        self._stop.set()

    def _fail(self, bus: str, e: Exception) -> None:
        if bus not in self._failed:
            self._failed.add(bus)
            self.notes.append(f"devices: the {bus} bus could not be looked at "
                              f"({type(e).__name__}: {e})"[:200])

    def found(self) -> list[cat.Found]:
        """Every unit seen now, bus by bus."""
        out: list[cat.Found] = []
        for bus, scan in self.scans.items():
            try:
                out += scan()
                self._failed.discard(bus)
            except Exception as e:  # noqa: BLE001 — see `_fail`
                self._fail(bus, e)
        with self._usb_lock:
            out += self._usb_found
        return out

    def look(self, now: float | None = None) -> bool:
        """Look at the buses once `LOOK_S` has passed; True when a unit not
        seen this run arrived (its entry is new)."""
        now = self.clock() if now is None else now
        if now < self._next:
            return False
        self._next = now + LOOK_S
        return self.take(self.found())

    def take(self, found: list[cat.Found]) -> bool:
        """Units seen now, as entries: True when one is new this run."""
        new = False
        counts: dict[str, int] = {}
        for f in found:
            model = cat.recognise(f)
            if model is None:
                continue
            base = cat.role_of(model, f)
            if model.kind in SERIAL_KINDS and not f.serial and any(
                    e["kind"] == model.kind for e in self._entries.values()):
                continue        # a sensor just plugged back gives no serial yet: the next look reads it
            n = counts.get(base, 0)
            counts[base] = n + 1
            # a MIDI port keeps its seat by name, a unit with a serial by its serial,
            # any other by its place among its role's units on the bus
            key = (f.bus, f.name if f.bus == cat.MIDI else
                   f"{base}@{f.serial}" if f.serial else f"{base}#{n}")
            role = self._seats.get(key)
            if role is None:
                taken = set(self._seats.values())
                k = 1
                while cat.seat(base, k) in taken:
                    k += 1
                role = self._seats[key] = cat.seat(base, k)
            if role in self._entries:
                continue
            settings = {**model.defaults, **devicesettings.settings(self.home, role)}
            self._entries[role] = {**settings, "role": role, "kind": model.kind,
                                   **identity(model, f, n)}
            new = True
        return new

    @property
    def entries(self) -> list[dict]:
        """Every unit seen this run, as entries, in the order they arrived."""
        return [dict(e) for e in self._entries.values()]


class DeviceSet:  # DEBT: deviceset-over-device-list
    """What the device registry watches (the module's words): `rest`'s entries
    of kinds not detected, the app's own (`own`, `OWN` in the app), the detected ones, then the meta controller's
    analyzers (`analyzers`, a call: id → its definition, `groupmeta`) and the
    audio interfaces they listen to, an analyzer's replacing a list's entry of
    its id. It answers the registry as its `store` does (`look`, `checked`,
    `take_renames`, `close`) and hands every other question to `rest`."""

    def __init__(self, rest: Any, detector: Detector,
                 analyzers: Callable[[], dict] | None = None,
                 own: tuple[tuple[str, str], ...] = (),
                 outputs: Callable[[], list] | None = None):
        self.rest = rest
        self.detector = detector
        self.analyzers = analyzers if analyzers is not None else dict
        self.own = own
        self.outputs = outputs
        self._had: Any = None

    def __getattr__(self, name: str) -> Any:
        if name in ("rest", "detector", "analyzers", "own", "outputs", "_had"):
            raise AttributeError(name)
        return getattr(self.rest, name)

    def _meta(self) -> dict:
        try:
            return copy.deepcopy(dict(self.analyzers()))
        except Exception:  # noqa: BLE001 — no meta controller yet: none of its analyzers
            return {}

    def _outputs(self) -> list[dict]:
        """The meta controller's own outputs (`outputs`), as entries; none with none."""
        if self.outputs is None:
            return []
        try:
            return [dict(e) for e in self.outputs()]
        except Exception:  # noqa: BLE001 — no meta controller yet: none of its outputs
            return []

    def look(self) -> bool:
        changed = bool(self.rest.look()) if self.rest is not None else False
        now = (self._meta(), self._outputs())
        moved, self._had = now != self._had, now
        return self.detector.look() or changed or moved

    def checked(self) -> tuple[list[dict], list[str], list[str]]:
        """(entries, problems, notes), each entry checked as a list's entry is
        (`config.listed_devices`)."""
        from . import config, groupmeta
        entries, problems, notes = self.rest.checked() if self.rest is not None else ([], [], [])
        meta, outputs = self._meta(), self._outputs()
        self._had = (meta, outputs)
        home = self.detector.home
        own = {kind for _role, kind in self.own}
        skip = (*DETECTED, *own, *(META_KINDS if self.outputs is not None else ()))
        kept = [devicesettings.over(home, e) for e in entries
                if e.get("kind") not in skip and e.get("role") not in meta]
        roles = {str(e.get("role")) for e in kept}
        raw_outputs = [e for e in outputs if str(e.get("role")) not in roles]
        roles |= {str(e.get("role")) for e in raw_outputs}
        raw = [devicesettings.over(home, {"role": role, "kind": kind, "enabled": True})
               for role, kind in self.own if role not in roles]
        roles |= {e["role"] for e in raw}
        raw += [e for e in self.detector.entries if e["role"] not in roles]
        roles |= {e["role"] for e in raw}
        raw += groupmeta.entries(meta, roles)
        raw = raw_outputs + raw
        base = self.detector.home if self.detector.home is not None else Path(".")
        added, why, said = config.listed_devices(raw, base)
        self.detector._told = len(self.detector.notes)
        return kept + added, [*problems, *why], [*notes, *said, *self.detector.notes]

    def take_renames(self) -> list[tuple[str, str]]:
        return self.rest.take_renames() if self.rest is not None else []

    def fresh_notes(self) -> list[str]:
        """What detection found to say since it was last asked (here or by `checked`)."""
        notes = self.detector.notes
        fresh, self.detector._told = notes[self.detector._told:], len(notes)
        return list(fresh)

    def close(self) -> None:
        self.detector.close()
        if self.rest is not None:
            self.rest.close()


def sink_ports(entries: Iterable[dict]) -> list[str]:
    """The MIDI port names sinks' entries give (a bridge's, a midi-out's)."""
    return [str(e[k]) for e in entries if e.get("kind") not in DETECTED
            for k in SINK_KEYS if e.get(k)]
