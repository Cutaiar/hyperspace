"""What the head's blocks share (`ui_tempo`, `ui_record`, `ui_decks`): the
height of a pad and its rail, the row under them, a pad's corners, inset and
ground. A leaf: it imports imgui alone, so each block module can read it as
it is imported, whichever of them is imported first.
"""

from __future__ import annotations

from imgui_bundle import imgui

BLOCK_H = 88.0        # a pad's height, and its rail's
RAIL_W = 36.0
RAIL_GAP = 6.0        # px between a pad and its rail
RAIL_STEP_GAP = 4.0   # px between a rail's chips
FOOT_H = 20.0         # the row under a pad and its rail
FOOT_GAP = 6.0        # px between a pad and that row
PAD_ROUND = 14.0
PAD_INSET = imgui.ImVec2(10, 8)
SEG_H = 4.0           # a bar along a pad's foot
SURFACE = imgui.ImVec4(0.086, 0.086, 0.094, 1.0)   # a pad's ground
ACCENT = imgui.ImVec4(0.36, 0.36, 0.39, 1.0)       # an idle mark a step up from the line
HOT_EDGE = imgui.ImVec4(0.42, 0.42, 0.45, 1.0)     # a pad's border under the pointer, or on a beat
PRESSED_SEG = imgui.ImVec4(1, 1, 1, 0.4)           # a foot bar's track on a lit pad
