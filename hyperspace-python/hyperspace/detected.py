"""What is plugged in now, as the device registry's entries: plugged in is on.

**Detection per bus** (`Detector`): every bus is a program's (`sourcewatch.PROGRAMS`), and a unit is
there while its source is (`sources.Hub.units`), so a look costs a walk over a dict, on the main
thread. Each unit is a `devicecatalog.Found`; the catalog says what it is (`recognise`) and its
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

`DeviceSet` is what the registry watches (its `store`): the app's own
entries, the meta controller's devices and analyzers, and the detected ones.
Call everything from the main thread.
"""

from __future__ import annotations

import copy
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from . import devicecatalog as cat
from . import devicesettings, kinectspec
from .pads import frames
from .sources import unit_name

# the device kinds this module lists
DETECTED = ("midi", "gamepad", "kinect", "kinect2")
# the meta controller's own devices (`MetaState.device_entries`)
META_KINDS = ("bridge", "osc", "midi-out", "cloud")
# the app's own: (role, kind), always listed (`DeviceSet`'s `own`), and what is laid over this Mac's
# settings. The control server is always on: every source comes in by it, and Syphon goes out by it
OWN: tuple[tuple, ...] = (("ndi", "ndi"), ("syphon", "syphon"), ("camera", "camera"),
                          ("control", "control", {"enabled": True}))
# an Xbox One Kinect's adaptor (a hub) with no sensor behind it, said on SYSTEM
ADAPTOR_ALONE = ("devices: an Xbox One Kinect's adaptor is plugged in, but no sensor is behind "
                 "it — the sensor's cable to the adaptor, or the adaptor's power")
SERIAL_KINDS = ("kinect2",)       # told apart by their USB serial (`kinectsource` reads it)
ADAPTOR = "NuiSensor Adaptor"     # the name a found Xbox One Kinect adaptor is given
LOOK_S = 1.0             # the buses are looked at this often
OURS = "hyperspace"      # a virtual MIDI port of our own is listed as an input too: never a desk
SINK_KEYS = ("port", "out", "in")     # where a sink's entry names its MIDI ports

Scan = Callable[[], list[cat.Found]]


# ---------------------------------------------------------------- the buses

def midi_scan(hub: Any, sinks: Callable[[], Iterable[str]] = tuple) -> Scan:
    """The MIDI controllers whose sources are there (`sources.Hub`), less our own and a sink's
    (`sinks`: the port names a sink's entry gives)."""
    def scan() -> list[cat.Found]:
        theirs = [s.lower() for s in sinks() if s]
        return [cat.Found(cat.MIDI, link.unit, at=link.machine) for link in hub.units(cat.MIDI)
                if OURS not in link.unit.lower()
                and (link.machine or not any(s in link.unit.lower() for s in theirs))]
    return scan


def pad_scan(hub: Any) -> Scan:
    """The pads whose sources are there (`sources.Hub`, `padsource`), by name and USB id."""
    def found(link: Any) -> cat.Found:
        vid, pid, road, _, name = frames.parse(link.unit) or (None, None, "", "", link.unit)
        return cat.Found(cat.PAD, name, vid, pid, at=link.machine,
                         traits=frozenset({cat.XINPUT}) if road == "usb" else frozenset())

    def scan() -> list[cat.Found]:
        links = hub.units(cat.PAD)
        at = [(link.machine, *(frames.parse(link.unit) or (None, None, ""))[:3]) for link in links]
        by_hid = {(m, v, p) for m, v, p, road in at if road == "hid"}      # (GLFW may see those as well)
        return [found(link) for link, (m, v, p, road) in zip(links, at, strict=True)
                if not (road == "glfw" and (m, v, p) in by_hid)]
    return scan


def kinect_scan(hub: Any) -> Scan:
    """The Kinects whose sources are there (`sources.Hub`, `kinectsource`), and an Xbox One
    Kinect's adaptor with no sensor behind it."""
    def found(kind: str, unit: str, at: str) -> cat.Found:
        if kind == "kinect":
            return cat.Found(cat.USB, "", kinectspec.USB_VENDOR, kinectspec.USB_CAMERA, at=at)
        if unit == "adaptor":
            return cat.Found(cat.USB, ADAPTOR, kinectspec.USB_VENDOR, kinectspec.USB_ONE_ADAPTOR, at=at)
        return cat.Found(cat.USB, "", kinectspec.USB_VENDOR, kinectspec.USB_ONE,
                         serial="" if unit.startswith("#") else unit, at=at)
    return lambda: [found(kind, link.unit, link.machine) for kind in ("kinect", "kinect2") for link in hub.units(kind)]


def hands_scan(hub: Any) -> Scan:
    """The hand trackers whose sources are there (`sources.Hub`, `leapsource`)."""
    return lambda: [cat.Found(cat.USB, cat.LEAP, at=link.machine) for link in hub.units("leap")]


# ---------------------------------------------------------------- what a unit is listed as

def identity(model: cat.Model, found: cat.Found, n: int) -> dict[str, Any]:
    """What tells a device which unit is its: a MIDI port's name and profile,
    a pad's controller, a Kinect's index (`n`, its place among its model's
    units on the bus) and the other computer it is on (``at``)."""
    if model.kind == "midi":
        return {"port": unit_name(found.name, found.at)}
    at = {"at": found.at} if found.at else {}
    if model.kind == "gamepad":
        ids = f"{found.vid:04x}:{found.pid:04x}" if found.vid is not None and found.pid is not None else "generic"
        return {"controller": ids if model.generic else model.id, **at}
    if model.kind == "kinect":
        return {"index": n, **at}
    if model.kind in SERIAL_KINDS:
        # libfreenect2's order of its sensors is libusb's, which a replug can change
        return {"serial": found.serial, **at} if found.serial else {"index": n, **at}
    return at


class Detector:
    """The units plugged in now, and the entries they are (the module's
    words). `scans` are the buses, by name; `home` this Mac's folder, whose device settings each entry lays over its
    defaults (None: the defaults alone)."""

    def __init__(self, home: Path | None = None, *, scans: dict[str, Scan] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.home = home
        self.scans = dict(scans or {})
        self.clock = clock
        self.notes: list[str] = []
        self._next = float("-inf")
        self._seats: dict[tuple[str, str], str] = {}    # (bus, what tells the unit) → its role
        self._entries: dict[str, dict] = {}             # role → entry, every unit seen this run
        self._failed: set[str] = set()                  # buses whose look raised, said once
        self._adaptor_alone = False                     # said once each time it comes about
        self._told = 0                                  # `notes` handed out (`fresh_notes`)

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
        alone = any(f.name == ADAPTOR for f in found)
        if alone and not self._adaptor_alone:
            self.notes.append(ADAPTOR_ALONE)
        self._adaptor_alone = alone
        new = False
        counts: dict[tuple[str, str], int] = {}
        for f in found:
            model = cat.recognise(f)
            if model is None:
                continue
            base = cat.role_of(model, f)
            if model.kind in SERIAL_KINDS and not f.serial and any(
                    e["kind"] == model.kind for e in self._entries.values()):
                continue        # a sensor just plugged back gives no serial yet: the next look reads it
            n = counts.get((base, f.at), 0)
            counts[base, f.at] = n + 1
            # a MIDI port keeps its seat by name, a unit with a serial by its serial,
            # any other by its place among its role's units on the bus; each at its own computer
            key = (f.bus, unit_name(f.name if f.bus == cat.MIDI else
                                    f"{base}@{f.serial}" if f.serial else f"{base}#{n}", f.at))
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


class DeviceSet:
    """What the device registry watches (its `store`): the app's own (`own`,
    `OWN` in the app; a (role, kind, settings) laying `settings` over this
    Mac's for that run, as the engine's control server's, `daemon.control`), the meta controller's own devices (`outputs`, a call:
    `MetaState.device_entries`), the detected ones, then the meta controller's
    analyzers (`analyzers`, a call: id → its definition, `groupmeta`) and the
    audio interfaces they listen to. An analyzer edit (`update`, `hold`,
    `remove_many`) is the meta controller's: it changes `analyzers`' dict in
    place, which the meta controller saves, and the next `look` relists."""

    def __init__(self, detector: Detector,
                 analyzers: Callable[[], dict] | None = None,
                 own: tuple[tuple, ...] = (),
                 outputs: Callable[[], list] | None = None):
        self.detector = detector
        self.analyzers = analyzers if analyzers is not None else dict
        self.own = own
        self.outputs = outputs
        self._had: Any = None

    def _held(self) -> dict | None:
        """The meta controller's analyzers as it holds them, to edit; None with none."""
        try:
            got = self.analyzers()
        except Exception:  # noqa: BLE001 — no meta controller yet: none of its analyzers
            return None
        return got if isinstance(got, dict) else None

    def _meta(self) -> dict:
        held = self._held()
        return copy.deepcopy(held) if held is not None else {}

    def _outputs(self) -> list[dict]:
        """The meta controller's own devices (`outputs`), as entries; none with none."""
        if self.outputs is None:
            return []
        try:
            return [dict(e) for e in self.outputs()]
        except Exception:  # noqa: BLE001 — no meta controller yet: none of its outputs
            return []

    def look(self) -> bool:
        now = (self._meta(), self._outputs())
        moved, self._had = now != self._had, now
        return self.detector.look() or moved

    def _listed(self, meta: dict, outputs: list[dict]) -> list[dict]:
        """Every entry as it is now, before it is checked."""
        from . import groupmeta
        home = self.detector.home
        raw = [e for e in outputs if str(e.get("role")) not in meta]
        roles = {str(e.get("role")) for e in raw}
        raw += [{**devicesettings.over(home, {"role": role, "kind": kind, "enabled": True}), **over}
                for role, kind, *more in self.own if role not in roles
                for over in [more[0] if more else {}]]
        roles |= {e["role"] for e in raw}
        raw += [e for e in self.detector.entries if e["role"] not in roles]
        roles |= {e["role"] for e in raw}
        return raw + groupmeta.entries(meta, roles)

    def checked(self) -> tuple[list[dict], list[str], list[str]]:
        """(entries, problems, notes), each entry checked
        (`deviceentry.checked`)."""
        from . import deviceentry
        meta, outputs = self._meta(), self._outputs()
        self._had = (meta, outputs)
        home = self.detector.home
        base = home if home is not None else Path(".")
        added, why, said = deviceentry.checked(self._listed(meta, outputs), base)
        self.detector._told = len(self.detector.notes)
        return added, why, [*said, *self.detector.notes]

    @property
    def raw(self) -> list[dict]:
        """Every entry as it is now, an analyzer edit not yet relisted with it."""
        return [dict(e) for e in self._listed(self._meta(), self._outputs())]

    def is_on(self, role: str) -> bool:
        """Is `role`'s entry on (its ``enabled`` not false)? False for none."""
        e = next((e for e in self.raw if e.get("role") == role), None)
        return e is not None and e.get("enabled", True) is not False

    def update(self, role: str, **fields: Any) -> bool:
        """Analyzer `role`'s `fields` (its source, taps or name) set; False,
        nothing changed, for a role that is no analyzer of the meta controller."""
        from . import groupmeta
        held = self._held()
        if held is None or role not in held:
            return False
        held[role] = groupmeta.definition({**held[role], **fields})
        return True

    def hold(self, entry: dict) -> str:
        """Analyzer `entry` held by the meta controller under its role, which is
        returned; an entry of another kind is the catalog's (an interface is
        listed by the analyzers that tap it), and only its role is returned."""
        from . import groupmeta
        role = str(entry["role"])
        held = self._held()
        if held is not None and entry.get("kind") == "analyzer":
            held[role] = groupmeta.definition(entry)
        return role

    def remove_many(self, roles: Iterable[str]) -> list[str]:
        """The meta controller's analyzers of `roles` let go; the roles that went,
        an interface of `roles` among them once no analyzer left taps it."""
        held = self._held()
        if held is None:
            return []
        asked = list(dict.fromkeys(roles))
        tapped = {str(d.get("source")) for d in held.values()}
        dropped = {r for r in asked if held.pop(r, None) is not None}
        left = {str(d.get("source")) for d in held.values()}
        return [r for r in asked if r in dropped or (r in tapped and r not in left)]

    def fresh_notes(self) -> list[str]:
        """What detection found to say since it was last asked (here or by `checked`)."""
        notes = self.detector.notes
        fresh, self.detector._told = notes[self.detector._told:], len(notes)
        return list(fresh)


def sink_ports(entries: Iterable[dict]) -> list[str]:
    """The MIDI port names sinks' entries give (a bridge's, a midi-out's)."""
    return [str(e[k]) for e in entries if e.get("kind") not in DETECTED
            for k in SINK_KEYS if e.get(k)]
