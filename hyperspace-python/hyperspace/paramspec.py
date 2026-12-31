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
    """How the panel draws a CONTINUOUS param where the place it is drawn
    can take either (`ui_fields.any_param`): a slider field, or a knob.
    Presentation only — no file stores it, no write reads it."""

    SLIDER = "slider"
    KNOB = "knob"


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
# `shapeframe.Morph`): a cloud of points sampled along the edges; each vertex
# matched to one of the new shape's, the edges staying joined (nearest first,
# or the matching of least total travel); or a path between the two shapes
# (`morphpath`): a seed slid between a family's mirrors, one mesh that is both
# shapes, or collapsing to a few vertices and splitting out again
MORPH_MODES = ["points", "vertices", "optimal", "wythoff", "compatible", "progressive"]
(POINTS_MORPH, VERTICES_MORPH, OPTIMAL_MORPH, WYTHOFF_MORPH, COMPATIBLE_MORPH,
 PROGRESSIVE_MORPH) = range(6)
PATH_MORPHS = (WYTHOFF_MORPH, COMPATIBLE_MORPH, PROGRESSIVE_MORPH)

PAN_FLIP = "y"   # a pan's y runs down the screen: a pad over it shows y reversed (`ui_fields.pad`)
