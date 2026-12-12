"""The pad vocabulary's lanes and what a person calls each control.

A row names a pad's control by its source: ``pad:<BUTTON>``,
``hat:<DIR>``, ``axis:<LANE>``, ``touch:<LANE>``, ``motion:<LANE>``.
`control_name` says what such a source is in words ("pad:LB" → "left
bumper"); `gamepad` reads its lanes in the order `LANES` gives them.

A leaf: the standard library and the package's other leaves (`models`,
`gesture`) only, so the panel draws a pad's words without the reader.
"""

from __future__ import annotations

from . import gesture
from .models import CANON, FACE_WORDS, HAT_WORDS

# the touchpad's and the sensors' schemes, fed by the pad device
TOUCH_SCHEME, MOTION_SCHEME = "touch", "motion"
# a pair's lane, its scheme (routing_sources.PAIR_SCHEME, restated: a leaf imports nothing above it)
PAIR_SCHEME = "pair"

# the axes as continuous lanes (routing's `axis` scheme), each in [0, 1]:
# a stick rests at 0.5 with up and right high, a trigger rests at 0
AXES = ("LX", "LY", "RX", "RY", "LT", "RT")
AXIS_LABELS = ("left stick X", "left stick Y", "right stick X", "right stick Y",
               "left trigger", "right trigger")
AXIS_RESTS = (0.5, 0.5, 0.5, 0.5, 0.0, 0.0)
# each axis's raw index in a reading's axes, in `AXES` order
AX_LX, AX_LY, AX_RX, AX_RY, AX_LT, AX_RT = range(len(AXES))

# each stick read as a clock face (`gamepad.dial`): a lane per sector,
# ``<stick>.<compass>``, every one resting at 0
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
DIAL_SIDES = ("L", "R")
DIAL = len(COMPASS)         # a dial's sectors
DIAL_LANES = tuple(f"{s}.{c}" for s in DIAL_SIDES for c in COMPASS)
# the raw (x, y) axes each stick's dial reads, in `DIAL_SIDES` order
DIAL_STICKS = dict(zip(DIAL_SIDES, ((AX_LX, AX_LY), (AX_RX, AX_RY)), strict=True))
DIAL_LABELS = tuple(f"{'left' if s == 'L' else 'right'} dial {c}"
                    for s in DIAL_SIDES for c in COMPASS)

# every axis lane in `Pad.lanes` order: the six, then the dial's
LANES = AXES + DIAL_LANES
LANE_LABELS = AXIS_LABELS + DIAL_LABELS
LANE_RESTS = AXIS_RESTS + (0.0,) * len(DIAL_LANES)

# the D-pad is the hat, a GLFW bitmask
HAT_UP, HAT_RIGHT, HAT_DOWN, HAT_LEFT = 1, 2, 4, 8
HATS = {"N": HAT_UP, "E": HAT_RIGHT, "S": HAT_DOWN, "W": HAT_LEFT}
# the Xbox pad's buttons, the names a row's source spells (pad:<BUTTON>), by raw index
BUTTONS = {n: CANON[n] for n in ("S", "E", "W", "N", "LB", "RB", "VIEW", "MENU", "GUIDE",
                                 "LSTICK", "RSTICK", "SHARE")}
DEADZONE = 0.18     # a stick's dead radius, as a fraction of its travel

BUTTON_WORDS = {
    "LB": "left bumper", "RB": "right bumper", "VIEW": "BACK (View)",
    "MENU": "START (Menu)", "GUIDE": "Xbox button", "SHARE": "Share",
    "LSTICK": "left stick click", "RSTICK": "right stick click",
    "TOUCH": "touchpad click", "LP": "left back button", "RP": "right back button",
    "LFN": "left Fn button", "RFN": "right Fn button",
}


def control_name(source: str) -> str | None:
    """The control a routing source names, in words ("pad:LB" → "left
    bumper", "hat:N" → "d-pad up", "axis:LT" → "left trigger"), or None
    for a source no gamepad sends."""
    scheme, _, addr = source.partition(":")
    if scheme == "pad":
        if addr in FACE_WORDS:
            return f"{FACE_WORDS[addr]} button"
        return BUTTON_WORDS.get(addr) if addr in CANON else None
    if scheme == "hat":
        return f"d-pad {HAT_WORDS[addr]}" if addr in HAT_WORDS else None
    if scheme == "axis":
        return LANE_LABELS[LANES.index(addr)] if addr in LANES else None
    if scheme == TOUCH_SCHEME and addr in gesture.TOUCH_LANES:
        return gesture.TOUCH_LABELS[gesture.TOUCH_LANES.index(addr)]
    if scheme == MOTION_SCHEME and addr in gesture.MOTION_LANES:
        return gesture.MOTION_LABELS[gesture.MOTION_LANES.index(addr)]
    return None
