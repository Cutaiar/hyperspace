"""A whole band on one audio interface: node groups that bring the interface and
one analyzer per microphone, and a loadable patch that gives each player a shape
of their own.

A player is a **shape**: the drums, bass, guitar and vocals each drive their own
shape node (`shape.1` to `shape.4`), every one a different polytope; the backing
track (FL Studio) drives the copies of a fifth, `shape.5`, behind them. Each
analyzer keeps the default six bands, so a route picks its lane by what the band
hears: lane 0 sub, 1 bass, 2 low mid, 3 mid, 4 upper mid, 5 air.

The devices are the environment's and the routes the look's, so they are two
documents: `group_doc` (`patches.DEVICES`, no routes: a group's rows must
involve its own members) and `look_doc` (a loadable patch whose rows read the
analyzers' lanes by id). `tools/band_rig.py` writes both into a library. A
mic moves to another input, or the interface to another name, without
touching a route: `taps` and `device` are all that name hardware.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import patches, schema

NAME = "Full band"
LOOK = "full-band"
FOLDER = "live-band"
NOTE = ("A band on a Scarlett 18i20 and a backing track on BlackHole 16: an analyzer per "
        "microphone. Spawn this group once; the look reads the analyzers by id. Input 8 is free.")
REHEARSE_NOTE = ("The band as FL Studio plays it, one BlackHole 16ch: every insert on a stereo pair, "
                 "an analyzer per insert. Same ids as the Scarlett group, so the look "
                 "reads them unchanged. Run tools/band_rig.py --sheet for FL's routing.")
LOOK_NOTE = ("Four shapes, one a player. Drums (tesseract, top left): kick is size and bounce, snare "
             "spins it and flashes the faces, the room tilts it. Bass (24-cell, top right): size and the "
             "three W turns. Guitar (Clifford torus, bottom left): size, the 3D tumble and its sway. "
             "Vocals (16-cell, bottom right): size and the 4D phases. FL Studio: the copies of a "
             "dim fifth shape behind them. Spawn the Full band group first, or its sections.")


@dataclass(frozen=True)
class Mic:
    """One analyzer: its id, what it is called, the role of the interface it
    listens to and the input (1-based)."""

    ident: str
    name: str
    source: str
    channel: int


FACES = {"scarlett": "Scarlett 18i20", "fl": "BlackHole 16ch"}

# the software rehearsal: FL Studio's mixer inserts on one BlackHole 16ch, each
# on an aligned stereo pair. A pair is tapped on both sides (each at half gain,
# summed to mono); the room's pair and the backing tracks' two pairs carry two
# hard-panned inserts, one analyzer a side
REHEARSE_ROLE = "bh"
REHEARSE_TAIL = " (BlackHole)"
REHEARSAL: dict[str, tuple[int, ...]] = {
    "kick": (1, 2), "snare": (3, 4), "room-l": (5,), "room-r": (6,), "bass": (7, 8),
    "gtr": (9, 10), "vox": (11, 12),
    "fl-mix": (13,), "fl-drums": (14,), "fl-bass": (15,), "fl-lead": (16,),
}

# a section of the band: its name and its analyzers
SECTIONS: dict[str, tuple[Mic, ...]] = {
    "Drums": (Mic("kick", "kick", "scarlett", 1), Mic("snare", "snare", "scarlett", 2),
              Mic("room-l", "room left", "scarlett", 3), Mic("room-r", "room right", "scarlett", 4)),
    "Bass": (Mic("bass", "bass", "scarlett", 5),),
    "Guitar": (Mic("gtr", "guitar", "scarlett", 6),),
    "Vocals": (Mic("vox", "vocals", "scarlett", 7),),
    "FL Studio": (Mic("fl-mix", "FL master", "fl", 1), Mic("fl-drums", "FL drums", "fl", 2),
                  Mic("fl-bass", "FL bass", "fl", 3), Mic("fl-lead", "FL lead", "fl", 4)),
}
MICS: tuple[Mic, ...] = tuple(m for mics in SECTIONS.values() for m in mics)

# a route's feel: follow's attack and release in seconds (`motion.Motion`)
HIT = {"mode": "follow", "atk": 0.004, "rel": 0.18}       # a drum hit
SWELL = {"mode": "follow", "atk": 0.05, "rel": 0.5}       # a sustained note
DRIFT = {"mode": "follow", "atk": 0.15, "rel": 0.9}       # an ambience

# (analyzer, lane, target, depth, feel): a depth is a fraction of the target's
# throw along its taper, so a wide or logarithmic throw takes a small one
# DEBT: band-rig-untuned-bands
ROUTES: tuple[tuple[str, int, str, float, dict], ...] = (
    ("kick", 1, "shape.1.scale", 0.04, HIT),
    ("kick", 0, "shape.1.position.y", 0.02, HIT),
    ("snare", 2, "shape.1.speed", 0.25, HIT),
    ("snare", 4, "shape.1.faces_opacity", 0.8, HIT),
    ("room-l", 3, "shape.1.yaw", 0.1, DRIFT),
    ("room-r", 3, "shape.1.pitch", 0.1, DRIFT),
    ("bass", 1, "shape.2.scale", 0.03, SWELL),
    ("bass", 0, "shape.2.rate.XW", 0.04, SWELL),
    ("bass", 1, "shape.2.rate.YW", 0.04, SWELL),
    ("bass", 2, "shape.2.rate.ZW", -0.04, SWELL),
    ("gtr", 1, "shape.3.scale", 0.03, SWELL),
    ("gtr", 2, "shape.3.rate.XY", 0.04, SWELL),
    ("gtr", 3, "shape.3.rate.XZ", -0.04, SWELL),
    ("gtr", 4, "shape.3.rate.YZ", 0.04, SWELL),
    ("gtr", 5, "shape.3.position.x", 0.03, SWELL),
    ("vox", 1, "shape.4.scale", 0.03, SWELL),
    ("vox", 2, "shape.4.phase.XY", 0.15, SWELL),
    ("vox", 3, "shape.4.phase.XW", 0.15, SWELL),
    ("vox", 4, "shape.4.phase.YW", -0.15, SWELL),
    ("vox", 5, "shape.4.phase.ZW", 0.15, SWELL),
    ("fl-mix", 1, "instances.1.count", 0.02, SWELL),
    ("fl-drums", 1, "instances.1.amplitude", 0.5, HIT),
    ("fl-bass", 0, "instances.1.spacing", 0.3, SWELL),
    ("fl-lead", 4, "instances.1.rate", 0.5, SWELL),
)

# what the look sets under the routes: where each player's shape stands, its
# polytope and its size, the faces on for the drums so the snare's flash
# shows, and the backing shape's copies fitted to the frame
VALUES: dict[str, float | bool] = {
    "shape.1.form": 3, "shape.1.scale": 0.55, "shape.1.position.x": -0.9, "shape.1.position.y": 0.55,
    "shape.1.faces": True, "shape.1.faces_opacity": 0.15, "shape.1.speed": 0.15,
    "shape.2.form": 10, "shape.2.scale": 0.55, "shape.2.position.x": 0.9, "shape.2.position.y": 0.55,
    "shape.3.form": 17, "shape.3.scale": 0.55, "shape.3.position.x": -0.9, "shape.3.position.y": -0.55,
    "shape.4.form": 7, "shape.4.scale": 0.55, "shape.4.position.x": 0.9, "shape.4.position.y": -0.55,
    "shape.5.form": 0, "shape.5.scale": 0.3, "shape.5.bright": 0.4,
    "instances.1.fit": True,
}


def taps_of(channels: tuple[int, ...]) -> list[list[float]]:
    """Taps on `channels`, each at an even share so a stereo pair sums to unity."""
    return [[c, 1.0 / len(channels)] for c in channels]


def devices_of(mics: tuple[Mic, ...], device: str | None = None,
               moved: dict[str, int] | None = None, rehearse: bool = False) -> list[dict]:
    """The device members for `mics`: each interface they listen to once, then
    the analyzers in order. `device` is the interface's name as the system
    lists it (a substring of it will do; the Scarlett's, or BlackHole's when
    `rehearse`), `moved` an analyzer id to the input it listens to instead
    (the Scarlett only). `rehearse` puts every analyzer on one BlackHole by
    `REHEARSAL`."""
    if rehearse:
        out = [{"role": REHEARSE_ROLE, "kind": "audio-in", "device": device or FACES["fl"],
                "channels": 0, "rate": 0}]
        return out + [{"role": m.ident, "kind": "analyzer", "source": REHEARSE_ROLE,
                       "taps": taps_of(REHEARSAL[m.ident]), "name": m.name} for m in mics]
    moved = moved or {}
    names = {**FACES, "scarlett": device or FACES["scarlett"]}
    out = [{"role": role, "kind": "audio-in", "device": names[role], "channels": 0, "rate": 0}
           for role in dict.fromkeys(m.source for m in mics)]
    out += [{"role": m.ident, "kind": "analyzer", "source": m.source,
             "taps": [[moved.get(m.ident, m.channel), 1.0]], "name": m.name} for m in mics]
    return out


def group_doc(section: str | None = None, device: str | None = None,
              moved: dict[str, int] | None = None, rehearse: bool = False) -> dict:
    """A group's patch document: the whole band's, or one `section`'s (a key of
    `SECTIONS`); with `rehearse`, named apart and listening to one BlackHole."""
    mics = MICS if section is None else SECTIONS[section]
    name = (NAME if section is None else f"Band: {section}") + (REHEARSE_TAIL if rehearse else "")
    note = (REHEARSE_NOTE if rehearse else NOTE) if section is None else f"{section}: " + ", ".join(m.name for m in mics) + "."
    return {"schema": patches.SCHEMA, "name": name, "note": note, "nodes": [], "wires": [],
            "values": {}, "modifiers": [], "routes": [], "desk": [], "macros": {}, "lfos": [],
            "envs": [], "ports": [], "layout": {}, patches.DEVICES: devices_of(mics, device, moved, rehearse)}


def routes_of(mics: tuple[Mic, ...] = MICS) -> list[dict]:
    """The look's routes, for the analyzers `mics` holds."""
    held = {m.ident for m in mics}
    return [{"source": f"lane@{who}:{lane}", "target": target, "op": "push", "value": depth,
             "motion": dict(feel)} for who, lane, target, depth, feel in ROUTES if who in held]


def look_doc() -> dict:
    """The loadable patch: the scene chain, the rows from every analyzer and
    the bases they push from."""
    return {"schema": schema.SAVE_SCHEMA, "name": LOOK,
            "note": LOOK_NOTE, "values": dict(VALUES), "routes": routes_of(), "macros": {},
            "units": dict(patches.UNITS), "media": {"channels": {}},
            "graph": {"frame": "wired", "nodes": [{"kind": "camera"}, {"kind": "instances"}],
                      "wires": [{"from": "camera.1", "to": "scene.camera"},
                                {"from": "shape.5", "to": "instances.1.geometry"},
                                {"from": "instances.1", "to": "scene.geometry"},
                                *({"from": f"shape.{n}", "to": "scene.geometry"} for n in range(1, 5)),
                                {"from": "scene", "to": "output.all.image"}]}}
