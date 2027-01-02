"""The hands' words and numbers: the tracker's group and sides, its
features and their units, the palm's room lanes, the digits a curl is read
over, the grab's thresholds, the sweep's margin, the params an axis's feel
is made of and the tracking modes' bases.

A leaf of the standard library: what the tracker (`core`, `room`) runs by
and what the HANDS page (`panel`) draws by."""

from __future__ import annotations

GROUP = "hands"     # the tracker's params' group, `hands.<axis>.<key>`, the meta controller's
# the room's mirror every hands node's drawn hands follow (`room.declare_mirror`)
MIRROR = f"{GROUP}.mirror"
LEVEL_DRAWN = f"{GROUP}.level_drawn"     # the drawn hands turned by the room's levelling too
SIDES = ("left", "right")

# feature → (unit, default lo, default hi); x has a per-hand default (`core.X_RANGE`)
FEATURES: dict[str, tuple[str, float, float]] = {
    "x": ("mm", -120.0, 120.0),
    "y": ("mm", 100.0, 350.0),
    "z": ("mm", -100.0, 100.0),
    "roll": ("deg", -90.0, 90.0),
    "pitch": ("deg", -60.0, 60.0),
    "yaw": ("deg", -45.0, 45.0),
    "grab": ("0-1", 0.0, 1.0),
    "pinch": ("0-1", 0.0, 1.0),
    "grab_angle": ("deg", 0.0, 180.0),
    "pinch_mm": ("mm", 15.0, 100.0),
    # thumb tip to each finger tip, over palm width: hand-size independent
    "pinch_index": ("×palm", 0.15, 1.00),
    "pinch_middle": ("×palm", 0.15, 1.05),
    "pinch_ring": ("×palm", 0.20, 1.10),
    "pinch_pinky": ("×palm", 0.25, 1.15),
}

ROOM = ("roll", "pitch", "yaw")     # each hand's room lanes, in this order (`room`)

# the skeleton's digits and each one's bones, in the bindings' attribute names and order
DIGITS = ("thumb", "index", "middle", "ring", "pinky")
BONES = ("metacarpal", "proximal", "intermediate", "distal")
PINCHES = ("index", "middle", "ring", "pinky")      # the fingers that pinch the thumb
PALM_W = 85.0         # mm, the fallback when the SDK reports no palm width
# a mode's name here → the bindings'
TRACKING_MODES = {"desktop": "Desktop", "screentop": "ScreenTop", "hmd": "HMD"}

# a fist closes at GRAB_CLOSE and lets go only under GRAB_OPEN (`core`)
GRAB_CLOSE = 0.65
GRAB_OPEN = 0.45

BOX_MARGIN = 40.0     # mm: the sweep's box stands this far outside what the palms covered

# the params `core.register` declares over an axis's feel, `hands.<axis>.<key>`
SHAPE_PARAMS = ("invert", "bipolar", "deadzone", "curve", "attack", "decay", "rest",
                "rest_value", "return", "bounce")

# tracking mode → Leap axes in stage axes: stage = M · leap, rows are the
# stage's x (right), y (up), z (toward the performer) — the one table, the
# ghost's too (`ghost.basis`). Desktop is measured. Screentop and HMD are
# not: screentop is the desktop camera turned over about its z axis (it
# hangs above the hands, looking down); HMD follows the Ultraleap Unity
# plugin's default head mount (+y out of the face, +z down)
Vec = tuple[float, float, float]
Mat = tuple[Vec, Vec, Vec]          # rows
MODES: dict[str, Mat] = {
    "desktop": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "screentop": ((-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    "hmd": ((-1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, -1.0, 0.0)),
}
