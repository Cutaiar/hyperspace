"""A whole band on one audio interface: patches of analyzer nodes, one per
microphone, and a loadable patch that gives each player a part of the shape of
their own.

A player is a **voice**: a family of the shape's params nothing else drives (a
target has one performer). Drums are size and punch, the bass the 4D turns, the guitar the 3D tumble, the vocals the 4D
cross-section's phases, and the backing track (FL Studio) the copies. Each
analyzer keeps the default six bands, so a route picks its lane by what the band
hears: lane 0 sub, 1 bass, 2 low mid, 3 mid, 4 upper mid, 5 air.

The analyzers and the routes are two documents: `group_doc` (a patch of
analyzer nodes, `graph.AnalyzerAt`, no routes: a group's rows must involve its
own members) and `look_doc` (a loadable patch whose rows read the analyzers'
lanes by id; spawn a group into it). `tools/band_rig.py` writes both into a
library. Each node listens to an input of this Mac by name (``scarlett``,
``fl``, ``bh``: `inputs.py`), which each Mac points at its own hardware; a mic
moves to another input without touching a route: `taps` is all that names a
channel.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import patches, schema

NAME = "Full band"
LOOK = "full-band"
FOLDER = "live-band"
NOTE = ("A band on a Scarlett 18i20 (input scarlett) and a backing track on BlackHole 16 "
        "(input fl): an analyzer per microphone. Spawn this group into the look; it reads the "
        "analyzers by id. Input 8 is free.")
REHEARSE_NOTE = ("The band as FL Studio plays it, one BlackHole 16ch (input bh): stereo inserts on "
                 "channel pairs, bass mono, an analyzer per insert. Same ids as the Scarlett "
                 "group, so the look reads them unchanged. Run tools/band_rig.py --sheet for FL's "
                 "routing.")
LOOK_NOTE = ("Each player drives a part of the shape of their own. Drums: kick is size, snare "
             "spins it and flashes the faces, the room tilts it. Bass: the three W turns. "
             "Guitar: the 3D tumble and its sway. Vocals: the 4D phases. FL Studio: the copies. "
             "Spawn the Full band group into it, or its sections.")


@dataclass(frozen=True)
class Mic:
    """One analyzer: its id, what it is called, the input of this Mac it
    listens to and the channel (1-based)."""

    ident: str
    name: str
    source: str
    channel: int


# the device each input opens on the band's Mac (`tools/band_soundcheck.py` opens it)
FACES = {"scarlett": "Scarlett 18i20", "fl": "BlackHole 16ch"}

# the software rehearsal: FL Studio's mixer inserts on one BlackHole 16ch, a
# stereo insert tapped on both sides (each at half gain, summed to mono) and a
# mono one on its channel. The room's stereo insert is the two room mics
REHEARSE_ROLE = "bh"
REHEARSE_TAIL = " (BlackHole)"
REHEARSAL: dict[str, tuple[int, ...]] = {
    "kick": (1, 2), "snare": (3, 4), "room-l": (5,), "room-r": (6,), "bass": (7,),
    "gtr": (8, 9), "vox": (10, 11),
    "fl-mix": (12,), "fl-drums": (13,), "fl-bass": (14,), "fl-lead": (15,),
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
# DEBT: band-rig-one-shape
ROUTES: tuple[tuple[str, int, str, float, dict], ...] = (
    ("kick", 1, "shape.1.scale", 0.04, HIT),
    ("kick", 0, "shape.1.position.y", 0.02, HIT),
    ("snare", 2, "shape.1.speed", 0.25, HIT),
    ("snare", 4, "shape.1.faces_opacity", 0.8, HIT),
    ("room-l", 3, "shape.1.orientation.y", 0.1, DRIFT),
    ("room-r", 3, "shape.1.orientation.x", 0.1, DRIFT),
    ("bass", 0, "shape.1.rate.XW", 0.04, SWELL),
    ("bass", 1, "shape.1.rate.YW", 0.04, SWELL),
    ("bass", 2, "shape.1.rate.ZW", -0.04, SWELL),
    ("gtr", 2, "shape.1.rate.XY", 0.04, SWELL),
    ("gtr", 3, "shape.1.rate.XZ", -0.04, SWELL),
    ("gtr", 4, "shape.1.rate.YZ", 0.04, SWELL),
    ("gtr", 5, "shape.1.position.x", 0.03, SWELL),
    ("vox", 2, "shape.1.phase.XY", 0.15, SWELL),
    ("vox", 3, "shape.1.phase.XW", 0.15, SWELL),
    ("vox", 4, "shape.1.phase.YW", -0.15, SWELL),
    ("vox", 5, "shape.1.phase.ZW", 0.15, SWELL),
    ("fl-mix", 1, "instances.1.count", 0.02, SWELL),
    ("fl-drums", 1, "instances.1.amplitude", 0.5, HIT),
    ("fl-bass", 0, "instances.1.spacing", 0.3, SWELL),
    ("fl-lead", 4, "instances.1.rate", 0.5, SWELL),
)

# what the look sets under the routes: the faces on, so the snare's flash
# shows, the copies fitted to the frame, and a base for each driven param that
# has room to move
VALUES: dict[str, float | bool] = {
    "shape.1.faces": True,
    "shape.1.faces_opacity": 0.15,
    "shape.1.speed": 0.15,
    "instances.1.fit": True,
}


def taps_of(channels: tuple[int, ...]) -> list[list[float]]:
    """Taps on `channels`, each at an even share so a stereo pair sums to unity."""
    return [[c, 1.0 / len(channels)] for c in channels]


def nodes_of(mics: tuple[Mic, ...], moved: dict[str, int] | None = None,
             rehearse: bool = False) -> list[dict]:
    """The analyzer nodes for `mics`, in order: each on its input by name.
    `moved` is an analyzer id to the channel it listens to instead (the
    Scarlett only); `rehearse` puts every analyzer on the one input
    `REHEARSE_ROLE` by `REHEARSAL`."""
    if rehearse:
        return [{"kind": "analyzer", "id": m.ident, "source": REHEARSE_ROLE,
                 "taps": taps_of(REHEARSAL[m.ident]), "name": m.name} for m in mics]
    moved = moved or {}
    return [{"kind": "analyzer", "id": m.ident, "source": m.source,
             "taps": [[moved.get(m.ident, m.channel), 1.0]], "name": m.name} for m in mics]


def inputs_of(mics: tuple[Mic, ...] = MICS, rehearse: bool = False) -> list[str]:
    """The inputs `mics`' nodes listen to, each once, in order."""
    return [REHEARSE_ROLE] if rehearse else list(dict.fromkeys(m.source for m in mics))


# the canvas step between two nodes of a group (`graphview.COL_W`'s row of nodes, restated)
NODE_STEP = 300


def group_doc(section: str | None = None, moved: dict[str, int] | None = None,
              rehearse: bool = False) -> dict:
    """A group's patch document: the whole band's, or one `section`'s (a key of
    `SECTIONS`); with `rehearse`, named apart and listening to one BlackHole."""
    mics = MICS if section is None else SECTIONS[section]
    name = (NAME if section is None else f"Band: {section}") + (REHEARSE_TAIL if rehearse else "")
    note = (REHEARSE_NOTE if rehearse else NOTE) if section is None else f"{section}: " + ", ".join(m.name for m in mics) + "."
    nodes = nodes_of(mics, moved, rehearse)
    return {"schema": patches.SCHEMA, "name": name, "note": note, "nodes": nodes, "wires": [],
            "values": {}, "modifiers": [], "routes": [], "desk": [], "macros": {}, "lfos": [],
            "envs": [], "ports": [],
            "layout": {f"analyzer:{e['id']}": [0, k * NODE_STEP] for k, e in enumerate(nodes)}}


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
                                {"from": "shape.1", "to": "instances.1.geometry"},
                                {"from": "instances.1", "to": "scene.geometry"},
                                {"from": "scene", "to": "output.all.image"}]}}
