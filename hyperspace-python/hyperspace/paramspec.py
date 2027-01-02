"""The words a param's id and description are spelled in: its kind
(`Kind`), how the panel draws a continuous one (`Widget`), the detents across
an untapered range (`RAW_STEPS`), the shape's rotation planes
(`PLANE_NAMES`), a pan's flipped axis (`PAN_FLIP`), and the group black is
clear's knobs sit in on any picture node (`KEY_GROUP`).

A leaf of the standard library: what the registry (`params`) declares by and
what the panel reads a description by."""

from __future__ import annotations

from enum import Enum


class Kind(Enum):
    CONTINUOUS = "continuous"
    ENUM = "enum"
    TOGGLE = "toggle"
    TRIGGER = "trigger"
    TEXT = "text"


class Widget(Enum):
    """How a param is drawn where the place it is drawn can take either
    (`ui_fields.any_param`, `labelled`): a CONTINUOUS one as a slider field or
    a knob; an ENUM as a select (`SLIDER`, what a param that says nothing has)
    or a radio group (`ui_radio`). No file stores it. A desk's encoder steps
    a radio group by detents (`midi.MidiIO._detent`)."""

    SLIDER = "slider"
    KNOB = "knob"
    RADIO = "radio"


RAW_STEPS = 100  # detents across an untapered continuous range

# the six rotation planes, in the reference's order: the name the panel,
# the registry (params.PLANES) and the routing table use, and the two
# axes it turns (`geometry.rotate4`). One table, so the names can never
# drift from the maths.
PLANES = (("XY", 0, 1), ("XZ", 0, 2), ("YZ", 1, 2), ("XW", 0, 3), ("YW", 1, 3), ("ZW", 2, 3))
PLANE_NAMES = tuple(name for name, _, _ in PLANES)

KEY_GROUP = "key"  # black is clear's knobs, `key.<node>.*`
# a hands guide node's kind (`hands.<n>.guide`, its params `hands.<n>.guide.*`)
GUIDE_KIND = "guide"

# shape.<n>.face_turn's choices
FACE_TURNS = ["fixed", "upright", "hand-off"]
FIXED_TURN, UPRIGHT_TURN, HANDOFF_TURN = range(3)
# how a shape's morph carries one shape to the next (`shape.<n>.morph_mode`,
# `shapeframe.Morph`): a cloud of points sampled along the edges, or each
# vertex matched to one of the new shape's, the edges staying joined
MORPH_MODES = ["points", "vertices"]
POINTS_MORPH, VERTICES_MORPH = range(2)

PAN_FLIP = "y"   # a pan's y runs down the screen: a pad over it shows y reversed (`ui_fields.pad`)
