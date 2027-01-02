"""The device registry: every input or output the meta controller has,
detected, the app's own or the meta controller's (`detected.DeviceSet`), opened behind its own entry,
polled in order each frame, and closed in one list.

A *device* is anything that satisfies the `Device` protocol below:
`open()`, `poll(dt, now)`, `close()`, a `status` for the SYSTEM page, a
`role`, its `sources` (the ports it publishes), `feed(sources)` (the
shared `routing_sources.Sources`),
`learn(learn)` and `wants` (what a Learn can arm it for). The inputs
are devices: `MidiDevice` — one per MIDI entry, each with its own
`profile` (`apc40`, `generic`) and its own rows (`cc@<role>:…` for every
MIDI role but the first) —, `PadDevice` (the gamepad: its rows, its axis
lanes and the sticks' default steering job) and the hands'
`hands.device.HandsDevice` (a thin wrapper over the liftable `HandsIO`);
the bridge is one device with both halves (`BridgeDevice`: its `ext` lanes
a source, its out half a sink) and a `midi-out` entry is a sink alone
(`MidiOutDevice`: the hands' DAW out is one, role `hands-daw`). Each owns
its adapter object (`io`: `midi.MidiIO`, `gamepad.Pad`, `hands.HandsIO`,
`bridge.Bridge`). This module is the one importer of every adapter
module, each imported lazily inside its device's `open`, so importing
`app` imports none of them (tests/host/test_boundary.py).

**Roles, not serials** (decision 11): an entry has a `role` — `apc40`,
`pad`, `leap`, `wand1` — the name the SYSTEM page, the notes and a MIDI
row's qualifier (``cc@launch:0:7``) use. A role contains no ``:``. **For
today's devices the role is not the scheme:** a loadable patch names a *scheme*
(`hand:right.roll`, `axis:LX`, `ext:3`, `cc:0:48`) and the device's
`schemes` tuple says which schemes its role publishes, so every existing
row is unchanged whatever the entry is called. A new device (OSC)
publishes under its role. Two enabled devices may not **feed** one
scheme: the sources hold one vector per fed scheme (`feeds`), so a second
pad (`axis`) or a second hands device (`hand`) is refused with a note
naming both roles (`RefusedDevice`); two MIDI desks of different roles
feed nothing (their messages are rows) and are both accepted — an
unqualified MIDI row is the first MIDI role's (`midi_roles`), the second
desk's rows carry its role. One role, one entry (config drops a
duplicate role).

**Schemes from the registry:** which schemes are continuous, and in
what order a page offers them, is `continuous_schemes` (the analyzer's
`lane` and the LFOs' `lfo` first, then each device's `feeds`); which a
device delivers as rows is `row_schemes`; what a Learn can be armed for is
`wants`. The Router and the Learn are handed this object as an argument
(`Router.use`, `Learn.devices`): routing and learn import nothing from
here.

**Two signal kinds** (decision 13): a port is a *value* (an axis, a
fader, a lane) or a *trigger* (a hit, a button, a pad — with a velocity
when the device sends one). Discrete controls stay scene-setters: a
device delivers them as rows through the table (`Router.pad`,
`MidiIO._handle`), never as a feed. A device may expose `layers`
(decision 14: the APC40 as two nodes): the first MIDI role's
desk has two, the patch layer and SHIFT's global one.

**The frame.** `DeviceRegistry.poll` runs in the scene-setter slot
(after the key rows, before the macros and undo): each device is polled,
offered to an armed Learn, then delivers its rows. `feed` runs in the
feed slot (after the analyzer's lanes, before the LFOs and the pass):
each device publishes its vectors. `send` runs after `reg.apply`: the
sinks. One device's exception never stops the frame: it is recorded
on the device (`status = "error: …"`) and on the registry (`error`, the
red banner), and the next device runs.

**Coming and going — whose job reconnect is.** The registry retries a
device whose `open()` *raised*: `error: …`, said once (stderr and the
config notes), opened again on the `Ports` schedule (midiports.py: every 2 s
five times, then every 10 s). A device whose `open()` returned but whose
hardware is not there reports `lost` and **reconnects itself** on its own
schedule — today's adapters do (`midiports.Ports.retry`, the pad's GLFW poll
and USB rescan, the hands' Leap thread and DAW port), and any new
device must too; the registry never closes or reopens a `lost` device
(a `Ports` of its own inside `poll` is the pattern). The registry asks the list
(`detected.DeviceSet`) every `WATCH_FRAMES` frames
whether it changed, closing what left and opening what arrived; a bad list is a note
and the old one stands.

**Sinks.** A sink takes values *out* of the app: a device's
`sinks` are its sink ports (a `Port` whose `scheme` is the device's role and
whose `name` is the channel, so its `address` is ``<role>:<channel>`` —
``bridge:3``), and its `send(reg, audio)` runs in the slot after
`reg.apply`, reading **effective** values. What a sink sends is the
meta controller's *sink rows* (routing.py, `SINK_OP`): a `Binding` from a param
(``param:<id>``) or an analyzer's lane (``lane@<id>:<i>``, ``lane@<id>:*``) to a sink port, in
`meta.desk` (sinks are meta controller), made by the param
menu's "Learn sink ▸ <role>:<channel>" (learn.Learn.learn_sink) — the same
table and Learn as a hand routed to a param, with no referee (a sink row is
not a performer). An entry's `send` list (the bridge's) becomes its
rows once, the first launch it is on with none (`DeviceRegistry`'s
`_seed_sinks`, one note). The SYSTEM line of a sink says how many rows it
sends (``n sinks``) before its last message.
"""

from __future__ import annotations

import functools
import math
import sys
import time
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import numpy as np

from . import bodytrack, crops, skeleton, tones
from .pads.models import PLAYER_LIGHTS
from .people import Person
from .people import first as first_person
from .players import THERE, UNLISTED, UNPLUGGED

# the open-retry schedule — midiports.Ports' (RECONNECT_S, RECONNECT_FAST,
# RECONNECT_SLOW_S), restated here because midi is imported only behind
# a device's entry; tests/devices/test_one_device_fails_alone.py holds the two equal
RETRY_S = 2.0
RETRY_FAST = 5
RETRY_SLOW_S = 10.0
WATCH_FRAMES = 30        # the device set is asked this often whether it moved (as the shaders are)
REOPEN_S = 3.0           # a device reopened while connected: longer than one `RETRY_S` to find it
STATUSES = ("connected", "lost", "off")     # …and "error: <why>"
# fed by the LFOs, the envelopes and the sequencer, not a device (an
# analyzer is a device: its lanes are ``lane@<id>``)
BUILTIN_SCHEMES = ("lfo", "env", "seq")
# the tempo clock's lanes (`modspec.CLOCK_SCHEME`, restated)
CLOCK_SCHEME = "tempo.clock"
# the schemes no device feeds, which `wants` never names — the
# built-in lanes, the clock's, the modifiers' outputs (modifiers.SCHEME, restated: this
# module imports nothing of the app at its top) and the keyboard
NO_DEVICE_SCHEMES = (*BUILTIN_SCHEMES, CLOCK_SCHEME, "mod", "key")
# a role-less row's role when no listed device publishes its scheme: the
# meta controller's usual name for the kind behind it; a
# scheme not here is a role of its own (an OSC device's scheme is its
# role). graphview reads it from here: the placeholder node keeps its words
SCHEME_ROLE = {"hand": "leap", "hands": "leap", "axis": "pad", "pair": "pad", "pad": "pad",
               "hat": "pad",
               "touch": "pad", "motion": "pad",
               "cc": "apc40", "note": "apc40", "pitch": "apc40"}


def retry_after(misses: int) -> float:
    """Seconds until the next try to open a device, after `misses` tries
    in a row that failed — midiports.retry_after's schedule."""
    return RETRY_S if misses <= RETRY_FAST else RETRY_SLOW_S


@dataclass(frozen=True)
class Port:
    """One source (or one sink) a device publishes — what the
    node editor draws a device from, so there is no second
    description of it. `scheme` is the Router scheme the port lives under
    (`hand`, `axis`, `cc`), `name` the address after it (``right.roll``,
    ``LX``, ``0:48``), and `address` the row's source string,
    ``scheme:name`` — a cable can be built from a port. `kind` is
    ``value`` or ``trigger`` — or ``cloud`` (a `PointCloud`
    the device publishes on the registry, `DeviceRegistry.clouds`, never
    through the Router; its scheme is ``cloud``); `rest` where a value idles; `bipolar` a
    value centred on its rest; `velocity` a trigger that carries one;
    `group` folds a long list (the APC40's hundred controls); `layer` the
    device layer the port belongs to ("" = every layer). A *sink* port
    (`Device.sinks`) has the device's role as its `scheme`
    and a channel as its `name`, so its `address` is ``<role>:<channel>``
    — what a sink row targets."""

    name: str
    label: str
    kind: str = "value"
    rest: float = 0.0
    bipolar: bool = False
    velocity: bool = False
    group: str = ""
    layer: str = ""
    scheme: str = ""

    @property
    def address(self) -> str:
        """The source string a row names: ``scheme:name``."""
        return f"{self.scheme}:{self.name}" if self.scheme else self.name


@runtime_checkable
class Device(Protocol):
    """What the registry asks of a device. `role` names it on the SYSTEM
    page and in the notes; `kind` is its device entry's kind; `schemes`
    the Router keys it publishes under (a new device's is its role;
    today's keep the schemes their rows use) and `feeds` the subset it
    feeds continuous vectors under (the pad's `axis`, not its `pad` /
    `hat` rows; MIDI feeds nothing); `status` one of `connected`, `lost`,
    `off` or ``error: <why>``; `last` the last thing seen, for the status
    line. Reconnecting is the device's own job once `open` returned: a
    `lost` device looks for its hardware itself (as `midiports.Ports` does);
    the registry retries only an `open` that raised. `poll` reads the
    hardware and, for a scene-setting device, applies its rows; `learn`
    offers a moved axis or a pressed button to an armed Learn and says
    whether a press was the learn's; `act` delivers the rest of this
    frame's discrete controls as rows; `feed` publishes the continuous
    vectors, labels, rests, gates and names; `sinks` are the device's sink
    ports (``<role>:<channel>``) and `send` the sink half, after
    `reg.apply`. `targets` are the live objects the hot reloader re-classes.
    `wants` are what a Learn can be armed for and this device completes
    (``desk`` for MIDI, ``pad``, ``hand:left`` /
    ``hand:right``; a new device's role by default)."""

    role: str
    kind: str
    schemes: tuple[str, ...]
    feeds: tuple[str, ...]
    layers: tuple[str, ...]
    wants: tuple[str, ...]

    @property
    def status(self) -> str: ...

    @property
    def last(self) -> str: ...

    @property
    def sources(self) -> tuple[Port, ...]: ...

    @property
    def sinks(self) -> tuple[Port, ...]: ...

    def open(self) -> None: ...

    def poll(self, dt: float, now: float) -> None: ...

    def learn(self, learn) -> bool: ...

    def act(self, router) -> None: ...

    def feed(self, sources) -> None: ...

    def send(self, reg, analyzer) -> None: ...

    def close(self) -> None: ...

    def targets(self) -> list[tuple]: ...


@dataclass
class Context:
    """What the device factories need from the host, handed in once:
    the registry and the binding table (MIDI), the shared Learn, the
    audio engine (the bridge sends the analyzer's lanes), the hands setup,
    the config's notes list (an open that fails is said there) and the
    home (relative paths)."""

    reg: object | None = None
    table: object | None = None
    learn: object | None = None
    audio: object | None = None
    hand_settings: object | None = None
    notes: list[str] = field(default_factory=list)
    home: Path | None = None
    # the registry itself (set by `DeviceRegistry`): a sink that carries
    # another device's output (the hands' DAW messages) finds it by role
    devices: object | None = None
    # what the pad devices share (gamepad.Claims): which GLFW
    # joystick each reads, the pinned indices, the one USB reader's owner.
    # Made by the first pad that opens
    pads: object | None = None
    # the programs that read hardware (`sources.Hub`), which the control server
    # fills: a MIDI desk is one's; None: none is ever there
    sources: Any = None
    # who holds which controller (players.Players), which names a pad's
    # rows; None: every pad is its kind's primary or its role
    players: object | None = None
    # the host's door out, which a control client's ``quit`` asks
    # (`surface.wire.server`); None: no client can stop the engine
    quit: Any = None


class Base:
    """The protocol's defaults: a device that does nothing until a
    subclass says otherwise. `entry` is its checked device entry,
    `ctx` the host's `Context`; a shim built in a test over an adapter of
    its own passes `io` and needs neither."""

    kind = ""
    # the kind as the SYSTEM page's tiles name it; "" names it by `kind` itself
    kind_words = ""
    schemes: tuple[str, ...] = ()
    feeds: tuple[str, ...] = ()
    layers: tuple[str, ...] = ()
    # may several entries of this kind be enabled at once? A repeatable
    # kind's first enabled entry (`primaries`) publishes its schemes bare;
    # each later one publishes them under its role (``axis@p2``, `qualify`),
    # so no two feed one Router key. A kind that is not repeatable refuses
    # a second entry that would feed a scheme already fed
    repeatable = False
    # the device's qualifier: "" for its kind's primary, else its role
    qualifier = ""
    # is it a controller a player holds (one that feeds or has rows)? An
    # analyzer is not: its lanes are the meta controller's, nobody's
    controller = True
    # which deck this controller is on (`pointer.Pointer`); None,
    # no meta controller yet: `ctx`'s registry and table, and the frame's router
    pointer = None
    panel_pointer = None        # …and the panel's, whose deck an armed Learn is on

    def __init__(self, role: str, entry: dict | None = None, ctx: Context | None = None, *,
                 io=None):
        self.role = role
        self.entry = dict(entry or {})
        self.ctx = ctx if ctx is not None else Context()
        self.io = io
        self.error = ""          # the last exception, as `status` says it

    def point(self, pointer, panel=None) -> None:
        """This controller's own pointer, and the panel's for what follows
        the panel (the learn); handed on to an adapter that reads a deck."""
        self.pointer, self.panel_pointer = pointer, panel
        # a device that is its own adapter (a live media kind once open:
        # `LiveKind.open` sets io to self) has nothing to hand on to —
        # calling its own point again would recurse without end
        point = getattr(type(self.io), "point", None) if self.io is not self else None
        if point is not None:
            point(self.io, pointer, panel)

    @property
    def reg(self):
        """The registry of the deck this controller is on."""
        p = self.pointer
        return p.deck.reg if p is not None else self.ctx.reg

    @property
    def table(self):
        """The binding table of the deck this controller is on."""
        p = self.pointer
        return p.deck.table if p is not None else self.ctx.table

    @property
    def deck(self):
        """The deck this controller is on, None with no meta controller."""
        return self.pointer.deck if self.pointer is not None else None

    @property
    def hand(self):
        """What this controller's writes go by, each a command (`surface.controller.Hand`)."""
        got = self.__dict__.get("_hand")
        if got is None:
            from .surface.controller import Bare, Hand
            got = self._hand = Hand(
                self.role, lambda: getattr(getattr(self.ctx.devices, "clients", None), "surface", None),
                Bare(lambda: self.reg, lambda: self.table, lambda: self.ctx.learn))
        return got

    def door(self, learn):
        """An armed Learn, as this controller completes it (`surface.controller.Door`)."""
        from .surface.controller import Door
        return Door(self.hand, learn, self.panel_pointer.deck if self.panel_pointer is not None else None)

    @property
    def status(self) -> str:
        if self.error:
            return f"error: {self.error}"
        return "connected" if self.io is not None else "lost"

    @property
    def last(self) -> str:
        return ""

    @property
    def sources(self) -> tuple[Port, ...]:
        return ()

    @property
    def sinks(self) -> tuple[Port, ...]:
        return ()

    def open(self) -> None:
        pass

    def poll(self, dt: float, now: float) -> None:
        pass

    def learn(self, learn) -> bool:
        return False

    def act(self, router) -> None:
        pass

    def feed(self, sources) -> None:
        pass

    def send(self, reg, analyzer) -> None:
        pass

    def close(self) -> None:
        io, self.io = self.io, None
        if io is not None and hasattr(io, "close"):
            io.close()
        hand = self.__dict__.pop("_hand", None)
        if hand is not None:
            hand.bye()

    def targets(self) -> list[tuple]:
        return []

    @property
    def wants(self) -> tuple[str, ...]:
        """A device that feeds can be armed for by its role; today's
        devices name theirs as a class tuple."""
        return (self.role,) if self.feeds else ()

    @property
    def rows(self) -> tuple[str, ...]:
        """The schemes this device delivers discrete rows under (the
        referee's `row_schemes`): its `schemes` less its `feeds` — the
        pad's `pad` / `hat`, MIDI's three. A device whose role is its
        scheme and which has both lanes and hits under it (OSC) says
        so itself."""
        return tuple(s for s in self.schemes if s not in self.feeds)

    def qualify(self, q: str) -> None:
        """Publish under the qualifier `q`: a repeatable
        kind's entry that is not its kind's primary — its `schemes`,
        `feeds` and `rows` become ``<scheme>@<role>``. "" leaves them bare."""
        self.qualifier = q
        if not q:
            return
        from .routing import qualified
        self.schemes = tuple(qualified(s, q) for s in self.schemes)
        self.feeds = tuple(qualified(s, q) for s in self.feeds)
        if "_rows" in self.__dict__:
            self._rows = tuple(qualified(s, q) for s in self._rows)

    @classmethod
    def publishes(cls, role: str, entry: dict | None = None
                  ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        """(schemes, feeds, rows) an entry of this kind under `role` would
        publish, before any device is made: what `make` checks a second
        feeder against and what an `off` entry still lists. Today's kinds
        keep their class tuples; a kind whose role is its scheme (OSC)
        overrides this."""
        return cls.schemes, cls.feeds, tuple(s for s in cls.schemes if s not in cls.feeds)

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.role} {self.status}>"


class OffDevice(Base):
    """A listed device whose entry says ``enabled = false``: on the SYSTEM
    page as `off`, never opened, its adapter module (midi, gamepad, bridge,
    the Leap SDK) never imported — only its device class is looked up
    (`kind_class`, which for the hands imports `hands.device`, a host
    wrapper that imports no adapter), for its schemes and wants."""

    def __init__(self, role: str, kind: str, entry: dict | None = None,
                 ctx: Context | None = None):
        super().__init__(role, entry, ctx)
        self.kind = kind
        cls = kind_class(kind)      # its kind's schemes, so a row naming it stays dormant, not unknown
        self._wants: tuple[str, ...] = ()
        self._rows: tuple[str, ...] = ()
        if cls is not None:
            self.schemes, self.feeds, self._rows = cls.publishes(role, self.entry)
            w = cls.__dict__.get("wants")
            self._wants = w if isinstance(w, tuple) else ((role,) if self.feeds else ())
            self._wants_for = getattr(cls, "wants_for", None)    # a kind whose wants
                                                                 # follow its qualifier

    @property
    def wants(self) -> tuple[str, ...]:
        """Its kind's: a meta controller that lists a device, off or not, can arm a
        learn for it (it completes once the device is on)."""
        f = self.__dict__.get("_wants_for")
        return f(self.role, self.qualifier) if f is not None else self._wants

    @property
    def rows(self) -> tuple[str, ...]:
        """Its kind's, so a hit row in a loadable patch is not refused while the
        device is off."""
        return self._rows

    @property
    def status(self) -> str:
        return "off"


class UnknownDevice(Base):
    """An entry whose kind the registry does not know: an error line, so
    a typo in an entry is seen, not silently ignored."""

    def __init__(self, role: str, kind: str, entry: dict | None = None,
                 ctx: Context | None = None):
        super().__init__(role, entry, ctx)
        self.kind = kind
        self.error = f"unknown kind {kind!r}"

    @property
    def wants(self) -> tuple[str, ...]:
        return ()


class RefusedDevice(Base):
    """An enabled entry that would feed a scheme an earlier enabled entry
    already feeds: never opened (two devices feeding one Router key would
    overwrite each other every frame), an error line naming the other
    role, as if ``enabled = false``."""

    def __init__(self, role: str, kind: str, scheme: str, other: str,
                 entry: dict | None = None, ctx: Context | None = None, *, why: str = ""):
        super().__init__(role, entry, ctx)
        self.kind = kind
        self.error = why or f"feeds {scheme!r}, which {other} already feeds — not opened"

    @property
    def wants(self) -> tuple[str, ...]:
        return ()


# ---- today's inputs as devices ----

MIDI_PROFILES = ("apc40", "ddj-flx4", "generic")    # midi.PROFILES' names (midi is imported lazily)


class MidiDevice(Base):
    """One MIDI controller: a `midi.MidiIO` over the source that reads it
    (`sources.Link`, named ``midi:<port>`` for the entry's `port`; `midisource`
    is the program) with the entry's
    `profile` (`apc40`, or `generic`: plain CC / note / pitch,
    no feedback) under this entry's role. Several may be listed: the first
    MIDI role's rows are unqualified,
    any other's carry its role (``cc@launch:0:7``) — `MidiIO.qualifier` —
    and each role has its own layer; the first role's desk has two, the
    patch layer and SHIFT's global one (`desk.shift`). Its rows are
    applied inside `poll` (a scene-setter), an armed desk Learn completed
    there too. A desk that is not plugged in, or whose source is not running, is
    `lost`; every light is redrawn when it comes."""

    kind = "midi"
    kind_words = "MIDI desk"
    schemes = ("cc", "note", "pitch")
    feeds = ()                  # MIDI is never a feed source: every message is a row
    wants = ("desk",)           # a knob or a button completes a desk learn

    @property
    def profile(self) -> str:
        return str(self.entry.get("profile") or "apc40")

    def open(self) -> None:
        if self.profile not in MIDI_PROFILES:
            raise ValueError(f"no MIDI profile {self.profile!r}; one of "
                             f"{', '.join(MIDI_PROFILES)}")
        from . import idle_lights, midi, sources
        e, c = self.entry, self.ctx
        # its source plays the animation; a bad `idle` is this entry's error line all the same
        idle = idle_lights.from_entry(e.get("idle"), default_set=midi.PROFILES[self.profile].IDLE_SET,
                                      start_watch=False)
        if idle is not None:
            idle.close()
        port = str(e.get("port") or midi.PROFILES[self.profile].PORT_MATCH or "")
        if not port:
            raise ValueError(f"the {self.profile} profile matches no port by itself — give the entry a `port`")
        hub = c.sources if c.sources is not None else sources.Hub()
        self.io = midi.MidiIO(self.reg, self.table, link=hub.link(f"midi:{port}"), profile=self.profile,
                              settings={"idle": e.get("idle")}, learner=c.learn, role=self.role,
                              surface=lambda: getattr(getattr(c.devices, "clients", None), "surface", None))
        if not hasattr(self.io.profile, "degrees_of_freedom"):
            from .desk_heard import HeardControls
            self.io.heard = HeardControls(port, c.home)

    def _primary(self) -> bool:
        table = self.table
        return table is None or table.is_primary(self.role)

    @property
    def qualifier(self) -> str:
        """What this desk's rows carry: "" for the first MIDI role, else
        its role (`Binding.midi_source`)."""
        return "" if self._primary() else self.role

    @property
    def layers(self) -> tuple[str, ...]:
        """The desk's layers (decision 14, one node per
        mode): the first MIDI role's APC40 has the patch layer and SHIFT's
        global one; any other desk has the patch layer only, with no latch of
        its own."""
        if self.profile == "apc40" and self._primary():
            return ("preset", "global")
        return ("preset",)

    @property
    def status(self) -> str:
        io = self.io
        if self.error or io is None:
            return super().status
        if io.error:
            return f"error: {io.error}"
        return "connected" if io.on else "lost"

    @property
    def last(self) -> str:
        """The port's name and this desk's binding count (what the old
        MIDI line showed), then the last message when one has come."""
        io = self.io
        if io is None or io.error or not io.on:
            return ""
        n = len(getattr(io, "bindings", ()) or ())
        head = f"{io.name}  ·  {n} binding{'' if n == 1 else 's'}"
        return f"{head}  ·  {io.last}" if io.last else head

    @property
    def sources(self) -> tuple[Port, ...]:
        """The profile's layout as ports (the APC40's controls; a generic
        desk knows none in advance), each addressed as this desk's rows
        name it — qualified for every MIDI role but the first."""
        io = self.io
        layout = getattr(getattr(io, "profile", None), "LAYOUT", None) if io is not None else None
        if not layout:
            return ()
        name = getattr(io.profile, "control_name", lambda s: None)
        q = self.qualifier
        out = []
        for c in layout:
            button = c.kind in ("button", "grid")
            scheme, _, rest = c.source.partition(":")
            out.append(Port(rest, name(c.source) or c.source,
                            kind="trigger" if button else "value",
                            velocity=button, group=c.kind,
                            scheme=f"{scheme}@{q}" if q else scheme))
        return tuple(out)

    def poll(self, dt: float, now: float) -> None:
        if self.io is not None:
            self.io.poll()

    def targets(self) -> list[tuple]:
        io = self.io
        if io is None:
            return []
        return [(io, "midi", "MidiIO"), (io.link, "sources", "Link")]


class PadDevice(Base):
    """The gamepad as a device: a `gamepad.Pad` polled each
    frame (it finds a pad itself — GLFW, then USB — so absent it is `lost`,
    never an error), offered to an armed Learn pad (`gamepad.learn_from`),
    then in `act` its rows delivered (`Router.pad`: the axis lanes fed —
    their names, labels and rests published by the pad, `gamepad.publish`
    — and the button and D-pad rows) and **the sticks' default steering
    job** run (`gamepad.steer`: each axis no
    route names, a relative move on the base, through the pad's feel).
    All in the scene-setter slot.

    Several at once: the kind is `repeatable`. The first
    enabled pad entry is the primary — its rows unqualified (``pad:S``,
    ``axis:LX``), the factory pad rows its, the
    sticks' steering job its alone; each later pad publishes under its
    role (``pad@p2:S``, ``axis@p2:LX``) and starts with no rows. Each
    reads its own controller (`gamepad.Pad.attach` on the registry's
    shared `Context.pads`): the next free one in list order
    (`padlink.PadHub`), or GLFW's ``joystick = n``. A
    second pad also arms a Learn by its role (`wants_for`).

    **Any controller, any role.** The entry's ``controller =``
    says which pads it may take (`pads.models.matches`: ``any``, a model
    such as ``edge``, a family ``sony`` / ``xbox``, a USB id), ``hid``
    whether Sony pads are read over hidapi (USB and Bluetooth: the
    touchpad, the motion sensors, the Edge's back and Fn buttons), and
    ``tape`` a recording to read instead. Two more schemes are fed beside
    ``axis`` — ``touch`` and ``motion`` (pads/gesture.py), None while the
    pad read has no touchpad or sensors — and a pad with outputs has
    **sink ports** (`SINKS`: the light bar, rumble, each trigger's
    resistance, the player and mic lights), each a channel a sink row
    sends a param or a lane to; with no row on a channel the pad shows
    its identity (``light =``, ``player =``, else one by its place in
    the list), so whoever holds it can tell which pad is theirs."""

    kind = "gamepad"
    schemes = ("axis", "pair", "pad", "hat", "touch", "motion")
    feeds = ("axis", "pair", "touch", "motion")
    XBOX_SCHEMES, XBOX_FEEDS = ("axis", "pair", "pad", "hat"), ("axis", "pair")

    @classmethod
    def schemes_for(cls, entry: dict | None) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """(schemes, feeds) an entry publishes: the touch and motion
        schemes only when it may read a pad that has them — ``hid`` on (or
        a tape) and ``controller =`` not an Xbox-only choice."""
        from .pads import models
        e = entry or {}
        spec = models.parse_spec(e.get("controller", "any")) or "any"
        if (e.get("tape") or (e.get("hid", True) and models.may_be_hid(spec))):
            return cls.schemes, cls.feeds
        return cls.XBOX_SCHEMES, cls.XBOX_FEEDS

    @classmethod
    def publishes(cls, role: str, entry: dict | None = None):
        schemes, feeds = cls.schemes_for(entry)
        return schemes, feeds, tuple(s for s in schemes if s not in feeds)

    @staticmethod
    def wants_for(role: str, qualifier: str) -> tuple[str, ...]:
        """``pad`` — Learn pad, completed by whichever pad moves — and, for
        a pad other than the primary, its role too: "Learn
        p2" on a param's menu completes only from that pad, so a second
        pad can be learned onto while the first is not plugged in. Its
        qualifier, which is what its rows say (a player's name)."""
        return ("pad", "pair", "pair (spring)", qualifier) if qualifier else (
            "pad", "pair", "pair (spring)")

    @property
    def wants(self) -> tuple[str, ...]:
        return self.wants_for(self.role, self.qualifier)
    repeatable = True

    def __init__(self, role: str, entry: dict | None = None, ctx: Context | None = None, *,
                 io=None):
        super().__init__(role, entry, ctx, io=io)
        self.schemes, self.feeds = self.schemes_for(self.entry)
        self._taken = False      # this frame's press completed a learn
        self._dt = 0.0
        self._dialed: set[str] = set()   # the sticks a route reads as a dial (last `act`)

    @property
    def joystick(self) -> int | None:
        """The entry's pinned GLFW index (``joystick = n``, 0-based; config
        checks it), or None: the next free one."""
        j = self.entry.get("joystick")
        return j if isinstance(j, int) and not isinstance(j, bool) and j >= 0 else None

    def open(self) -> None:
        from .gamepad import Claims, Pad
        from .padlink import PadHub
        self.io = Pad(usb=bool(self.entry.get("usb", True)), at=str(self.entry.get("at", "")))
        # which controllers it may take, the hid road, a tape
        tape = self.entry.get("tape")
        self.io.hid = bool(self.entry.get("hid", True))
        self.io.controller = str(self.entry.get("controller", "any") or "any")
        self.io.tape = tape if isinstance(tape, str) and tape else None
        claims = getattr(self.ctx, "pads", None)
        if claims is None:
            claims = self.ctx.pads = Claims()
        if claims.hub is None:
            claims.hub = PadHub(self.ctx.sources)
        if hasattr(self.io, "attach"):
            self.io.attach(claims, self.role, self.joystick)
        self.io.open()

    @property
    def status(self) -> str:
        io = self.io
        if self.error or io is None:
            return super().status
        return "connected" if io.on else "lost"

    @property
    def last(self) -> str:
        """Where the pad reads from — ``glfw 1`` (the GLFW joystick index,
        so two pads are told apart) or ``usb: <name>`` — and,
        while lost, why: a pinned index waited for, or the program's note."""
        io = self.io
        if io is None:
            return ""
        reader = getattr(io, "hid_pad", None)
        if io.on:
            name, key = getattr(reader, "name", ""), getattr(reader, "key", "")
            if io.source in ("hid", "tape"):
                # which pad, how it is linked, its battery
                model = getattr(getattr(io, "model", None), "name", "") or "pad"
                link = getattr(io, "link", "") or io.source
                head = f"{io.source}: {model} ({link})"
                bat = getattr(getattr(io, "report", None), "battery", -1)
                if isinstance(bat, int) and bat >= 0:
                    head += f"  ·  battery {min(100, bat * 10)} %"
            else:
                head = " ".join(w for w in (str(io.source), key) if w) + (f": {name}" if name else "")
            return head
        pin = getattr(io, "joystick", None)
        why = [f"waiting for joystick {pin}"] if pin is not None else []
        spec = getattr(io, "controller", "any") or "any"
        if spec != "any":
            why.append(f"waiting for {spec}")
        hub = getattr(getattr(io, "claims", None), "hub", None)
        why += [n for n in (getattr(io, "tape_note", "") or "",
                            getattr(hub, "note", "") or "") if n]
        return "  ·  ".join(why)

    @property
    def sources(self) -> tuple[Port, ...]:
        """The pad's fixed layout as ports, each addressed as this pad's
        rows name it — qualified for every pad but the primary
        (``axis@p2:LX``), as `MidiDevice.sources` does for a desk."""
        from . import gamepad as g
        from .pads import lanes, models
        q = self.qualifier

        def sc(s: str) -> str:
            return f"{s}@{q}" if q else s
        model = self.model

        def has(n: str) -> bool:      # a single Joy-Con has less than a face
            return model is None or model.has_control(n)
        axes = [Port(n, lb, rest=r, bipolar=n in g.STICKS,
                     group="sticks" if n in g.STICKS else "triggers", scheme=sc("axis"))
                for n, lb, r in zip(g.AXES, lanes.AXIS_LABELS, g.AXIS_RESTS, strict=True) if has(n)]
        pairs = [Port(f"{a}/{b}", models.pair_label(model, a, b), rest=0.5, bipolar=True,
                      group="pairs", scheme=sc(g.PAIR_SCHEME))
                 for a, b in models.natural_pairs(model)]
        named = dict(g.BUTTONS)
        if model is not None:
            named = {n: i for n, i in g.ALL_BUTTONS.items()
                     if (n in g.BUTTONS or (n == "TOUCH" and model.has("touch"))
                         or (n in ("LP", "RP") and model.has("back"))
                         or (n in ("LFN", "RFN") and model.has("fn"))) and has(n)}
        buttons = [Port(n, n, kind="trigger", group="buttons", scheme=sc("pad"))
                   for n in named]
        hats = [Port(n, f"D-pad {models.HAT_WORDS[n]}", kind="trigger", group="d-pad", scheme=sc("hat"))
                for n in g.HATS if has(f"{models.HAT_PREFIX}{n}")]
        extra: list[Port] = []
        from .pads import gesture as ge
        if model is not None and model.has("touch"):
            extra += [Port(n, lb, kind="trigger" if n in ge.TOUCH_TRIGGERS else "value",
                           rest=r, bipolar=n in ge.TOUCH_BIPOLAR, group="touchpad",
                           scheme=sc(g.TOUCH_SCHEME))
                      for n, lb, r in zip(ge.TOUCH_LANES, ge.TOUCH_LABELS, ge.TOUCH_RESTS,
                                          strict=True)]
        if model is not None and model.has("motion"):
            extra += [Port(n, lb, kind="trigger" if n in ge.MOTION_TRIGGERS else "value",
                           rest=r, bipolar=n in ge.MOTION_BIPOLAR, group="motion",
                           scheme=sc(g.MOTION_SCHEME))
                      for n, lb, r in zip(ge.MOTION_LANES, ge.MOTION_LABELS, ge.MOTION_RESTS,
                                          strict=True)]
        return tuple(axes + pairs + buttons + hats + extra)

    @property
    def model(self):
        """The pad's model: the one read now, else — while lost — the one
        ``controller =`` names (so GRAPH and the sink menu show an Edge's
        ports before it is switched on), else None (any pad: the Xbox face)."""
        from .pads import models
        io = self.io
        m = getattr(io, "model", None) if io is not None and getattr(io, "on", False) else None
        if models.is_model(m):
            return m
        spec = models.parse_spec(self.entry.get("controller", "any"))
        return models.MODELS.get(spec) if spec else None

    @property
    def sinks(self) -> tuple[Port, ...]:
        """The pad's outputs as sink ports, ``<role>:<channel>``
        — `SINKS` — when its model has them."""
        m = self.model
        if m is None or not m.outputs:
            return ()
        # the channels keep their numbers; a pad shows only those it has (a
        # Joy-Con: rumble and the player lights, no light bar)
        return tuple(Port(str(k), label, group="feedback", scheme=self.role)
                     for k, (key, label) in enumerate(SINKS) if SINK_CAP[key] in m.outputs)

    def send(self, reg, analyzer) -> None:
        """The sink rows on this pad's ports, read after `reg.apply`, as one
        `Effects` over the pad's identity (`pad_effects`), and over that,
        while output 1 is recorded, the recording's lights
        (`recording_effects`); the hid reader writes it only when it
        changed."""
        io = self.io
        if io is None or not getattr(io, "on", False) or not hasattr(io, "send_effects"):
            return
        from .pads import models
        m = getattr(io, "model", None)
        if not models.is_model(m) or not m.outputs:
            return
        table = self.table
        vals: dict[int, float] = {}
        if table is not None and hasattr(table, "sinks"):
            from .routing import sink_values
            vals = sink_values(table.sinks(self.role), reg, analyzer)
        effects = pad_effects(vals, self.identity)
        rec = reg.get(RECORD_PARAM) if reg is not None else None
        if rec is not None and rec.value:
            effects = recording_effects(effects, time.monotonic())
        io.send_effects(effects)

    @property
    def identity(self) -> tuple[tuple[int, int, int], int]:
        """(light colour, player number) with no sink row on them: the
        entry's ``light`` / ``player``, else by who holds the pad, else
        by its place among the pads (`PLAYER_LIGHTS`, as a PlayStation numbers
        its pads)."""
        place = 1
        claims = getattr(self.ctx, "pads", None)
        io = self.io
        if claims is not None and io is not None and io in getattr(claims, "order", ()):
            place = claims.order.index(io) + 1
        if (held_by := getattr(self.ctx, "players", None)) is not None:
            place = held_by.player_of(self.role).number     # its player, once there are
        rgb = _hex_rgb(self.entry.get("light"))
        if rgb is None:
            rgb = PLAYER_LIGHTS[(place - 1) % len(PLAYER_LIGHTS)]
        player = self.entry.get("player")
        if not isinstance(player, int) or isinstance(player, bool) or not 0 <= player <= 5:
            player = min(place, 5)
        return rgb, player

    def poll(self, dt: float, now: float) -> None:
        self._taken = False
        self._dt = dt
        if self.io is not None:
            self.io.dt_hint = dt       # the touch and motion lanes' time
            self.io.poll()
            # a pad reads the `Deck` it drives: that deck's dict, no copy (`params.declare_dial`)
            modes = getattr(self.reg, "dial_modes", None)
            if modes is not None:
                self.io.dial_modes = modes

    def learn(self, learn) -> bool:
        if self.io is None:
            return False
        from . import gamepad
        q = self.qualifier
        # a stick a route already reads as a dial learns its sectors (the
        # routes as the last frame's `act` saw them: Learn runs before it)
        dialed = self.__dict__.get("_dialed", set())
        # the buttons the totem holds while it reads this pad learn nothing
        # either (as their rows do not fire: `act`'s skip) — asked only
        # while a learn is armed
        learn = self.door(learn)
        skip = (self._totem_skip(self.reg if self.reg is not None
                                 else getattr(learn, "reg", None), self.io)
                if getattr(learn, "learning", None) is not None else frozenset())
        self._taken = bool(gamepad.learn_from(self.io, learn, role=q, dials=lambda: dialed,
                                              skip=skip)
                           if q else gamepad.learn_from(self.io, learn, dials=lambda: dialed,
                                                        skip=skip))
        return self._taken

    def act(self, router) -> None:
        """The pad's rows, then the sticks' steering job — on the registry
        of the deck it is on (`Base.reg`), else the router's. The steering
        job is one pad's on each deck (decision 24: defaults
        author no look; `steers`): another's unrouted axes do nothing."""
        self._router = router       # `close` lets go through it: no later frame will
        io = self.io
        if io is None:
            return
        q = self.qualifier
        # moved to another deck since last frame: that deck's
        # router lets go of this pad, as MIDI's `_follow_pointer` does
        was = self.__dict__.get("_acted_on")
        if was is not None and was is not router:
            was.pad_left(q)
        self._acted_on = router
        from . import gamepad, totem
        # the sticks a route reads as a dial, for the next frame's Learn
        # (gamepad.dialed); asked only while the pad is there, once a frame
        claimed = getattr(router, "claimed", None)     # duck-typed: a shim may have none
        reg = self.reg if self.reg is not None else getattr(router, "reg", None)
        hand = self.hand.on(self._deck_of(router, reg))
        skip = self._totem(io, reg, hand)
        model = getattr(io, "model", None)
        quiet = self.quiet_stick(model, reg, router)
        if quiet:
            skip = {**skip, "quiet": quiet}
        skip = {**skip, "hand": hand}
        if q:
            router.pad(io, buttons=not self._taken, role=q, **skip)
        else:
            router.pad(io, buttons=not self._taken, **skip)
        state = totem.state_of(reg)
        if totem.drives(state, self.role):
            totem.keep_turn(state, reg, hand)
        if io.on:
            axis = f"axis@{q}" if q else "axis"
            routed = (claimed(axis) or ()) if claimed is not None else ()
            self._dialed = gamepad.dialed(routed)
            if reg is not None and self.steers(router):
                got = getattr(reg, "get", None)
                chosen = getattr(got("world.sticks_target") if callable(got) else None,
                                 "value", None)
                gamepad.steer(io, router, reg, hand, self.__dict__.get("_dt", 0.0),
                              routed={*(set(routed) - quiet), *self._no_steering_job(model, reg)},
                              scheme=axis,
                              target=chosen if isinstance(chosen, str) and chosen
                              else gamepad.TARGET)

    def _deck_of(self, router, reg):
        """Where its writes land: the deck it is on (None: the surface's own), else what `router` has."""
        if self.deck is not None or self.reg is not None:
            return self.deck
        from .surface.controller import Bare
        return Bare(reg, getattr(router, "table", None))

    def steers(self, router) -> bool:
        """Is the steering job this pad's: the first pad listed on the deck it is on?
        So with every player on air it is the first pad's, as ever, and
        a player off air alone, or the only pad given to player 2, keeps a stick
        that orbits. With no pointer or no list: the primary's."""
        devs = getattr(self.ctx, "devices", None)
        if self.pointer is None or not hasattr(devs, "first_pad_on"):
            return not self.qualifier
        return devs.first_pad_on(router) is self

    def close(self) -> None:
        """The port shut, and what the pad's buttons held let go: a device gone
        has no `act`, so `Router.pad` never sees it off (a held BACK would go
        on committing into the base)."""
        lost = getattr(self.__dict__.pop("_router", None), "pad_lost", None)
        try:
            if lost is not None:            # duck-typed: a shim may have none
                lost(self.qualifier)
        finally:
            super().close()

    def feed(self, sources) -> None:
        """The pad's touch and motion lanes into the shared sources, in the feed slot like every device's lanes; its axis lanes
        are fed by `Router.pad`, in `act`, into the router's sources."""
        io = self.io
        if io is not None:
            self._feed_extras(sources, io, self.qualifier)

    def _totem(self, io, reg, hand) -> dict:
        """The totem and the poi experiments (totem.py, poi.py):
        while `totem.on` the first pad with motion sensors turns the shape,
        while `poi.on` it swings the shape as a poi's weight; the buttons
        each uses are held off the pad's rows (`Router.pad`'s `skip`).
        Nothing while both are off or the registry has neither. Each names
        the pad by this device's role (unique, "pad" for the first), not
        the router's qualifier ("" for the primary). The poi steps first,
        so a reset that fires both finds the pan the poi has let go of."""
        from . import poi, totem
        # duck-typed, not isinstance: a hot reload makes a new state class
        # the live state is not (yet) an instance of
        swing, state = poi.state_of(reg), totem.state_of(reg)
        dt = self.__dict__.get("_dt", 0.0)
        skip: frozenset = frozenset()
        if swing is not None and swing.on:
            poi.step(swing, io, reg, dt, self.role, hand=hand)
            if poi.drives(swing, self.role):
                skip |= poi.SKIP
        if state is not None and state.on:
            totem.step(state, io, reg, dt, self.role, hand=hand)
            if totem.drives(state, self.role):
                skip |= totem.skip_of(io)
        return {"skip": skip} if skip else {}

    def quiet_stick(self, model, reg, router=None, drawn=None) -> frozenset[int]:
        """The lanes a route lets go of, `totem.quiet_stick`: a Joy-Con's stick while it
        orbits, less the axes node mode holds, which the view leaves (`Router.claimed`), or
        the claim would be dead with the view orbiting under it. `router`, the deck it acts
        on (None: the last one, for the pad window). `drawn`, the deck whose rows are being
        asked about, when that is another (the window's panel may be looking elsewhere)."""
        from . import gamepad, totem
        router = router if router is not None else self.__dict__.get("_acted_on")
        steers = router is None or self.steers(router)
        if not totem.quiet_stick(model, reg, self.role, steers):
            return frozenset()
        return gamepad.left_stick_lanes() - self._node_lanes(drawn if drawn is not None else router)

    def _node_lanes(self, router) -> frozenset[int]:
        """The `axis` lanes node mode fills on this pad on `router`'s deck."""
        from . import gamepad
        rows = getattr(getattr(router, "table", None), "node_rows", None)
        if rows is None:
            return frozenset()
        return frozenset(gamepad.LANES.index(b.parts[0]) for b in rows(self.role)
                         if b.scheme == "axis")

    def _no_steering_job(self, model, reg) -> tuple[int, ...]:
        """The axes a pad with a layout of its own (a Joy-Con) keeps off the
        sticks' steering job (`gamepad.steer`), free for a learned route: its
        triggers always, and its stick while the totem reads this pad, whose
        gyro has the rotation."""
        from . import gamepad, totem
        if not totem.own_layout(model):
            return ()
        free = (gamepad.AX_LT, gamepad.AX_RT)
        if totem.reads_stick(model, reg, self.role):
            free += (gamepad.AX_LX, gamepad.AX_LY)
        return free

    def _totem_skip(self, reg, io) -> frozenset:
        """The buttons the totem and the poi hold off this pad this frame —
        as they will be once `act` has run their take-over (Learn runs
        first): none while each reads another pad, or is off."""
        from . import poi, routing, totem
        state = totem.state_of(reg)
        skip = totem.skip_of(io) if totem.will_drive(state, io, self.role) else frozenset()
        if poi.will_drive(poi.state_of(reg), io, self.role):
            skip |= poi.SKIP
        return skip | routing.layout_of(getattr(io, "model", None)).sources

    def _feed_extras(self, sources, io, q: str) -> None:
        """The ``touch`` and ``motion`` lanes: their names,
        labels, rests, kinds and gates published once per scheme, then this
        frame's vector — None while the pad read has neither, so their
        routes let go. Sources without `feed` (a shim) are left alone."""
        from .pads import models
        model = getattr(io, "model", None)
        if not hasattr(sources, "feed") or not (
                models.is_model(model) or self.__dict__.get("_fed_extras")):
            return                     # an Xbox pad (or a shim) feeds no extra scheme
        from . import gamepad as g
        from .pads import gesture as ge
        from .routing import qualified
        self._fed_extras = models.is_model(model) and (
            model.has("touch") or model.has("motion"))
        for scheme, lanes, labels, rests, triggers, gates, read in (
                (g.TOUCH_SCHEME, ge.TOUCH_LANES, ge.TOUCH_LABELS, ge.TOUCH_RESTS,
                 ge.TOUCH_TRIGGERS, ge.TOUCH_GATES, getattr(io, "touch_lanes", None)),
                (g.MOTION_SCHEME, ge.MOTION_LANES, ge.MOTION_LABELS, ge.MOTION_RESTS,
                 ge.MOTION_TRIGGERS, (), getattr(io, "motion_lanes", None))):
            sc = qualified(scheme, q)
            names = getattr(sources, "names", None)
            if isinstance(names, dict) and sc not in names:
                sources.names[sc] = {n: i for i, n in enumerate(lanes)}
                sources.labels[sc] = list(labels)
                sources.rests[sc] = list(rests)
                kinds = getattr(sources, "lane_kinds", None)
                if isinstance(kinds, dict):
                    kinds[sc] = ["trigger" if n in triggers else "value" for n in lanes]
                gate_d = getattr(sources, "gates", None)
                if isinstance(gate_d, dict) and gates:
                    gate_d[sc] = [(lanes.index(n), labels[lanes.index(n)]) for n in gates]
            sources.feed(sc, read() if read is not None else None)

    def targets(self) -> list[tuple]:
        return [(self.io, "gamepad", "Pad")] if self.io is not None else []


# ---- the pad's outputs ----

# a pad's sink channels, in order: (key, label) — `pad_effects` reads them
SINKS = (
    ("light.hue", "light bar hue"),
    ("light.level", "light bar level"),
    ("light.white", "light bar whiteness"),
    ("rumble.low", "rumble, heavy motor"),
    ("rumble.high", "rumble, light motor"),
    ("trigger.left", "left trigger resistance"),
    ("trigger.right", "right trigger resistance"),
    ("players", "player lights"),
    ("mic", "mic light"),
)
SINK_CHANNEL = {key: k for k, (key, _) in enumerate(SINKS)}
# which output cap (models.OUTPUT_CAPS) each channel needs
SINK_CAP = {"light.hue": "light", "light.level": "light", "light.white": "light",
            "rumble.low": "rumble", "rumble.high": "rumble",
            "trigger.left": "triggers", "trigger.right": "triggers",
            "players": "players", "mic": "mic"}
TRIGGER_START = 0.15     # where a sink's resistance starts in the trigger's travel


def _hex_rgb(v) -> tuple[int, int, int] | None:
    """``"#ff8800"`` (or ``"ff8800"``) as (r, g, b); None for anything else."""
    if not isinstance(v, str):
        return None
    h = v.strip().lstrip("#")
    if len(h) != 6:
        return None
    try:
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None
    return r, g, b


def pad_effects(vals: dict[int, float], identity) -> object:
    """One frame's sink readings (channel → u, `routing.sink_values`) as
    the pad's `sony.Effects`: a channel no row sends keeps the identity —
    its colour at full level, its player number lit, no rumble, the
    triggers free. Hue with no whiteness is the full colour; the player
    lights read as a meter (u × 5 lit from the left)."""
    import colorsys

    from .pads import sony
    rgb, player = identity

    def ch(key: str) -> float | None:
        v = vals.get(SINK_CHANNEL[key])
        return None if v is None or not math.isfinite(v) else min(1.0, max(0.0, float(v)))
    level = ch("light.level")
    level = 1.0 if level is None else level
    hue, white = ch("light.hue"), ch("light.white")
    if hue is not None or white is not None:
        h0, s0, _ = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
        h = h0 if hue is None else hue
        sat = s0 if white is None else 1.0 - white
        rgb = colorsys.hsv_to_rgb(h, sat, 1.0)
        rgb = tuple(round(c * 255) for c in rgb)
    light = tuple(round(c * level) for c in rgb)
    meter = ch("players")
    if meter is None:
        players = sony.player_bits(player)
    else:
        n = round(meter * 5)
        players = (1 << n) - 1
    mic = ch("mic")

    def trig(key: str) -> sony.Trigger:
        u = ch(key)
        if not u:
            return sony.Trigger()
        return sony.Trigger("resist", start=TRIGGER_START, strength=u)
    return sony.Effects(light=light, players=players,
                        mic=0 if mic is None or mic < 0.5 else 1,
                        rumble_low=ch("rumble.low") or 0.0,
                        rumble_high=ch("rumble.high") or 0.0,
                        left=trig("trigger.left"), right=trig("trigger.right"))


# while output 1 is recorded (media/record.py's `record.on`) a pad with a
# light bar says so: the bar blinks red, full then dim
RECORD_PARAM = "record.on"
RECORD_LIGHT = (255, 0, 0)
RECORD_DIM = 0.2         # the blink's low half, of the full red
RECORD_BLINK_S = 1.0     # one blink, full then dim


def recording_effects(effects, now: float):
    """`effects` as a pad shows them while the app records, at `now`
    (seconds, any steady clock): the light bar red in place of its colour,
    full for the first half of each `RECORD_BLINK_S` and dim for the
    second. Everything else is left as it is."""
    full = (now % RECORD_BLINK_S) < RECORD_BLINK_S / 2
    k = 1.0 if full else RECORD_DIM
    return replace(effects, light=tuple(round(c * k) for c in RECORD_LIGHT))


class BridgeDevice(Base):
    """`bridge.Bridge` as one device with two halves: its
    ports looked for again in `poll`; the inbound lanes fed as ``ext``,
    with their labels and rests, in the feed slot (`receive`, `publish`);
    and the out half a **sink** — in the slot after `reg.apply`, the
    meta controller's sink rows on this role (``param:shape.1.bright → bridge:3``,
    routing.sink_values) read as effective values and sent through the
    bridge's gate (`send_values`). With no binding table in the context (a
    bare shim) the out half sends the entry's `send` list, as a
    `Bridge` on its own does."""

    kind = "bridge"
    schemes = ("ext",)
    feeds = ("ext",)
    # it feeds `ext` but cannot complete a Learn (no `learn`), so it arms
    # none, as `MidiOutDevice`; an off bridge offers nothing either
    wants: tuple[str, ...] = ()

    def __init__(self, role: str, entry: dict | None = None, ctx: Context | None = None, *,
                 io=None, audio=None):
        super().__init__(role, entry, ctx, io=io)
        self.audio = audio if audio is not None else self.ctx.audio

    def open(self) -> None:
        from . import bridge
        self.io = bridge.Bridge(self.reg, self.entry, hub=self.ctx.sources)

    @property
    def status(self) -> str:
        io = self.io
        if self.error or io is None:
            return super().status
        if io.error:
            return f"error: {io.error}"
        return "connected" if io.on else "lost"

    @property
    def last(self) -> str:
        io = self.io
        if io is None or io.error or not io.on:
            return ""
        return f"{io.name}  ·  {io.encoding}, {io.room} lanes  ·  {io.sent} sent"

    @property
    def sources(self) -> tuple[Port, ...]:
        io = self.io
        n = int(io.decoder.n) if io is not None else int(self.entry.get("in_lanes", 0) or 0)
        return tuple(Port(str(i), f"ext {i}", group="ext", scheme="ext") for i in range(n))

    @property
    def sinks(self) -> tuple[Port, ...]:
        """The out half's lanes as sink ports, ``<role>:<k>`` for each lane
        the encoding has room for (pitch: from `channel` to 15; cc14: from
        `cc` to 31), labelled with the wire they go out on."""
        return _lane_sinks(self.role, self.io, self.entry)

    def poll(self, dt: float, now: float) -> None:
        if self.io is not None:
            self.io.reconnect()

    def feed(self, sources) -> None:
        if self.io is None:
            return
        self.io.receive(sources)
        self.io.publish(sources)

    def send(self, reg, analyzer) -> None:
        io = self.io
        if io is None:
            return
        table = self.table
        if table is None or not hasattr(table, "sinks"):
            io.transmit(analyzer)     # a bare shim: the old `send` list
            return
        from .routing import sink_values
        io.send_values(sink_values(table.sinks(self.role), reg, analyzer))

    def targets(self) -> list[tuple]:
        return [(self.io, "bridge", "Bridge")] if self.io is not None else []


# ---- the sinks: a device that only sends ----

def _lane_sinks(role: str, sender, entry: dict) -> tuple[Port, ...]:
    """A bridge-encoded output's lanes as sink ports, from the open
    adapter's encoding (`sender`: anything with encoding / channel / cc)
    or, before it opens, the entry's (the bridge's defaults in config.py otherwise)."""
    enc = str(getattr(sender, "encoding", None) or entry.get("encoding") or "pitch")
    ch = int(getattr(sender, "channel", entry.get("channel", 0)) or 0)
    cc = int(getattr(sender, "cc", entry.get("cc", 16)) or 0)
    if enc == "pitch":
        wire = [f"pitch ch{ch + k + 1}" for k in range(max(0, 16 - ch))]
    else:
        wire = [f"cc {cc + k}/{cc + k + 32} ch{ch + 1}" for k in range(max(0, 32 - cc))]
    return tuple(Port(str(k), w, group="sink", scheme=role)
                 for k, w in enumerate(wire))


class MidiOutDevice(Base):
    """A MIDI output as a sink (`kind = "midi-out"`): a port
    found by `port` (a substring of an existing one, else a virtual port
    of that name unless ``virtual = false``; `bridge.OutPort`, looked for
    again on midiports.Ports' schedule when it goes), carrying

      * the DAW messages of the hands device whose role `carries` names —
        what `HandsIO.carry` sends: the
        `hands-daw` entry the hands' `out` setting becomes at load
        (config.py). When the port comes back after a gap the DAW is
        brought up to date (`HandsIO.resync`) before the hands' frame runs;
      * the meta controller's sink rows on this role, encoded like the bridge's
        lanes (`encoding`, `channel`, `cc`, `rate`; `bridge.Sender`).

    A `lost` port is looked for again in `poll` (the device's own job).
    Nothing here feeds; it publishes no sources."""

    kind = "midi-out"
    schemes: tuple[str, ...] = ()
    feeds: tuple[str, ...] = ()
    wants: tuple[str, ...] = ()

    def __init__(self, role: str, entry: dict | None = None, ctx: Context | None = None, *,
                 io=None, sender=None):
        super().__init__(role, entry, ctx, io=io)
        self.sender = sender
        self._resync: list = []      # the carried DAW's notes, to go first after a reconnect
        self._last = ""

    @property
    def carries(self) -> str:
        return str(self.entry.get("carries") or "")

    def open(self) -> None:
        from . import bridge
        if self.sender is None:
            self.sender = bridge.Sender.of(self.entry, who=self.role)
        if self.io is None:
            port = str(self.entry.get("port") or "")
            if not port:
                raise ValueError("a midi-out entry needs a port (a name, or part of one)")
            self.io = bridge.OutPort(port, virtual=self.entry.get("virtual", True) is not False,
                                     who=self.role)
            self.io.open()

    @property
    def status(self) -> str:
        io = self.io
        if self.error or io is None:
            return super().status
        return "connected" if io.on else "lost"

    @property
    def last(self) -> str:
        io = self.io
        if io is None:
            return ""
        parts = [io.name] if io.on else ([io.error] if io.error else [])
        if self.carries:
            parts.append(f"{self.carries}'s DAW out")
        if self._last:
            parts.append(self._last)
        return "  ·  ".join(p for p in parts if p)

    @property
    def sinks(self) -> tuple[Port, ...]:
        return _lane_sinks(self.role, self.sender, self.entry)

    def _carried(self):
        """The `HandsIO` (anything with `carry` and `resync`) of the
        device `carries` names, while it is open; None otherwise."""
        reg = self.ctx.devices
        if not self.carries or reg is None:
            return None
        d = reg.get(self.carries) if hasattr(reg, "get") else None
        io = getattr(d, "io", None)
        return io if hasattr(io, "carry") else None

    def poll(self, dt: float, now: float) -> None:
        io = self.io
        if io is None or not io.retry():
            return
        if self.sender is not None:
            self.sender.reset()                 # the far end starts blank: every lane again
        h = self._carried()
        if h is not None:                       # before the hands' frame: its axes resend now
            self._resync = h.resync()

    def _send(self, m) -> bool:
        io = self.io
        if io is None or not io.send(m):
            return False
        self._last = _said(m)
        return True

    def send(self, reg, analyzer) -> None:
        io = self.io
        if io is None:
            return
        resync, self._resync = self._resync, []
        for m in resync:
            if not self._send(m):
                break
        h = self._carried()
        if h is not None:
            h.carry(self._send, io.name, "" if io.on else io.error)
        table = self.table
        if self.sender is not None and table is not None and hasattr(table, "sinks"):
            rows = table.sinks(self.role)
            if rows and io.on:
                from .routing import sink_values
                for m in self.sender.messages(sink_values(rows, reg, analyzer)):
                    if not self._send(m):
                        break

    def targets(self) -> list[tuple]:
        return [(self.io, "bridge", "OutPort")] if self.io is not None else []


def _said(m) -> str:
    """A MIDI message in the SYSTEM line's words: "cc 102 = 64 ch16"."""
    t = getattr(m, "type", "")
    ch = f"ch{getattr(m, 'channel', 0) + 1}"
    if t == "control_change":
        return f"cc {m.control} = {m.value} {ch}"
    if t in ("note_on", "note_off"):
        return f"{t.replace('_', ' ')} {m.note} {ch}"
    if t == "pitchwheel":
        return f"pitch {m.pitch} {ch}"
    return str(t)


# ---- point clouds: the source type, its file, a recorded-cloud device ----

CLOUD_SCHEME = "cloud"          # a cloud is published as ``cloud:<role>`` (`DeviceRegistry.clouds`)
CLOUD_FILE_VERSION = 1


def _frozen(a, what: str, n: int | None = None) -> np.ndarray:
    """`a` as a read-only, C-contiguous (N, 3) float32 array — the layout a
    GPU vertex buffer takes as it is (``ctx.buffer(cloud.points)``). The
    caller's own array is never frozen: a copy is, when it would be."""
    out = np.ascontiguousarray(a, dtype=np.float32)
    if out.ndim != 2 or out.shape[1] != 3:
        raise ValueError(f"{what} must be N×3, not {out.shape}")
    if n is not None and out.shape[0] != n:
        raise ValueError(f"{what} has {out.shape[0]} rows for {n} points")
    if out is a and out.flags.writeable:
        out = out.copy()
    out.flags.writeable = False
    return out


@dataclass(frozen=True, eq=False)
class PointCloud:
    """One frame of a point-cloud source — not a scalar lane:
    a device publishes it on the registry under ``cloud:<role>``
    (`DeviceRegistry.clouds`), never through the Router, and the render
    graph's point-cloud geometry node draws it.

    `points` is N×3 float32, C-contiguous and read-only: a GPU-ready
    buffer (``ctx.buffer(cloud.points)`` uploads it as it is), in the
    publisher's own units — the recorded file's, or a sensor's metres.
    `t` is when the frame was published, on the frame's monotonic clock
    (the ``now`` the registry polls with); `frame` its id, counting up
    from 0 for as long as the device is open, so a reader uploads only
    when it moved (a skipped id: frames came faster than the app polled).
    `colors`, when the source has them, is N×3 float32 RGB in 0–1,
    read-only like `points`. `bounds` is the 2×3 float32 box
    ``[[xmin, ymin, zmin], [xmax, ymax, zmax]]`` — all zeros for an empty
    cloud — so a reader can frame the cloud without walking it."""

    points: np.ndarray
    t: float
    frame: int
    colors: np.ndarray | None = None
    bounds: np.ndarray = field(init=False, repr=False)

    def __post_init__(self):
        pts = _frozen(self.points, "points")
        object.__setattr__(self, "points", pts)
        if self.colors is not None:
            object.__setattr__(self, "colors", _frozen(self.colors, "colors", len(pts)))
        b = (np.stack([pts.min(axis=0), pts.max(axis=0)]) if len(pts)
             else np.zeros((2, 3))).astype(np.float32)
        b.flags.writeable = False
        object.__setattr__(self, "bounds", b)
        object.__setattr__(self, "t", float(self.t))
        object.__setattr__(self, "frame", int(self.frame))

    @property
    def n(self) -> int:
        """How many points."""
        return int(self.points.shape[0])

    def __repr__(self) -> str:
        return (f"PointCloud(n={self.n}, frame={self.frame}, t={self.t:.3f}"
                f"{', colors' if self.colors is not None else ''})")


# a recording's `view`: how its clouds were made from its depth pictures
# (`kinect.deproject`), in this order — focal length (px), the full
# picture's width and height (px), `centre` (m), `mirror` (0 or 1), `step`
CLOUD_VIEW_KEYS = ("focal", "width", "height", "centre", "mirror", "step")


@dataclass(frozen=True)
class CloudFile:
    """A recorded point-cloud sequence as `read_clouds` gives it: `rate`
    frames per second, `offsets` (F + 1) into the concatenated `points`
    (and `colors`, or None), so frames may differ in size. A recording
    from a depth sensor may also hold each frame's depth picture (`depth`,
    F×h×w uint16 millimetres, at any fraction of the full picture), how the
    clouds were made from them (`view`, `CLOUD_VIEW_KEYS` → value) and the
    accelerometer's reading per frame (`accel`, F×3 m/s², NaN where none)."""

    points: np.ndarray
    offsets: np.ndarray
    rate: float
    colors: np.ndarray | None = None
    depth: np.ndarray | None = None
    view: dict | None = None
    accel: np.ndarray | None = None

    def __len__(self) -> int:
        return len(self.offsets) - 1

    def frame(self, i: int) -> tuple[np.ndarray, np.ndarray | None]:
        """Frame `i`'s points (and colours, or None) — read-only views."""
        a, b = int(self.offsets[i]), int(self.offsets[i + 1])
        return self.points[a:b], (None if self.colors is None else self.colors[a:b])

    def picture(self, i: int) -> np.ndarray | None:
        """Frame `i`'s depth picture (read-only), or None when not recorded."""
        return None if self.depth is None else self.depth[i]

    def gravity(self, i: int) -> tuple[float, float, float] | None:
        """Frame `i`'s accelerometer reading, or None when not recorded."""
        if self.accel is None or not np.isfinite(self.accel[i]).all():
            return None
        x, y, z = (float(v) for v in self.accel[i])
        return x, y, z


def write_clouds(path: Path | str, frames, rate: float, colors=None, *, depth=None,
                 view: dict | None = None, accel=None) -> Path:
    """A point-cloud sequence to `path` (.npz, version 1): `frames` a list
    of N×3 arrays (N may differ per frame), `colors` None or one N×3 RGB
    0–1 array per frame. The file holds ``version`` (1), ``rate`` (frames
    per second), ``offsets`` (int64, F + 1: frame i is
    ``points[offsets[i]:offsets[i + 1]]``), ``points`` (float32, M×3,
    every frame concatenated) and, when given, ``colors`` (float32, M×3)
    — plain numpy, so a recorder in any tool can write one.

    A depth sensor's recording may add ``depth`` (one h×w uint16 picture
    a frame, all the same size), ``view`` (float64, `CLOUD_VIEW_KEYS` in
    order; needs `depth`) and ``accel`` (float64 F×3, a frame's None as
    NaN). A reader that knows none of them plays the points as before."""
    pts = [np.asarray(f, dtype=np.float32).reshape(-1, 3) for f in frames]
    if not pts:
        raise ValueError("a cloud file needs at least one frame")
    if isinstance(rate, bool) or not isinstance(rate, int | float) or not rate > 0:
        raise ValueError(f"rate = {rate!r} is not a positive number of frames per second")
    offsets = np.zeros(len(pts) + 1, np.int64)
    offsets[1:] = np.cumsum([len(f) for f in pts])
    data = {"version": np.int64(CLOUD_FILE_VERSION), "rate": np.float64(rate),
            "offsets": offsets, "points": np.concatenate(pts)}
    if colors is not None:
        cols = [np.asarray(c, dtype=np.float32).reshape(-1, 3) for c in colors]
        if [len(c) for c in cols] != [len(f) for f in pts]:
            raise ValueError("colors must be one N×3 array per frame, N as its points")
        data["colors"] = np.concatenate(cols)
    if depth is not None:
        pics = np.stack([np.asarray(d) for d in depth])
        if pics.ndim != 3 or len(pics) != len(pts) or not np.issubdtype(pics.dtype, np.integer):
            raise ValueError("depth must be one h×w picture of whole millimetres per frame")
        data["depth"] = pics.astype(np.uint16)
        if view is not None:
            missing = [k for k in CLOUD_VIEW_KEYS if k not in view]
            if missing:
                raise ValueError(f"view lacks {', '.join(missing)}")
            data["view"] = np.array([float(view[k]) for k in CLOUD_VIEW_KEYS])
    elif view is not None:
        raise ValueError("a view says how depth pictures were made: give the depth too")
    if accel is not None:
        acc = np.array([(np.nan,) * 3 if a is None else a for a in accel], np.float64)
        if acc.shape != (len(pts), 3):
            raise ValueError("accel must be one (x, y, z) or None per frame")
        data["accel"] = acc
    path = Path(path)
    np.savez_compressed(path, **data)
    return path


def read_clouds(path: Path | str) -> CloudFile:
    """A sequence `write_clouds` wrote, checked: a missing key, a wrong
    shape, offsets that do not walk the points, or a version this build
    does not read is a ValueError naming it (the device's line says it)."""
    name = Path(path).name
    with np.load(Path(path), allow_pickle=False) as z:
        keys = set(z.files)
        for k in ("version", "rate", "offsets", "points"):
            if k not in keys:
                raise ValueError(f"{name}: no {k!r} — not a cloud file")
        version = int(z["version"])
        if version != CLOUD_FILE_VERSION:
            raise ValueError(f"{name}: cloud file version {version}; "
                             f"this build reads {CLOUD_FILE_VERSION}")
        rate = float(z["rate"])
        offsets = np.array(z["offsets"], dtype=np.int64)
        points = _frozen(z["points"], "points")
        colors = _frozen(z["colors"], "colors", len(points)) if "colors" in keys else None
        depth = np.array(z["depth"]) if "depth" in keys else None
        vrow = np.array(z["view"], np.float64) if "view" in keys else None
        accel = np.array(z["accel"], np.float64) if "accel" in keys else None
    if not (np.isfinite(rate) and rate > 0):
        raise ValueError(f"{name}: rate {rate} is not a positive number")
    if (offsets.ndim != 1 or len(offsets) < 2 or offsets[0] != 0
            or offsets[-1] != len(points) or np.any(np.diff(offsets) < 0)):
        raise ValueError(f"{name}: offsets do not walk the {len(points)} points")
    frames = len(offsets) - 1
    if depth is not None and (depth.ndim != 3 or len(depth) != frames or depth.dtype != np.uint16):
        raise ValueError(f"{name}: depth is not one uint16 picture a frame")
    if vrow is not None and (depth is None or vrow.shape != (len(CLOUD_VIEW_KEYS),)):
        raise ValueError(f"{name}: view is not {len(CLOUD_VIEW_KEYS)} numbers beside depth")
    if accel is not None and accel.shape != (frames, 3):
        raise ValueError(f"{name}: accel is not one reading a frame")
    for a in (offsets, depth, accel):
        if a is not None:
            a.flags.writeable = False
    view = None if vrow is None else dict(zip(CLOUD_VIEW_KEYS, (float(v) for v in vrow), strict=True))
    return CloudFile(points, offsets, rate, colors, depth, view, accel)


def recording_view(f: CloudFile) -> skeleton.View | None:
    """How a recording's clouds were made from its depth pictures, or None
    when it holds no view."""
    v = f.view
    if v is None:
        return None
    return skeleton.View(v["focal"], int(v["width"]), int(v["height"]), v["centre"],
                         bool(v["mirror"]), int(v["step"]))


def cropped(f: CloudFile, i: int, quads: tuple[crops.CropQuad, ...]
            ) -> tuple[np.ndarray, np.ndarray | None, np.ndarray | None]:
    """Frame `i`'s points, colours and depth picture with what `quads` hide
    taken out (`crops`): the points by their own rays, the picture's readings
    as no reading. As recorded when there are no quads or no view."""
    pts, cols = f.frame(i)
    depth = f.picture(i)
    view = recording_view(f)
    if not quads or view is None:
        return pts, cols, depth
    keep = crops.keep(view.sensor(pts), quads)
    pts = pts[keep]
    pts.flags.writeable = False
    if cols is not None:
        cols = cols[keep]
        cols.flags.writeable = False
    if depth is not None:
        lim = crops.limits(quads, view.focal, (depth.shape[0], depth.shape[1]),
                           (view.width, view.height))
        depth = crops.cut(depth, lim)
        depth.flags.writeable = False
    return pts, cols, depth


class CloudDevice(Base):
    """A recorded point cloud played back as a source, so the
    `PointCloud` type is exercised with no sensor (a live one: kinect.py).
    Its entry: `file` (a `write_clouds` .npz; a
    relative path is the home's), `rate` (frames per second; default the
    file's own), `loop` (default true: at the end it starts again; false
    holds the last frame). The on-air patch's crop quads for it (`set_crop`,
    as a Kinect's) cut its points and depth pictures as the live sensor's
    would be, on a recording with its view (which places them in the
    sensor's frame); on one without, they are not applied. It plays at its own rate against the frame's
    clock, whatever the app's frame rate: polled at `now`, it shows
    recorded frame ``floor((now − start) · rate)`` (mod the file's length
    when looping) and that count is the cloud's `frame` id. Its one port
    is ``cloud:<role>``; it feeds nothing to the Router and makes no rows:
    the cloud is on the registry (`DeviceRegistry.clouds`). `connected`
    while the file is loaded; a missing or bad file is ``error: …`` and
    the registry tries again on its schedule, so a file copied in later
    comes up with no relaunch."""

    kind = "cloud"

    def __init__(self, role: str, entry: dict | None = None, ctx: Context | None = None, *,
                 io=None):
        super().__init__(role, entry, ctx, io=io)
        self.cloud: PointCloud | None = None     # the frame published last; None until polled
        self._start: float | None = None
        self._crop: tuple[crops.CropQuad, ...] = ()
        self.tracker: bodytrack.BodyTracker | None = None

    @property
    def file(self) -> Path:
        """The entry's recording; a relative path is the home's."""
        name = self.entry.get("file")
        if not isinstance(name, str) or not name:
            raise ValueError('a cloud entry needs file = "<recording>.npz"')
        p = Path(name).expanduser()
        home = self.ctx.home
        return p if p.is_absolute() or home is None else Path(home) / p

    @property
    def rate(self) -> float:
        """The entry's `rate`, else the file's (frames per second); a bad
        `rate` is refused on open (an error line)."""
        r = self.entry.get("rate")
        if r is not None:
            return float(r)
        return float(self.io.rate) if self.io is not None else 0.0

    @property
    def loop(self) -> bool:
        return self.entry.get("loop", True) is not False

    def open(self) -> None:
        r = self.entry.get("rate")
        if r is not None and (isinstance(r, bool) or not isinstance(r, int | float)
                              or not (math.isfinite(r) and r > 0)):
            raise ValueError(f"rate = {r!r} is not a positive number of frames per second")
        self.io = read_clouds(self.file)
        self.cloud, self._start = None, None
        self.tracker = _new_tracker(self.tracker, f"cloud-{self.role}")

    @property
    def last(self) -> str:
        io, c = self.io, self.cloud
        if io is None or c is None:
            return ""
        i = c.frame % len(io) if self.loop else min(c.frame, len(io) - 1)
        return (f"{self.file.name}  ·  frame {i + 1}/{len(io)}  ·  {c.n} points  ·  "
                f"{self.rate:g} fps")

    @property
    def sources(self) -> tuple[Port, ...]:
        return (Port(self.role, "point cloud", kind="cloud", scheme=CLOUD_SCHEME),)

    def poll(self, dt: float, now: float) -> None:
        io = self.io
        if io is None:
            return
        if self._start is None:
            self._start = now
        k = max(0, math.floor((now - self._start) * self.rate + 1e-9))
        if not self.loop:
            k = min(k, len(io) - 1)
        if self.cloud is not None and self.cloud.frame == k:
            return
        i = k % len(io)
        view = recording_view(io)
        pts, cols, depth = cropped(io, i, self._crop)
        self.cloud = PointCloud(pts, now, k, cols)
        tr = self.tracker
        if tr is not None and tr.wanted:
            g = io.gravity(i)
            up = None if g is None or view is None else skeleton.up_from_accel(g, view.mirror)
            tr.offer(self.cloud.points, now, k, depth=depth if view else None,
                     view=view, up=up)

    @property
    def crop(self) -> tuple[crops.CropQuad, ...]:
        """The crop quads it is cut by: the on-air patch's."""
        return self._crop

    def set_crop(self, quads) -> None:
        """The on-air patch's crop quads for this recording (none: no crop);
        a change shows from the next recorded frame."""
        quads = tuple(quads)
        if quads != self._crop:
            self._crop, self.cloud = quads, None

    @property
    def body(self) -> skeleton.Body | None:
        """The newest body fitted to this recording (`bodytrack`), or None."""
        return None if self.tracker is None else self.tracker.body

    def close(self) -> None:
        self.cloud, self._start = None, None
        if self.tracker is not None:
            self.tracker.close()
        super().close()


def find_role(role: str, inputs: list[dict]) -> dict | None:
    """The first of `inputs` (`soundin.Inputs.listed`) whose device catalog role is
    `role` (`devicecatalog.recognise`, `role_of`); None when none is plugged in."""
    from . import devicecatalog as cat
    for d in inputs:
        found = cat.Found(cat.AUDIO, str(d["name"]), inputs=int(d.get("channels") or 0))
        model = cat.recognise(found)
        if model is not None and cat.role_of(model, found) == role:
            return d
    return None


class AudioInDevice(Base):
    """An audio interface as a source (`kind = "audio-in"`): the input
    device whose name holds `device` (``"Scarlett 18i20"``, ``"BlackHole
    16ch"``), every channel it has (or the first `channels` of them) at `rate`
    (0: the engine's capture rate), captured by its program and heard over the
    channel (`soundin.Capture`, which is the bus) the engine lists under the role (`AudioEngine.attach_bus`).
    With ``catalog`` true, `device` is the interface's device catalog role
    (``scarlett-18i20``), and the input whose role it is is opened
    (`find_role`): what a meta controller's analyzer names as its source.
    Its channels are ``<role>:1`` … ``<role>:<C>`` (`channel_names`).

    It feeds the Router nothing: it is what analyzers listen to. An
    interface that is not plugged in, or that stops under us (its capture no
    longer `active`), is `lost`, and the device looks for it again itself,
    on the registry's retry schedule (`retry_after`); its bus leaves the
    engine while it is gone. A role that is an internal source's name (mic,
    file, mix) is an error."""

    kind = "audio-in"
    kind_words = "audio in"
    schemes: tuple[str, ...] = ()
    feeds: tuple[str, ...] = ()
    wants: tuple[str, ...] = ()

    def __init__(self, role: str, entry: dict | None = None, ctx: Context | None = None, *,
                 io=None):
        super().__init__(role, entry, ctx, io=io)
        self.bus = None          # soundin.Capture while it is heard
        self.info: dict | None = None
        self._misses = 0
        self._retry_at = 0.0
        self._why = ""

    @property
    def device(self) -> str:
        return str(self.entry.get("device") or "")

    @property
    def channels(self) -> int:
        return self.bus.channels if self.bus is not None else 0

    def channel_names(self) -> list[str]:
        from .audio import channel_names
        return channel_names(self.role, self.channels)

    def open(self) -> None:
        from .audio import INTERNAL_SOURCES
        if not self.device:
            raise ValueError("an audio-in entry needs a device (a name, or part of one)")
        if self.role in INTERNAL_SOURCES:
            raise ValueError(f"{self.role!r} is an internal source's name: pick another role")
        self._connect()

    def _connect(self) -> bool:
        """Have it captured if the device is there; False (and `lost`) if not."""
        engine = self.ctx.audio
        inputs = getattr(engine, "inputs", None)
        info = None if inputs is None else (
            find_role(self.device, inputs.listed()) if self.entry.get("catalog") else inputs.find(self.device))
        if inputs is None or info is None:
            self._why = f"waiting for {self.device}"
            return False
        channels = int(info["channels"])
        cap = int(self.entry.get("channels") or 0)
        if cap > 0:
            channels = min(channels, cap)
        rate = float(self.entry.get("rate") or 0) or float(getattr(engine, "sr", 48_000.0))
        bus = inputs.open(info["name"], channels, rate, self.role)
        if bus.error:
            raise RuntimeError(bus.error)
        self.io = self.bus = bus
        self.info, self._why = info, ""
        self._misses = 0
        attach = getattr(engine, "attach_bus", None)
        if attach is not None:
            attach(self.role, bus)
        return True

    def _drop(self) -> None:
        bus = self.bus
        self.io = self.bus = None
        detach = getattr(self.ctx.audio, "detach_bus", None)
        if detach is not None:
            detach(self.role, bus)
        if bus is not None:
            bus.close()

    def poll(self, dt: float, now: float) -> None:
        if self.io is not None:
            if self.io.active:
                return
            said = self.io.error
            self._drop()                       # unplugged, or it would not open
            self._why = said or f"{self.device} went away"
            self._retry_at = now + retry_after(self._misses)
            return
        if now < self._retry_at:
            return
        try:
            ok = self._connect()
        except Exception as e:  # noqa: BLE001 — a device that will not open is said, then retried
            ok, self._why = False, f"could not open {self.device}: {e}"
        if not ok:
            self._misses += 1
            self._retry_at = now + retry_after(self._misses)

    def close(self) -> None:
        self._drop()

    @property
    def last(self) -> str:
        if self.bus is None:
            return self._why
        name = (self.info or {}).get("name", self.device)
        return f"{name}  ·  {self.bus.channels} ch  ·  {self.bus.rate / 1000:.1f} kHz"


class AnalyzerDevice(Base):
    """An analyzer as a device of the meta controller (`kind = "analyzer"`):
    pointed at one source — an `audio-in` device's role, or the engine's own
    ``mic``, ``file`` or ``mix`` — through its `taps` (``[channel, gain]``
    pairs, 1-based, summed to mono; ``[[1, 1.0]]`` by default), and named
    for its use by `name` (``kick``). Its role is its id, fixed when it is
    made: what its lanes (``lane@<id>:3``; ``tone@<id>:note`` and the rest
    of `tones.LANES` while it hears notes) and its settings
    (``band.<id>.*``) are saved under, so renaming it (`name`) moves
    nothing stored.

    The device is a view: the engine owns the analysis
    (`AudioEngine.add_analyzer`, a `audio.Listener`), steps it once a
    frame and feeds its lanes. Opening lists it with the engine; closing
    unlists it, its settings kept for its return. It is `connected` while
    its source is there and `lost` ("waiting for <source>") while not,
    its lanes resting. No player holds it (`controller` False), and a
    Learn is never armed for it."""

    kind = "analyzer"
    wants: tuple[str, ...] = ()
    controller = False

    def __init__(self, role: str, entry: dict | None = None, ctx: Context | None = None, *,
                 io=None):
        super().__init__(role, entry, ctx, io=io)
        self.schemes, self.feeds, _ = self.publishes(role, entry)

    @classmethod
    def publishes(cls, role: str, entry: dict | None = None
                  ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        schemes = (f"lane@{role}", f"tone@{role}")
        return schemes, schemes, ()

    @property
    def source(self) -> str:
        return str(self.entry.get("source") or "")

    @property
    def listener(self):
        find = getattr(self.ctx.audio, "analyzer", None)
        return find(self.role) if find is not None else None

    def open(self) -> None:
        add = getattr(self.ctx.audio, "add_analyzer", None)
        if add is None:
            raise ValueError("no audio engine to analyse with")
        if not self.source:
            raise ValueError("an analyzer entry needs a source (an audio-in role, mic, file or mix)")
        self.io = add(self.role, self.source, self.entry.get("taps"),
                      str(self.entry.get("name") or ""))

    def close(self) -> None:
        drop = getattr(self.ctx.audio, "drop_analyzer", None)
        if self.io is not None and drop is not None:
            drop(self.role)
        self.io = None

    @property
    def status(self) -> str:
        if self.error or self.io is None:
            return super().status
        return "connected" if self.io.live else "lost"

    @property
    def last(self) -> str:
        lst = self.io
        if lst is None:
            return ""
        if not lst.live:
            return f"waiting for {lst.source}"
        taps = ", ".join(f"{lst.source}:{ch}" + ("" if g == 1.0 else f" ×{g:g}")
                         for ch, g in lst.taps)
        return f"{lst.label}  ·  {taps}  ·  {lst.chain.n} bands"

    @property
    def sources(self) -> tuple[Port, ...]:
        lst = self.io
        if lst is None:
            return ()
        scheme = f"lane@{self.role}"
        ports = tuple(Port(str(i), name, scheme=scheme)
                      for i, name in enumerate(lst.chain.band_names))
        if not lst.notes:
            return ports
        return ports + tuple(
            Port(name, name, rest=rest, bipolar=name == "bend", scheme=f"tone@{self.role}")
            for name, rest in zip(tones.LANES, tones.REST, strict=True))


def _new_tracker(old: bodytrack.BodyTracker | None, name: str) -> bodytrack.BodyTracker:
    """A fresh tracker for a device opening (its thread starts on the first
    ask), keeping the fit's settings of the one it had."""
    if old is not None:
        old.close()
    t = bodytrack.BodyTracker(name)
    if old is not None:
        t.fit = t.skeleton.fit = old.fit
    return t


def kinds() -> dict[str, type[Base]]:
    """The kinds the registry knows: a device entry's `kind` → the device class.
    Every kind is listed here and nowhere else (a new kind is one line here
    and its own class: no edit to `app.py`). The hands' device lives in its
    own package (`hands/device.py`), which imports this module, so it is looked up when asked for —
    `devices.KINDS` and `devices.HandsDevice` read through here too."""
    from .hands.device import HandsDevice
    from .kinect import KinectDevice  # (libfreenect is loaded on its own thread)
    from .kinect2 import Kinect2Device  # (hs_freenect2 is loaded on its own thread)
    from .media.camera import CameraKind  # (each imports its library only in a scan or open)
    from .media.ndi import NdiKind
    from .media.syphon import SyphonKind
    from .osc import OscDevice  # (osc.py imports pythonosc only when a server opens)
    from .surface.wire.server import ControlDevice  # (opens its sockets only when it opens)
    return {
        "midi": MidiDevice,
        "gamepad": PadDevice,
        "hands": HandsDevice,
        "bridge": BridgeDevice,
        "midi-out": MidiOutDevice,          # a sink alone
        "osc": OscDevice,
        "cloud": CloudDevice,
        "kinect": KinectDevice,             # a live cloud and its pictures
        "kinect2": Kinect2Device,           # the same, from an Xbox One Kinect
        "ndi": NdiKind,                     # live media feeds, `media_feeds`
        "syphon": SyphonKind,
        "camera": CameraKind,
        "audio-in": AudioInDevice,          # an interface's channels, for the analyzers
        "analyzer": AnalyzerDevice,         # lanes of its own, from one source's taps
        "control": ControlDevice,           # the control API's server: clients over ZeroMQ
    }


def kind_class(kind: str) -> type[Base] | None:
    """The device class of `kind`, or None for a kind the registry lacks."""
    return kinds().get(kind)


def kind_words(kind: str) -> str:
    """`kind` as the SYSTEM page names it: its class's `kind_words`, else
    `kind` itself (a kind the registry lacks included)."""
    cls = kind_class(kind)
    return (cls.kind_words if cls is not None else "") or kind


def __getattr__(name: str):
    """`KINDS` and `HandsDevice`, read lazily (`kinds`)."""
    if name == "KINDS":
        return kinds()
    if name == "HandsDevice":
        return kinds()["hands"]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


_ROLE = "\0role:"       # `claimed`'s key for a role (no scheme starts with a NUL)


def qualifiers_of(entries: list[dict], players=None) -> dict[str, str]:
    """role → its qualifier, for each repeatable kind's entry: a
    player's first controller of the kind publishes under the player's name
    (`players.qualifier_of`: bare for player 1), enabled entries first as
    `primaries_of` goes, a role already spelled as its holder's name first of
    all (it need not reopen), and a player's second has `second_address`, so
    no two feed one lane. `players` None: the kind's primary bare, the rest by role."""
    prim = primaries_of(entries)
    if players is None:
        return {(role := str(e.get("role", ""))): "" if prim[kind] == role else role
                for e in entries if (kind := str(e.get("kind", ""))) in prim}
    players.tell(_controllers_in(entries), prim.values())
    from .players import second_address
    out: dict[str, str] = {}
    taken: set[tuple[str, int]] = set()
    for e in entries:
        role, kind = str(e.get("role", "")), str(e.get("kind", ""))
        player = players.player_of(role)
        if kind in prim and e.get("enabled", True) and role == player.qualifier:
            taken.add((kind, player.number))
            out[role] = role
    for want_on in (True, False):
        for e in entries:
            role, kind = str(e.get("role", "")), str(e.get("kind", ""))
            if kind not in prim or role in out or (want_on and not e.get("enabled", True)):
                continue
            player = players.player_of(role)
            first = (kind, player.number) not in taken
            taken.add((kind, player.number))
            out[role] = player.qualifier if first else second_address(role)
    return out


def _controllers_in(entries: list[dict]) -> list[str]:
    """The roles of the entries that are controllers: a kind with something to
    read. A sink, a cloud or a kind this build lacks is held by no player."""
    out = []
    for e in entries:
        cls = kind_class(str(e.get("kind", "")))
        if cls is not None and cls.controller:
            _, feeds, rows = cls.publishes(str(e.get("role", "")), e)
            if feeds or rows:
                out.append(str(e.get("role", "")))
    return out


def primaries_of(entries: list[dict]) -> dict[str, str]:
    """kind → the role of its primary entry, for each repeatable kind:
    the first *enabled* entry of the kind in list order,
    else (none enabled) the first listed — the one whose rows are
    unqualified."""
    out: dict[str, str] = {}
    for want_on in (True, False):
        for e in entries:
            kind = str(e.get("kind", ""))
            cls = kind_class(kind)
            if (cls is None or not cls.repeatable or kind in out
                    or (want_on and not e.get("enabled", True))):
                continue
            out[kind] = str(e.get("role", ""))
    return out


def make(entry: dict, ctx: Context | None = None, claimed: dict[str, str] | None = None,
         qualifiers: dict[str, str] | None = None) -> Base:
    """A device for one checked device entry (`deviceentry.checked`):
    `OffDevice` when it is not enabled, `UnknownDevice` for a kind the
    table lacks, `RefusedDevice` on a true collision — an earlier enabled
    entry of the same role, or one that already **feeds** one of its
    `feeds` (`claimed`: fed scheme → role, filled here for the next
    entry). The registry claims (scheme, role), not scheme:
    a repeatable kind's entry publishes under `qualifiers` (role → its
    qualifier; `qualifiers_of`, `qualify`: a second pad feeds ``axis@p2``), so
    two pads never collide; a kind
    that cannot qualify (the hands: forty lanes of another shape) is
    refused likewise. A kind that feeds nothing (MIDI: rows, not vectors)
    is never refused for a scheme, so two desks of different roles both
    open. Nothing is opened here."""
    role, kind = str(entry.get("role", "")), str(entry.get("kind", ""))
    cls = kind_class(kind)
    q = ""
    if cls is not None and cls.repeatable and qualifiers is not None:
        q = qualifiers.get(role, "")
    if not entry.get("enabled", True):
        d = OffDevice(role, kind, entry, ctx)
        if q:
            d.qualify(q)
        return d
    if cls is None:
        return UnknownDevice(role, kind, entry, ctx)
    if claimed is not None:
        if _ROLE + role in claimed:
            return RefusedDevice(role, kind, "", "", entry, ctx,
                                 why=f"role {role!r} is listed twice — not opened")
        claimed[_ROLE + role] = role
        feeds = cls.publishes(role, entry)[1]       # an OSC role feeds its own name
        if q:
            from .routing import qualified
            feeds = tuple(qualified(s, q) for s in feeds)
        for scheme in feeds:
            if scheme in claimed and claimed[scheme] != role:
                return RefusedDevice(role, kind, scheme, claimed[scheme], entry, ctx)
        for scheme in feeds:
            claimed[scheme] = role
    d = cls(role, entry, ctx)
    if q:
        d.qualify(q)
    return d


def make_all(entries: list[dict], ctx: Context | None = None) -> list[Base]:
    """One device per entry, in order, each later entry refused a role or
    the fed schemes an earlier enabled one claims (roles are unique
    already: config drops a duplicate role at load and on a re-read); a
    repeatable kind's entries qualified by who holds them
    (`qualifiers_of`)."""
    claimed: dict[str, str] = {}
    quals = qualifiers_of(entries, getattr(ctx, "players", None))
    return [make(e, ctx, claimed, qualifiers=quals) for e in entries]


def _err(where: str, e: Exception) -> str:
    return f"{where}: {type(e).__name__}: {e}"[:160]


class DeviceRegistry:
    """The devices, in the device set's order: opened each behind its
    own entry (`open_all`), polled in order each frame, closed in one
    list (reverse order). `entries` are checked entries (`deviceentry.checked`);
    `devices` may be given ready-made (tests, the frame-order stubs).
    `store` is the list it watches and `relist`s from (`detected.DeviceSet`); with none, the list is the one given. `clock` is the retry clock
    (monotonic, as midiports.Ports'). `listeners` are called after any open
    or close, so the host can re-point what holds an adapter (the panel,
    the ghost renderer).

    The arrival: `poll` compares each device's `status` with
    last frame's; on a change it calls the listeners once for the frame
    and `said(role, before, after)` once per device that changed — a hook
    the app sets to the status line (`arrival`: "apc40 connected — 6
    controls live"), a no-op here. `apply` says an added device the same
    way. The status is only read: the hardware is polled once, by its
    device, as before."""

    # the control API's clients (`surface.device.ClientsDevice`), polled after every
    # listed device in the scene-setter slot, so their writes land last; None: no
    # client can reach the engine. Class-level, so a registry from before a hot reload has it
    clients: Any = None

    def said(self, role: str, before: str | None, after: str) -> None:
        """The status-change hook: a no-op until the app sets
        an instance's own (`device_reg.said = …`, app.py)."""

    def __init__(self, entries: list[dict] | None = None, ctx: Context | None = None, *,
                 devices: list | None = None,
                 clock=time.monotonic, notes: list[str] | None = None, store=None):
        self.ctx = ctx if ctx is not None else Context()
        self.notes = notes if notes is not None else self.ctx.notes
        self.store = store
        self.clock = clock
        self.entries: list[dict] = [dict(e) for e in (entries or [])]
        if getattr(self.ctx, "devices", None) is None:
            self.ctx.devices = self      # a sink finds the device it carries (`MidiOutDevice`)
        self.devices: list = list(devices) if devices is not None else make_all(
            self.entries, self.ctx)
        self._tell_table()           # which MIDI role an unqualified row means, before any opens
        self.listeners: list = []
        self._say_players()
        self._seed_sinks(self.entries)   # an old `send` list → the meta controller's sink rows, once
        self.error = ""              # this frame's first device error (the banner's)
        # a device handed in with its adapter (tests, the frame-order stubs) is open
        self._opened: set[str] = {d.role for d in self.devices if getattr(d, "io", None) is not None}
        self._retry: dict[str, tuple[int, float]] = {}   # role → (misses, next try)
        self._frames = 0
        # role → the status last seen (`_statuses`); a role first
        # seen is stored without a word — the launch says nothing
        self._status: dict[str, str] = {}

    # ---- the list ----

    def __iter__(self):
        return iter(self.devices)

    def __len__(self) -> int:
        return len(self.devices)

    def get(self, role: str):
        """The device of `role`, or None."""
        return next((d for d in self.devices if d.role == role), None)

    def presence(self, role: str) -> str:
        """Where the controller `role` is, for an undo of a move: `UNLISTED`,
        no entry lists it; `UNPLUGGED`, listed and lost; else `THERE`. One switched off is
        there. One `apply` has just reopened reads as lost until a poll finds it (a pad's
        `io.on`), and that is no unplugging: it is there for `REOPEN_S`, or until it says."""
        d = self.get(role)
        if d is None:
            return UNLISTED
        word = self._word(d)
        reopening = self.__dict__.setdefault("_reopening", {})
        if word is None or word.startswith(("connected", OFF)):
            reopening.pop(role, None)
            return THERE
        return THERE if self.clock() < reopening.get(role, 0.0) else UNPLUGGED

    def first(self, kind: str):
        """The first listed device of `kind` (off or not), or None."""
        return next((d for d in self.devices if d.kind == kind), None)

    def adapter(self, kind: str):
        """The first open adapter object of `kind` — the `MidiIO`, `Pad`,
        `HandsIO` or `Bridge` the panel and the ghost renderer hold — or
        None when none is open."""
        return next((d.io for d in self.devices
                     if d.kind == kind and getattr(d, "io", None) is not None), None)

    def hands_tracker(self, role: str | None = None):
        """The open hands tracker (`HandsIO`) a hands node follows: the
        device listed under `role`, if it is a hands device, else none;
        `role` None, the first hands device (one is all the room lists)."""
        if role is None:
            return self.adapter("hands")
        d = next((d for d in self.devices if d.role == role), None)
        return getattr(d, "io", None) if d is not None and d.kind == "hands" else None

    def live_adapter(self, kind: str):
        """The first open adapter of `kind` that has its hardware now (its
        `on`: a pad with a controller behind it), else `adapter(kind)`.
        What the pad window reads: with a generic `pad` entry listed before
        a Joy-Con's, the Joy-Con connecting after launch is the pad drawn,
        not the empty entry before it. The listeners run again on every
        status change (`poll`), so the pick follows a pad coming or going."""
        for d in self.devices:
            io = getattr(d, "io", None)
            if d.kind == kind and io is not None and getattr(io, "on", False):
                return io
        return self.adapter(kind)

    def schemes(self) -> tuple[str, ...]:
        """Every scheme the listed devices publish under, in list order."""
        out: list[str] = []
        for d in self.devices:
            for s in getattr(d, "schemes", ()):
                if s not in out:
                    out.append(s)
        return tuple(out)

    def continuous_schemes(self) -> tuple[str, ...]:
        """The schemes a route can read as a lane, in offer order: the
        built-in `lane` (the analyzer), `lfo`, `env` and `seq` first, then each listed
        device's `feeds` in list order (an `off` device's too, so a loadable patch
        row naming it stays a dormant route, not an unknown one). What the
        Router offers (`Router.schemes`: no fixed tuple)."""
        out = list(BUILTIN_SCHEMES)
        for d in self.devices:
            for s in getattr(d, "feeds", ()):
                if s not in out:
                    out.append(s)
        return tuple(out)

    def row_schemes(self) -> tuple[str, ...]:
        """The schemes the listed devices deliver as rows (each device's
        `rows`: its `schemes` less its `feeds` — the pad's `pad` / `hat`,
        MIDI's `cc` / `note` / `pitch` — or, for an OSC device with hits,
        its role, which is fed as well), in list order — the referee's
        `Bindings.row_schemes` (`Router.use`)."""
        out: list[str] = []
        for d in self.devices:
            rows = getattr(d, "rows", None)
            if rows is None:
                fed = getattr(d, "feeds", ())
                rows = tuple(s for s in getattr(d, "schemes", ()) if s not in fed)
            for s in rows:          # an OSC role's hits are rows under its fed scheme
                if s not in out:
                    out.append(s)
        return tuple(out)

    def midi_roles(self) -> tuple[str, ...]:
        """Every MIDI entry's role, off or not, the one whose rows are
        unqualified first (`Bindings.midi_roles`): the first MIDI role whose
        profile is the binding table's (`meta.desk`'s "profile",
        `apc40` by default), the desk the unqualified rows are written for.
        With no such desk listed that role is still first, under the
        profile's name, so no other desk ever reads its rows or its SHIFT.
        The rest are in list order; () with no MIDI entry at all."""
        midi = [d for d in self.devices if d.kind == "midi"]
        table = getattr(self.ctx, "table", None)
        want = str(getattr(table, "profile", "") or "apc40")
        owner = next((d for d in midi
                      if str(getattr(d, "entry", {}).get("profile") or "apc40") == want), None)
        first = owner.role if owner is not None else want
        if not midi:
            return ()
        return (first, *(d.role for d in midi if d is not owner and d.role != first))

    def primaries(self) -> dict[str, str]:
        """scheme → the role whose rows on it are unqualified, for every
        scheme but MIDI's (MIDI's rule is `midi_roles`): the
        first listed device that publishes the scheme bare and is not off,
        refused or unknown — a repeatable kind's primary (``pad``, ``axis``,
        ``hat`` → the first enabled pad), any other device its own
        schemes. `Bindings.primaries`, through `Router.use`. A role spelled as
        another device's address is left out: ``@p2`` is then that
        device's, not an alias for the bare rows."""
        out: dict[str, str] = {}
        names = {q for d in self.devices if (q := getattr(d, "qualifier", ""))}
        for d in self.devices:
            if isinstance(d, OffDevice | UnknownDevice | RefusedDevice) or d.kind == "midi":
                continue
            if getattr(d, "qualifier", "") or d.role in names:
                continue
            for s in getattr(d, "schemes", ()):
                out.setdefault(s, d.role)
        return out

    def wants(self) -> tuple[str, ...]:
        """What a Learn can be armed for with these devices (`Learn.wants`), in
        list order, off devices' included (the learn completes once the
        device is on): each device's `wants` — ``desk`` for every MIDI
        role, ``pad``, ``hand:left`` / ``hand:right``, a new device's role."""
        out: list[str] = []
        for d in self.devices:
            for w in getattr(d, "wants", ()):
                if w not in out:
                    out.append(w)
        return tuple(out)

    def sink_ports(self) -> tuple[Port, ...]:
        """Every listed device's sink ports, in list order (an `off` device
        offers none): what the param menu's "Learn sink ▸" lists."""
        out: list[Port] = []
        for d in self.devices:
            out += list(getattr(d, "sinks", ()) or ())
        return tuple(out)

    def _seed_sinks(self, entries: list[dict]) -> None:
        """An enabled entry's `send` list (the bridge's, its
        default ``["lane@analyzer:*"]`` included) becomes the meta controller's sink rows on
        its role — **once per role**, marked done in `meta.desk` itself
        (`Bindings.sinks_seeded`, never by consuming the owner's config
        key): a role in that list is never seeded again, so deleting every
        row of it, or the list changing mid-run, brings
        nothing back. A file that already holds sink rows on a role counts
        as seeded for it (the mark is added). Written with one note; from
        then on the rows say and the key is not read."""
        table = getattr(self.ctx, "table", None)
        if table is None or not hasattr(table, "sinks"):
            return
        from . import routing
        if not isinstance(getattr(table, "sinks_seeded", None), list):
            table.sinks_seeded = []          # a table from before a hot reload
        seeded = table.sinks_seeded
        added = False
        for e in entries:
            send = e.get("send")
            role = e.get("role", "")
            if not e.get("enabled", True) or send is None or not role or role in seeded:
                continue
            seeded.append(role)
            added = True                     # the mark alone is worth the write
            if table.sinks(role, enabled=False):
                continue                     # rows from before the mark: seeded already
            rows, bad = routing.sink_rows_from_send(role, send)
            table.bindings += rows       # checked already; the load's notes stand
            said = ", ".join(f"{b.source} → {b.target}" for b in rows) or "nothing"
            self._note(f"bindings: [{e.get('kind', role)}] send is now sink rows in "
                       f"the meta controller's rows ({said}) — the rows say from here on; edit them on "
                       "its node on the canvas")
            for why in bad:
                self._note(f"bindings: [{e.get('kind', role)}] send {why} — not translated")
        # (a file the launch refused is not written: `MetaTable.refused`)
        if added and hasattr(table, "write"):
            table.write()

    def _say_players(self) -> None:
        """Pads there are and none is player 1's: the bare rows wait, and
        a stick going dead with no word is the one thing not to do."""
        pads = [d for d in self.devices if isinstance(d, PadDevice)]
        if (getattr(self.ctx, "players", None) is not None and pads
                and all(d.qualifier for d in pads)):
            self._note("players: no pad is player 1's — the bare pad rows wait for one")

    def _tell_table(self) -> None:
        """The shared binding table learns the MIDI roles in list order,
        so a desk opened next reads and writes its own rows."""
        table = getattr(self.ctx, "table", None)
        if table is not None:
            table.midi_roles = self.midi_roles()
            table.primaries = self.primaries()      # every other scheme's

    @property
    def clouds(self) -> dict[str, PointCloud]:
        """The point clouds the open devices publish, as
        ``cloud:<role>`` → that device's latest `PointCloud`, in list order
        — what the render graph's point-cloud node reads.
        Not through the Router: a cloud is not a scalar lane. A device that
        is closed, removed or not yet polled has no entry."""
        out: dict[str, PointCloud] = {}
        for d in self.devices:
            c = getattr(d, "cloud", None)
            if c is not None and d.role in self._opened:
                out[f"{CLOUD_SCHEME}:{d.role}"] = c
        return out

    def crop(self, by_role: dict) -> None:
        """Each open device that takes a crop (`set_crop`) gets the quads
        `by_role` names for its role, none when it names none: what the
        on-air patch's cloud nodes say (`graph.cloud_crops`), handed over
        each frame. A device that raises is recorded, as a poll's."""
        for d in self.devices:
            fn = getattr(d, "set_crop", None)
            if fn is None or d.role not in self._opened:
                continue
            try:
                fn(by_role.get(d.role, ()))
            except Exception as e:  # noqa: BLE001 — one device's fault, said on its line
                d.error = f"crop: {type(e).__name__}: {e}"

    def body(self, role: str, source: str = "fit") -> skeleton.Body | Person | None:
        """The body of device `role`, asking for it, or None: no such device
        open, none with a cloud, or no person found yet. `source` "people",
        on a device that finds people (a `people_tracker`), is the first
        person found in its picture (`people.first` of `people`), and the
        fit is not asked; otherwise it is the body fitted to the device's
        cloud (`bodytrack.BodyTracker.want`: a device fits a body only while
        something has asked lately). Either is read by `joint(name)`,
        `confidence`, `joints`, `joint_confidence` and `state`."""
        if role not in self._opened:
            return None
        d = self.get(role)
        if source == "people" and getattr(d, "people_tracker", None) is not None:
            return first_person(self.people(role))
        tr = getattr(d, "tracker", None)
        if tr is None:
            return None
        tr.want()
        return tr.body

    def people(self, role: str) -> tuple[Person, ...]:
        """Everyone found in device `role`'s picture (`people.Person`s, by
        id), asking for them (`peopletrack.PeopleTracker.want`: a device
        runs its pose model only while something has asked lately); () with
        no such device open or none that finds people."""
        if role not in self._opened:
            return ()
        pt = getattr(self.get(role), "people_tracker", None)
        if pt is None:
            return ()
        pt.want()
        return pt.people

    def media_feeds(self) -> dict:
        """The live media feeds the open devices have found,
        as source id → `media.live.LiveSource`, in list order (the first
        device to find an id keeps it) — what the app's media resolver
        answers `live(sid)` from. Each device's dict is made by its own
        scan, off the frame thread, so this is lookups only: the MEDIA page
        asks it every frame. Not through the Router: a picture is not a
        scalar lane."""
        out: dict = {}
        for d in self.devices:
            fn = getattr(d, "media_sources", None)
            if fn is None or d.role not in self._opened:
                continue
            for sid, src in fn().items():
                out.setdefault(sid, src)
        return out

    def lines(self) -> list[tuple[str, str, str, int, str]]:
        """One (role, kind, status, n sources, last) per device — the
        SYSTEM page's lines. A sink's `last` starts with what it sends:
        ``n sinks``, its enabled sink rows."""
        out = []
        table = getattr(self.ctx, "table", None)
        for d in self.devices:
            try:
                last = d.last
                if getattr(d, "sinks", ()) and hasattr(table, "sinks"):
                    k = len(table.sinks(d.role))
                    head = f"{k} sink{'' if k == 1 else 's'}"
                    last = f"{head}  ·  {last}" if last else head
                out.append((d.role, d.kind, d.status, len(d.sources), last))
            except Exception as e:  # noqa: BLE001 — a status line never takes the page down
                out.append((d.role, d.kind, _err("status", e), 0, ""))
        return out

    def targets(self) -> list[tuple]:
        """The hot reloader's swap targets: each device's adapter object,
        the shims and the registry itself."""
        out: list[tuple] = [(self, "devices", "DeviceRegistry")]
        for d in [*self.devices, *([self.clients] if self.clients is not None else [])]:
            mod = type(d).__module__.removeprefix(f"{__package__}.")
            out.append((d, mod, type(d).__name__))
            out += d.targets()
        return out

    def _changed(self) -> None:
        for fn in list(self.listeners):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                self._note(_err("devices", e))

    def _note(self, note: str) -> None:
        note = note[:200]
        if note not in self.notes:
            self.notes.append(note)
        print(note, file=sys.stderr)

    # ---- opening and closing ----

    def _open(self, d) -> bool:
        """Open one device: True when it is open now. A failure is its
        `error`, said once, and the next try is scheduled (`retry_after`)."""
        if d.role in self._opened:
            return True
        if d.status == "off" or isinstance(d, UnknownDevice | RefusedDevice):
            if d.role not in self._retry and not isinstance(d, OffDevice):
                self._retry[d.role] = (0, float("inf"))
                self._note(f"devices: {d.role}: {d.error}"
                           + ("" if isinstance(d, RefusedDevice) else " — not opened"))
            return False
        try:
            d.open()
        except Exception as e:  # noqa: BLE001 — a broken adapter must not stop the show
            misses = self._retry.get(d.role, (0, 0.0))[0] + 1
            self._retry[d.role] = (misses, self.clock() + retry_after(misses))
            d.error = f"{type(e).__name__}: {e}"[:120]
            if misses == 1:
                self._note(f"{d.kind}: {e}")
            return False
        d.error = ""
        self._opened.add(d.role)
        self._retry.pop(d.role, None)
        self._point(d)
        return True

    def open_all(self) -> None:
        """Open every listed device, each behind its own entry; one that
        fails is a note and `error: …`, the rest open."""
        for d in self.devices:
            self._open(d)
        self._statuses(say=False)        # the launch is no change
        self._changed()

    def _close(self, d) -> None:
        self._opened.discard(d.role)
        self._retry.pop(d.role, None)
        try:
            d.close()
        except Exception as e:  # noqa: BLE001 — teardown is best-effort
            self._note(_err(d.kind, e))
            if hasattr(d, "io"):
                d.io = None             # a port that would not close is still let go of

    def close(self) -> None:
        """Every device closed, last listed first, best-effort — the one
        close list for a quit and a restart (the pad included)."""
        for d in reversed(self.devices):
            self._close(d)
        pads = getattr(self.ctx, "pads", None)
        if pads is not None:
            pads.close()

    # ---- the frame ----

    def _guard(self, d, fn, *, clear: bool = False) -> bool:
        """Run one device's step; its exception is the device's `error`
        and the registry's (the first one this frame), never the frame's.
        True when the step ran clean. `clear`: a clean run clears the
        device's error — the frame's first step (`poll`) does, so an error
        stands until the next frame runs clean."""
        try:
            fn()
        except Exception as e:  # noqa: BLE001 — one device never stops the frame
            d.error = f"{type(e).__name__}: {e}"[:120]
            if not self.error:
                self.error = _err(d.kind, e)
            return False
        if clear and d.role in self._opened and d.error:
            d.error = ""
        return True

    def point(self, pointer_of, panel) -> None:
        """Hand every controller its own pointer, now and whenever one opens:
        `pointer_of(role)` is `MetaController.pointer`, keyed
        by role so a controller that comes back is on the deck it left; `panel`
        the panel's pointer."""
        self.pointer_of, self.panel_pointer = pointer_of, panel
        for d in list(self.devices):
            self._point(d)

    def _point(self, d) -> None:
        pointer_of = self.__dict__.get("pointer_of")
        if pointer_of is not None:
            d.point(pointer_of(d.role), self.__dict__.get("panel_pointer"))
            self._holders = None

    def holders(self) -> dict:
        """scheme → the pointer of the controller that feeds it: what
        `Sources.away_from` asks, so a row acts only on the deck its controller
        is on. A device with no pointer, or that is no controller (an
        analyzer: both decks hear it), holds nothing. Made once per device
        list; a pointer's move is seen through the pointer."""
        got = self.__dict__.get("_holders")
        if got is None:
            got = {}
            for d in self.devices:
                p = getattr(d, "pointer", None)
                if p is not None and getattr(d, "controller", True):
                    for s in getattr(d, "feeds", ()):
                        got.setdefault(s, p)
            self._holders = got
        return got

    def pad_model(self, pad):
        """What a pad's node mode fills as (`node_desk`): the model it reads, or its entry
        names, else the last it read, kept by role. `PadDevice.model` is None (an Xbox's
        face) for a `controller = any` pad asleep, and a nap must not move a map: nor may a
        frame that reads no model while it wakes. Nothing to go on yet, before a pad has ever
        been read: None."""
        seen = self.__dict__.setdefault("_pad_models", {})
        model = pad.model
        if model is not None:
            seen[pad.role] = model
        return seen.get(pad.role)

    def first_pad_on(self, router):
        """The first listed pad pointed at `router`'s deck, or None."""
        return next((d for d in self.devices if isinstance(d, PadDevice)
                     and getattr(d.pointer, "deck", None) is not None
                     and d.pointer.deck.router is router), None)

    def controller_of(self, table, b):
        """The device row `b` of `table` reads, or None: a MIDI row's by its
        role, any other by the scheme it publishes."""
        if b.is_midi:
            return self.get(table.role_of(b))
        head = b.source.partition(":")[0]        # ``pad@p2``: what the device publishes
        return next((d for d in self.devices if head in getattr(d, "schemes", ())), None)

    def mapped(self, deck, b) -> None:
        """A Learn on `deck` has just made row `b` (`Learn.mapped`): one
        controller points at one deck at a time, and mapping it elsewhere moves
        it. The player's duty does not move; moving the player brings
        it back. Its presses let go at its next `act`, on the deck it left."""
        d = self.controller_of(deck.table, b)
        p = getattr(d, "pointer", None)
        if p is not None:
            p.deck = deck

    def table_of(self, role: str, default=None):
        """The binding table of the deck the controller `role` is on; `default`
        when it has no pointer yet."""
        pointer_of = self.__dict__.get("pointer_of")
        return pointer_of(role).deck.table if pointer_of is not None else default

    def poll(self, dt: float, now: float, *, router=None, learn=None, watch=None) -> None:
        """The scene-setter slot: each open device polled, offered to the
        armed Learn, then its rows delivered (`act`), on the router of the
        deck that device is on (`router`: one with no pointer); then the
        control API's clients (`clients`), whose batches land last. A device that
        would not open is tried again when its schedule says; the device set
        is asked again whether it moved (`watch`). `watch`, when given, is
        entered around each controller's turn as ``watch("device", role,
        router)``, so what it writes can be told (the action log)."""
        self.error = ""
        self._frames += 1
        if self._frames % WATCH_FRAMES == 0:
            self.watch()
        told = False                    # the listeners, once a frame at most
        for d in list(self.devices):
            if d.role not in self._opened:
                misses, at = self._retry.get(d.role, (0, 0.0))
                if not (misses and self.clock() >= at and self._open(d)):
                    continue
                self._changed()         # back: polled from this very frame
                told = True
            p = getattr(d, "pointer", None)
            on = p.deck.router if p is not None else router
            heard = (watch("device", d.role, on)
                     if watch is not None and getattr(d, "controller", False) else nullcontext())
            with heard:
                if not self._guard(d, lambda d=d: d.poll(dt, now), clear=True):
                    continue            # a poll that raised delivers no rows this frame
                if learn is not None:
                    self._guard(d, lambda d=d: d.learn(learn))
                if router is not None:
                    self._guard(d, lambda d=d, on=on: d.act(on))
        # the control API's clients last of all: the last writer wins
        c = self.clients
        if c is not None:
            self._guard(c, lambda: c.poll(dt, now))
        # after every device's poll, what changed is said; a
        # hardware that came back inside its adapter (a desk's
        # source found it, and it was relit already) tells the
        # listeners here, once — or not again, when an open that succeeded
        # above has told them this frame
        if self._statuses() and not told:
            self._changed()

    def _statuses(self, say: bool = True) -> bool:
        """Each listed device's `status` against the last seen: a change is stored and, with `say`, handed to `said` — True
        when any role's changed. A role seen for the first time is stored
        silently; a role no longer listed is forgotten (`_word`: an error
        is no coming or going)."""
        seen = self.__dict__.setdefault("_status", {})   # (a registry from before a hot reload)
        changed = False
        roles = set()
        for d in list(self.devices):
            roles.add(d.role)
            now = self._word(d)
            before = seen.get(d.role)
            if now is None or before == now:
                continue
            seen[d.role] = now
            if before is None:
                continue
            changed = True
            if say:
                self._say(d.role, before, now)
        for role in [r for r in seen if r not in roles]:
            del seen[role]
        return changed

    def _word(self, d) -> str | None:
        """The status `_statuses` compares: ``connected``,
        ``lost``, ``off`` as the device says them; an error on a device that
        is open (a poll that raised, an adapter's own error) None — its
        error line says it, and a step that raises every other frame must
        not flap the listeners or the status line; an error on one that would
        not open ``lost`` — the hardware is not there for the rows, and the
        open that finally succeeds is then said as a connection."""
        try:
            st = str(d.status)
        except Exception:  # noqa: BLE001 — a status never stops the frame
            st = "error"
        if not st.startswith("error"):
            return st
        return None if d.role in self._opened else LOST

    def _say(self, role: str, before: str | None, after: str) -> None:
        """`said`, behind a guard: the hook is the app's, and a broken one
        is a note, never the frame's end."""
        try:
            self.said(role, before, after)
        except Exception as e:  # noqa: BLE001
            self._note(_err("devices", e))

    def feed(self, sources) -> None:
        """The feed slot: every open device publishes its vectors into
        the shared sources (routing_sources.Sources: what every
        deck's pass reads; a router stands in for its own sources)."""
        for d in list(self.devices):
            if d.role in self._opened:
                self._guard(d, lambda d=d: d.feed(sources))

    def send(self, reg, analyzer=None) -> None:
        """After `reg.apply`: the sinks read effective values out, each
        device in list order, off the deck that device is on
        (`reg`: one with no pointer)."""
        for d in list(self.devices):
            if d.role in self._opened:
                p = getattr(d, "pointer", None)
                on = p.deck.reg if p is not None else reg
                self._guard(d, lambda d=d, on=on: d.send(on, analyzer))

    # ---- the list, watched ----

    def relist(self) -> bool:
        """The entries as the store has them, applied at once (after the meta controller's
        analyzers change: an entry that won't check is left out, and the rest stand). True
        when anything changed."""
        store = self.__dict__.get("store")
        if store is None:
            return False
        entries, problems, _notes = store.checked()
        for why in problems:
            self._note(why)
        return self.apply(entries)

    def watch(self) -> bool:
        """Re-read the store's list when it moved; True when the list changed. A
        list with a bad entry is a note and the old list stands, with every device
        still running. With no store, nothing is watched."""
        store = self.__dict__.get("store")
        if store is not None:
            try:
                changed = store.look()
                fresh = getattr(store, "fresh_notes", None)
                for note in fresh() if fresh is not None else ():
                    self._note(note)            # what the store found to say since it was asked
                if not changed:
                    return False
                entries, problems, _notes = store.checked()
                if problems:
                    self._note(f"devices: the list not applied — {problems[0]} — the old list stands")
                    return False
                return self.apply(entries)
            except Exception as e:  # noqa: BLE001 — a bad entry never stops a frame
                self._note(_err("devices: the list not applied, and the old one stands", e))
                return False
        return False

    def apply(self, entries: list[dict]) -> bool:
        """New device entries: what left is closed, what arrived is opened,
        an entry that changed is closed and opened again, the rest stay;
        the order becomes the list's. True when anything changed."""
        new = [dict(e) for e in entries]
        old = {e["role"]: e for e in self.entries}
        have = {d.role: d for d in self.devices}
        fresh = {d.role: d for d in make_all(new, self.ctx)}
        changed = False
        devices = []
        arrived: list[str] = []         # added or reopened, said below
        for e in new:
            role = e["role"]
            kept = have.get(role)
            # unchanged, refused or not exactly as before, and under the same
            # qualifier (the first pad leaving makes the second
            # the primary — it reopens with its rows bare): the device stays
            if kept is not None and old.get(role) == e and (
                    isinstance(kept, RefusedDevice) == isinstance(fresh[role], RefusedDevice)
                    and getattr(kept, "qualifier", "") == getattr(fresh[role], "qualifier", "")):
                devices.append(have.pop(role))
                continue
            if kept is not None:
                if str(self._word(kept)).startswith("connected"):     # (`presence`)
                    self.__dict__.setdefault("_reopening", {})[role] = self.clock() + REOPEN_S
                self._close(have.pop(role))
                self._note(f"devices: {role} changed — reopened")
            else:
                self._note(f"devices: {role} added")
            devices.append(fresh[role])
            arrived.append(role)
            changed = True
        for role, d in have.items():
            self._close(d)
            self._note(f"devices: {role} removed")
            changed = True
        changed = changed or [d.role for d in devices] != [d.role for d in self.devices]
        self.entries, self.devices = new, devices
        self._holders = None
        self._tell_table()
        self._say_players()
        self._seed_sinks(new)
        if changed:
            for d in devices:
                if d.role not in self._opened:
                    self._open(d)
            # an added device says what it brings, as hardware
            # that comes back does ("leap connected — 3 rows live"); a
            # reopened one only when its status moved
            seen = self.__dict__.setdefault("_status", {})
            for d in devices:
                if d.role in arrived:
                    before, after = seen.get(d.role), self._word(d)
                    if after is None:
                        continue
                    seen[d.role] = after
                    if before != after:
                        self._say(d.role, before, after)
            self._statuses(say=False)            # a role that left is forgotten
            self._changed()
        return changed


# ---- what the loaded patch wants, and the arrival ----
#
# The bindings on a device the meta controller lacks are never dropped (a performer
# row on a scheme no device feeds waits; a patch-layer desk
# row is kept whatever is plugged in, and the desk relights from the table
# when its port comes back). What is said: which
# devices the loaded patch wants and does not have, and a word when one
# arrives. `wants` is that answer, pure over the table and the registry;
# the GRAPH head's and the PRESET strip's chip, the SYSTEM page's lines,
# a group node's status line and a spawn's notes all read it.

CONNECTED, LOST, OFF, MISSING = "connected", "lost", "off", "missing"
WANT_STATES = (CONNECTED, LOST, OFF, MISSING)
# a want's state as a sentence says it ("apc40 (lost)", "leap (not set up on this Mac)")
STATE_WORDS = {CONNECTED: "connected", LOST: "lost", OFF: "off", MISSING: "not set up on this Mac"}
_MIDI = ("cc", "note", "pitch")             # routing.MIDI_SCHEMES, restated (no app import)
PLAYER_1 = "player 1"       # who a bare row names, when no device publishes it bare
WANT_ROWS_SHOWN = 8         # a line names this many rows, then "+ k more"


@dataclass(frozen=True)
class Want:
    """One device role the loaded patch's rows name: `state`
    is the registry's view this frame — ``connected`` (listed, live),
    ``lost`` (listed, the hardware away, or in error), ``off`` (listed,
    ``enabled = false``) or ``missing`` (no entry for the role: "not set up on this
    Mac"); `scheme` the first scheme a row of it names (``cc``, ``hand``);
    `rows` those rows' sources in words, each once, in table order
    ("K1", "right hand y" — routing.row_words)."""

    role: str
    state: str
    scheme: str
    rows: tuple[str, ...]

    @property
    def lacking(self) -> bool:
        """Is the device not there to read the rows (any state but
        ``connected``)?"""
        return self.state != CONNECTED

    @property
    def count(self) -> str:
        """"6 controls" for a MIDI desk, "3 rows" for anything else."""
        n = len(self.rows)
        noun = "control" if self.scheme in _MIDI else "row"
        return f"{n} {noun}{'' if n == 1 else 's'}"


@functools.lru_cache(maxsize=1024)
def _desk_glyph(source: str) -> str | None:
    """The APC40's glyph for a bare MIDI source ("cc:0:48" → "K1"), or None
    — the on-screen desk's name, which every MIDI row of the APC40's
    profile is given in words (cached: the chip asks every frame)."""
    from . import apc40  # pure data (routing imports it too); no port is opened
    return apc40.glyph(source)


def _device_facts(registry, table) -> tuple[dict[str, str], str, dict[str, str], dict[str, str],
                                   dict[str, str]]:
    """What `wants` reads of the registry, once a call: role → status (each
    device's own `status`, read directly — not through `lines()`, which
    builds every desk's ports for their count), the first MIDI role, the
    primaries, scheme → the first listed device publishing it (off ones
    too), role → MIDI profile."""
    if registry is None:
        return {}, "", {}, {}, {}
    status: dict[str, str] = {}
    midi_roles = registry.midi_roles()
    prim = registry.primaries()
    listed: dict[str, str] = {}
    profile: dict[str, str] = {}
    for d in registry:
        try:
            status[d.role] = str(d.status)
        except Exception as e:  # noqa: BLE001 — a status never takes a page down (as `lines`)
            status[d.role] = _err("status", e)
        for s in getattr(d, "schemes", ()) or ():
            listed.setdefault(s, d.role)
        if getattr(d, "kind", "") == "midi":
            profile[d.role] = str(getattr(d, "entry", {}).get("profile") or "apc40")
    return status, midi_roles[0] if midi_roles else "", prim, listed, profile


def _rows_of(table) -> list[tuple[str, str]]:
    """(source, where it lands) for each row the loaded patch names a
    device by: its enabled performer routes (target: the param), its
    enabled patch-layer desk rows (the param) and its modifiers' inputs
    (the modifier's id) — never a meta row, which is the meta controller's."""
    out: list[tuple[str, str]] = []
    for b in getattr(table, "bindings", ()) or ():
        if not b.enabled:
            continue
        if b.op in ("push", "position", "turn") or (b.is_midi and b.layer == "preset"):
            out.append((b.source, b.target))
    for m in getattr(table, "modifiers", ()) or ():
        for src in m.inputs:
            if src:
                out.append((src, m.id))
    return out


def _lands(where: str, only) -> bool:
    if only is None:
        return True
    if where in only:
        return True
    return any(where.startswith(f"{p}.") for p in only)


def wants(table, registry, only=None) -> list[Want]:
    """Every device role the loaded patch's rows name, in
    table order, each with its state this frame and its rows in words.
    A row's role is its ``@role`` qualifier; else, for ``cc:`` / ``note:``
    / ``pitch:``, the first MIDI role (`DeviceRegistry.midi_roles`, the
    table's `primary_role`, else ``apc40``); else the scheme's primary
    (`primaries`), the first listed device publishing it (an off one
    too), else `SCHEME_ROLE`'s usual name — the grey placeholder's rule
    (graphview). A built-in scheme (`NO_DEVICE_SCHEMES`: ``lane``,
    ``lfo``, ``env``, ``seq``, ``mod``, the keys) is no device's and never
    named. `only`, when given, keeps the rows that land on those ids — a
    param id, a modifier id, or an id a landing starts with (``acid.2``
    covers ``acid.2.speed``): `wants_for`. Pure: reads the table and
    the registry (`registry` None: a test rig with nothing listed).

    >>> [(w.role, w.state, w.rows) for w in wants(table, meta controller)]   # doctest: +SKIP
    [('apc40', 'lost', ('K1', 'K2')), ('leap', 'missing', ('right hand y',))]
    """
    from .routing import base_scheme, row_words
    status, midi_first, prim, listed, profile = _device_facts(registry, table)
    table_profile = str(getattr(table, "profile", "") or "apc40")
    by_role: dict[str, tuple[str, list[str]]] = {}
    for source, where in _rows_of(table):
        if not _lands(where, only):
            continue
        head = source.partition(":")[0]
        scheme = base_scheme(head)
        if scheme in NO_DEVICE_SCHEMES:
            continue
        _, at, q = head.partition("@")
        if at and q:
            # whoever publishes that address answers for it (a player's
            # name, which a role may be spelled as); else the role it names
            role = listed.get(head) or q
        elif scheme in _MIDI:
            role = (midi_first or getattr(table, "primary_role", lambda: "")()
                    or SCHEME_ROLE["cc"])
        else:
            role = prim.get(scheme) or listed.get(scheme)
            if not role:
                # pads there are, and none is player 1's: not the pad's words
                role = (PLAYER_1 if any(base_scheme(s) == scheme for s in listed)
                        else SCHEME_ROLE.get(scheme, scheme))
        # the desk's glyphs for an APC40's rows: a listed desk's own profile;
        # a desk the meta controller lacks is the table's profile only when it is the
        # first role (an unqualified row) — a qualified one's is unknown
        prof = profile.get(role) if role in status else (
            table_profile if not (at and q) else "")
        names = _desk_glyph if scheme in _MIDI and prof == "apc40" else None
        words = row_words(source, names)
        got = by_role.get(role)
        if got is None:
            by_role[role] = (scheme, [words])
        elif words not in got[1]:
            got[1].append(words)
    out = []
    for role, (scheme, rows) in by_role.items():
        st = status.get(role)
        state = (MISSING if st is None else OFF if st == "off"
                 else CONNECTED if st == "connected" else LOST)
        out.append(Want(role, state, scheme, tuple(rows)))
    return out


def wants_for(table, registry, ids) -> list[Want]:
    """The wants whose rows land on `ids` (for a group node): a collection of param ids and modifier ids, each covering the
    ids under it — `wants(table, registry, only=ids)`.

    >>> wants_for(table, device_reg, ["acid.2", "mod.3"])            # doctest: +SKIP
    [Want(role='apc40', state='lost', scheme='cc', rows=('K1', 'K2'))]
    """
    return wants(table, registry, only=frozenset(ids))


def want_lines(ws, limit: int = WANT_ROWS_SHOWN) -> list[str]:
    """One line per want whose device is not there: "apc40 (lost): K1, K2",
    "leap (not set up on this Mac): right hand y" — the first `limit` rows, then
    "+ k more". Nothing for a connected want."""
    out = []
    for w in ws:
        if not w.lacking:
            continue
        rows = list(w.rows[:limit])
        more = len(w.rows) - len(rows)
        said = ", ".join(rows) + (f", + {more} more" if more > 0 else "")
        out.append(f"{w.role} ({STATE_WORDS[w.state]}): {said}")
    return out


def want_words(ws, limit: int = WANT_ROWS_SHOWN) -> str:
    """The wants as a group node's status line says them:
    "waits for apc40 (lost): K1, K2 · leap (not set up on this Mac): right hand
    y"; "" when every device is there.

    >>> want_words([Want("apc40", "lost", "cc", ("K1", "K2")),
    ...             Want("leap", "missing", "hand", ("right hand y",))])
    'waits for apc40 (lost): K1, K2 · leap (not set up on this Mac): right hand y'
    """
    lines = want_lines(ws, limit)
    return "waits for " + " · ".join(lines) if lines else ""


def missing_chip(ws) -> str | None:
    """The GRAPH head's and the PRESET strip's chip: "1 device
    missing", "2 devices missing"; None when every wanted device is there."""
    n = sum(1 for w in ws if w.lacking)
    if not n:
        return None
    return f"{n} device{'' if n == 1 else 's'} missing"


def wanted_lines(ws) -> list[str]:
    """The SYSTEM page's lines under the device lines, one per
    wanted role the meta controller lacks: "wanted by the patch: leap — not set up on this
    Mac; 3 rows wait", "wanted by the patch: apc40 — lost; 6 controls
    wait". Nothing for a connected role, nothing when the loadable patch wants
    nothing."""
    return [f"wanted by the patch: {w.role} — {STATE_WORDS[w.state]}; {w.count} wait"
            for w in ws if w.lacking]


def said_words(role: str, before: str | None, after: str, ws=()) -> str:
    """The status line when `role`'s status moved from `before` to
    `after` (`before` None: a device just added to
    the list), counted from the wants `ws`:

      lost → connected   "apc40 connected — 6 controls live"
      off → connected    "leap on — 3 rows live"
      → lost             "apc40 lost — 6 controls wait"
      → off              "leap off"

    No rows wanted: the connection alone ("apc40 connected"). A move into
    an error says nothing here (the registry's note already does): ""."""
    w = next((w for w in ws if w.role == role), None)
    rows = w.count if w is not None and w.rows else ""
    if after == CONNECTED:
        head = f"{role} on" if before == OFF else f"{role} connected"
        return f"{head} — {rows} live" if rows else head
    if after == LOST:
        return f"{role} lost — {rows} wait" if rows else f"{role} lost"
    if after == OFF:
        return f"{role} off"
    return ""


def arrival(table, registry, role: str, before: str | None, after: str) -> str:
    """`said_words` with the wants of the moment: what the
    app's `DeviceRegistry.said` hook hands the status line (app.py)."""
    return said_words(role, before, after, wants(table, registry))
