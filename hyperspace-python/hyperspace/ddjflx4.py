"""The `ddj-flx4` MIDI profile: Pioneer's DDJ-FLX4, a DJ controller that a DJ
program usually reads at the same time.

A duck-typed profile module like `generic`: it learns by listening, lights
nothing (the DJ program owns the lights) and has no rows of its own in the
meta controller. What it adds is what the device is:

- `LAYOUT`: every control at its place, under the name printed beside it,
  with the address it sends. Pads are drawn in HOT CUE mode: each pad mode
  sends its own notes. The jog wheels turn relatively and are not listed.
- `FREEDOMS`: the controls node mode fills on a node, best first. The rest
  of the mixer (channel faders, crossfader, tempo, headphones, master) is
  the music's, so node mode leaves it alone; a learn can still take any of
  them.

Channels are 0-based: 0 and 1 the two decks, 4 and 5 the Beat FX unit (its
channel switch picks), 6 the mixer, 7 and 9 the decks' pads.

Imports nothing from the package.
"""

from __future__ import annotations

from dataclasses import dataclass

IDLE_SET = None            # an entry names its idle lights (`idle_lights`)
PORT_MATCH = "DDJ-FLX4"
RING_REBASES_KNOB = False  # (no ring) every absolute knob keeps soft pickup
DEFAULT_MAP: list = []     # no factory rows
LISTENS = True             # a CC learn hears the control first (midi.heard_as)

LAYOUT_W, LAYOUT_H = 18.0, 10.0


@dataclass(frozen=True)
class Control:
    source: str            # what it sends, unqualified
    glyph: str             # a few characters: the words a row starts with
    label: str             # as printed on the device
    name: str              # the label and which deck or channel
    kind: str              # knob | fader | button | grid
    x: float
    y: float
    w: float
    h: float


def _deck(ch: int) -> list[Control]:
    """One deck's controls: deck 1 left of the mixer, deck 2 right of it."""
    n, x0 = ch + 1, 0.0 if ch == 0 else 12.6
    out = []

    def add(source, glyph, label, x, y, w=1.05, h=1.0, kind="button"):
        out.append(Control(source, f"{glyph} {n}", label, f"{label}, deck {n}", kind, x0 + x, y, w, h))

    for i, (note, glyph, label) in enumerate((
            (16, "IN", "IN / 4 BEAT"), (17, "OUT", "OUT"), (77, "LOOP", "RELOOP"),
            (81, "CALL<", "CALL ◀"), (83, "CALL>", "CALL ▶"))):
        add(f"note:{ch}:{note}", glyph, label, i * 1.08, 0.0)
    add(f"note:{ch}:88", "SYNC", "BEAT SYNC", 0.0, 1.15, 1.6)
    add(f"cc:{ch}:0", "TEMPO", "TEMPO", 4.32, 1.15, 1.05, 4.9, "fader")
    add(f"note:{ch}:63", "SHIFT", "SHIFT", 0.0, 5.1, 1.6)
    for i in range(8):
        add(f"note:{7 + 2 * ch}:{i}", f"PAD{i + 1}", f"PAD {i + 1}",
            (i % 4) * 1.35, 6.3 + (i // 4) * 1.15, 1.3, 1.1, "grid")
    add(f"note:{ch}:12", "CUE", "CUE", 0.0, 8.8, 1.6, 1.1)
    add(f"note:{ch}:11", "PLAY", "PLAY/PAUSE", 1.7, 8.8, 1.6, 1.1)
    return out


def _strip(ch: int) -> list[Control]:
    """One channel's strip of the mixer."""
    n, x = ch + 1, 6.0 if ch == 0 else 10.5
    out = []

    def add(source, glyph, label, y, h=1.1, kind="knob"):
        out.append(Control(source, f"{glyph} {n}", label, f"{label}, channel {n}", kind, x, y, 1.5, h))

    add(f"cc:{ch}:4", "TRIM", "TRIM", 0.0)
    add(f"cc:{ch}:7", "HI", "EQ HI", 1.15)
    add(f"cc:{ch}:11", "MID", "EQ MID", 2.3)
    add(f"cc:{ch}:15", "LOW", "EQ LOW", 3.45)
    add(f"cc:6:{23 + ch}", "FILTER", "FILTER", 4.6)
    add(f"note:{ch}:84", "HPCUE", "HEADPHONE CUE", 5.75, 0.8, "button")
    add(f"cc:{ch}:19", "FADER", "CH FADER", 6.65, 2.25, "fader")
    return out


def _centre() -> list[Control]:
    """Between the two strips: master, headphones, Beat FX, the crossfader."""
    x, w = 8.25, 1.5
    rows = (("cc:6:8", "MASTER", "MASTER LEVEL", "knob", 0.0),
            ("cc:6:12", "HP MIX", "HEADPHONES MIX", "knob", 1.15),
            ("cc:6:13", "HP LVL", "HEADPHONES LEVEL", "knob", 2.3),
            ("note:6:70", "LOAD 1", "LOAD deck 1", "button", 3.45),
            ("cc:*:2", "FX", "BEAT FX LEVEL", "knob", 4.6),
            ("note:4:71", "FX ON", "BEAT FX ON", "button", 5.75),
            ("note:6:71", "LOAD 2", "LOAD deck 2", "button", 6.9))
    out = [Control(s, g, label, label, kind, x, y, w, 1.1) for s, g, label, kind, y in rows]
    out.append(Control("cc:6:31", "XFADE", "CROSSFADER", "CROSSFADER", "fader", 6.0, 9.0, 6.0, 0.9))
    return out


LAYOUT: tuple[Control, ...] = (*_deck(0), *_strip(0), *_centre(), *_strip(1), *_deck(1))
_BY_SOURCE = {c.source: c for c in LAYOUT}
_BY_SOURCE["cc:4:2"] = _BY_SOURCE["cc:5:2"] = _BY_SOURCE["cc:*:2"]

# node mode's order: the filter knobs, the Beat FX depth, the EQs, then the trims
FREEDOMS: tuple[str, ...] = (
    "cc:6:23", "cc:6:24",
    "cc:*:2",
    "cc:0:15", "cc:0:11", "cc:0:7",
    "cc:1:15", "cc:1:11", "cc:1:7",
    "cc:0:4", "cc:1:4",
)
# the controls that send a 14-bit pair, CC n and n + 32
_PAIRS = frozenset(c.source for c in LAYOUT
                   if c.kind in ("knob", "fader") and c.source != "cc:*:2")


def degrees_of_freedom() -> list[tuple[str, ...]]:
    return [(source,) for source in FREEDOMS]


def op_of(source: str) -> str | None:
    """The op a CC row on `source` reads it with; None for a control it does not know."""
    if source in _PAIRS:
        return "abs14"
    return "abs" if source in _BY_SOURCE else None


def rank(source: str) -> int | None:
    """`source`'s place in node mode's order, from 1; None when it is never filled."""
    return FREEDOMS.index(source) + 1 if source in FREEDOMS else None


def is_relative(cc: int) -> bool:
    return False


def feedback_for(kind: str, channel: int, number: int) -> dict | None:
    """Nothing is lit: the lights are the DJ program's."""
    return None


def _control(source: str) -> Control | None:
    head, _, address = source.partition(":")
    return _BY_SOURCE.get(f"{head.partition('@')[0]}:{address}")


def glyph(source: str) -> str | None:
    c = _control(source)
    return c.glyph if c is not None else None


def control_name(source: str) -> str | None:
    c = _control(source)
    return c.name if c is not None else None


def named(source: str) -> str | None:
    return control_name(source)
